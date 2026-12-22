# Hybrid Ed25519 + ML-DSA-44 authorization on the SVM, with no escape hatch

A worked Crust research note in the `crust-svm-research/v1` evidence profile. Its layout and
its claim and trust sections follow the notes of Anthropic's
[crypto-notes](https://github.com/anthropics/crypto-notes) repository; none of that
repository's cryptography is used. This note is not a proposal for Solana, and nothing here
authorizes a real transaction.

## Claim

A Solana account is controlled by an Ed25519 key, which Shor's algorithm would break. A
cautious upgrade enrolls a second, post-quantum key next to it and asks for both. The danger
of such a *hybrid* rule is an escape hatch: a path that accepts one signature alone, a live
mode that skips a check, or a suite that falls back to the weaker key.

We state the rule as a Crust policy over the results of two detached verifiers: accept only
in fixture mode, only for the enrolled scope (cluster, program, authority, registry epoch),
only with a valid ML-DSA-44 signature *and* a present, valid Ed25519 signature. We then check
it three ways that are kept apart:

1. **Model proofs.** Lean proves, about a model, that every acceptance needs all of these and
   that PQ-only, Ed25519-only, live-mode and unsupported inputs are refused (C1 to C3).
2. **Signature conformance.** Crust's existing detached checks run the same rule on every
   input of `stdlib/pq.crust`, a hybrid round trip through `pq_shield.py`, and the vendored
   vectors of the PQ key registry v1 (C4 to C6).
3. **Executable evidence.** The rule's conjunction is built as an sBPF v3 program, measured
   statically, and checked against its source; and the sizes are set against the SVM's
   1232-byte packet (C7, C8).

The note then closes the gap that [svm-000001](https://github.com/Solizardking/crypto-notes/blob/svm-notes/notes/svm-000001-solana-pq-authorization/README.md)
lists as open: a proof that ties its Crust policy to an executable program (C9 to C12, in
[The PQ authorization gate](#the-pq-authorization-gate-svm-000001) below).

The sizes give the note's SVM-specific finding. An ML-DSA-44 signature is 2,420 bytes and its
key 1,312, so neither fits in a 1,232-byte legacy or v0 transaction. Since epoch 1035 mainnet
also accepts 4,096-byte v1 transactions (SIMD-0296, SIMD-0385), which can carry both pairs with
268 bytes to spare; in practice the key belongs in an account. Carrying a signature is not
checking it: no ML-DSA verifier is claimed to run in an SVM program here. Where the older format
is needed, the transaction carries an Ed25519-signed binding to an intent (176 bytes here) and the
PQ signature reaches the verifier another way, as in the registry-intent format that
`pq_registry.py` replays.

## What is proved

[SOUNDNESS.md](SOUNDNESS.md) lists each claim with its word, its assumptions and its trusted
base. It is generated from [`results/receipt.json`](results/receipt.json) by
`crust note check`, so it cannot claim more than the receipt.

- `lean/SvmHybrid.lean` proves `requires_pq`, `requires_ed25519`, `requires_scope`,
  `live_rejected`, `unsupported_rejected`, `no_pq_only`, `no_classical_only` and
  `gate_one_iff`. The last says that the arithmetic of `hybrid_gate.crust` equals 1 on 0/1 flags
  exactly when all five flags are 1, over `Nat`.
- `spec.crust` states the same rule as a Crust chain spec; `crust prove` discharges its six
  obligations in Lean against the model that Crust generates.
- The note also re-checks the five theorems of `PqShield.lean` at the root of this
  repository, which this rule extends.
- `program.crust` and `lean/SvmPqGate.lean` prove svm-000001's four obligations and the
  gate's digest, owner and key binding (C9, C10); see the next section.

The audit refuses `sorry`, `admit`, `axiom`, `native_decide`, `bv_decide`, `opaque`,
`partial`, `unsafe`, `extern` and `implemented_by`, and a theorem counts as proved only when
Lean's kernel accepts it and `#print axioms` names nothing beyond `propext`,
`Classical.choice` and `Quot.sound`. The proofs concern models; no theorem is about the sBPF
bytes, the verifiers' code, or a deployed program.

## What is tested and measured

- `stdlib/pq.crust` is evaluated on all 96 inputs of its detached-check predicate
  (*checked*, with no theorem).
- `pq_shield.py` signs and verifies a fresh hybrid intent and refuses three broken ones
  (*tested*). It needs the ML-DSA provider of `requirements-pq.txt`; without it the item is
  `not_run`.
- `fixtures/pq-key-registry-v1.json` (four records with inclusion proofs) replays exactly
  (*conformant*). `fixtures/pq-registry-intent-v1.json` replays without a wrong acceptance;
  without the ML-DSA provider, its ML-DSA cases are not replayed and the item is
  *fail-closed*, not conformant.
- `hybrid_gate.crust` builds with target `sbpf-wide-expr` to an sBPF v3 ELF; `verify/cu_report.py`
  reads its size and a static bound on its compute units (*measured*). `verify/wide_expr.py`
  checks with Z3 that the bytes compute the source on every modelled input
  (*symbolic-checked*); without `z3-solver` the item is `not_run`.
- The byte budgets are *computed* from RFC 8032, `pq_registry.SCHEMES` and the 1232-byte
  packet limit.

The note names no devnet transaction: nothing here was deployed. The profile accepts devnet
references, and labels them `referenced`, never as a proof.

## The PQ authorization gate (svm-000001)

svm-000001 states one rule, `authorize = registered && pqValid && (slot >= cutover || edValid)`,
and proves four obligations about it, as a model. `program.crust` keeps that rule verbatim and
adds the program around it:

    gateError = 6101 unless digestBound   -- the verifier attested this instruction's intent digest
              | 6102 unless ownerBound    -- the registry record's authority is the authority account
              | 6103 unless keyBound      -- the verdict's PQ key commitment is the record's root
              | 0 if authorize(pqValid, edValid, registered, slot, cutover) else 6100

`compiler/sbpf_pq_gate.py` (target `sbpf-pq-gate`) lowers `gateError` and the `authorize` it
calls from the Crust source and supplies the adapter that reads the facts: `pqValid` from the
PQ verifier's verdict account (owned by the pinned verifier program, tag `crustpqv`, valid = 1;
the verifier itself is a separate CPI program and out of scope), `registered` and `cutover` from
the registry record (owned by the pinned registry program, tag `crustpqr`, status = 1),
`edValid` from the authority account's signer flag, `slot` from the Clock sysvar, and the
three bindings by comparing 32-byte fields. It is read-only and calls nothing but the Clock.
Program ids and keys are test-only.

| Evidence | Class | Result |
|-|-|-|
| `crust prove program.crust`: the 4 svm-000001 obligations, `digest_binding`, `owner_binding`, `key_binding`, `accepted_iff_bound_and_authorized` | model proof | 8/8 proved, axioms `propext` only |
| `lean/SvmPqGate.lean`: the same, plus the gate inheriting the obligations, `authorize64_eq` (the rule on `BitVec 64` is the `Nat` rule on the words' values), and `observed_matches_gateError` over the 512-row table | model proof | proved; its `authorize`/`gateError` are codegen_lean's output, character for character |
| `sbpf-pq-gate` build | executable, measured | 1,904-byte ELF, 213 instructions, static max 203 CU (min 5) |
| `verify/pq_gate.py` (Z3 over the sBPF model) | executable, symbolic-checked | 16 paths; no input with a 64-bit slot and cutover disagrees with `gateError` from the source or with a hand-written copy of the rule; no account changes; no call but the Clock |
| `native/pq_gate.py` in LiteSVM | executable, replayed | 0: 343 CU hybrid before cutover, 341 PQ-only from cutover; 6100: 334 to 341; 6101: 324; 6102: 327; 6103: 330; shape errors 11 to 25. Each figure includes the 140 CU of `sol_get_clock_sysvar`, so 203 + 140 = 343 matches the static bound |
| correspondence | executable, symbolic-checked | the bytes, executed on all 64 fact combinations x 8 (slot, cutover) pairs with 0 and 2^64-1, return exactly the 512 codes of the Lean table |

**What the correspondence covers.** Two links. (1) Z3: on the sBPF semantics of
`verify/x402_release.py`, with every header field, every data byte the program reads, the
32-byte instruction, a 64-bit slot and a 64-bit cutover free, the exit code of the emitted
bytes equals `gateError` evaluated from the Crust source, and equals a hand-written copy of
svm-000001's rule and the bindings, on every path. (2) Execution and Lean: LiteSVM runs the same
bytes on every combination of the six facts at eight boundary (slot, cutover) pairs, and the
512 exit codes must equal, row for row, the table in `lean/SvmPqGate.lean`, where Lean's
kernel checks `gateError` against every row by `decide`. Together with `authorize64_eq`, the
Lean function the obligations are about is the function the bytes compute: everywhere on the
modelled inputs (by Z3, against the source text that codegen_lean turns into the Lean
definitions), and exactly on the 512 executed rows (by LiteSVM and Lean's kernel).

**What it trusts.** The sBPF semantics model and the Clock model (`sol_get_clock_sysvar`
writes 40 bytes, slot first); Z3; LiteSVM as the runtime for the grid; codegen_lean's
translation of `program.crust` (a test checks the Lean definitions are its output; there is no
proof that codegen_lean preserves meaning); the adapter's choice of which account fields are the
facts (fixed in `compiler/sbpf_pq_gate.py` and stated again in `verify/pq_gate.py`); and the
loader and input serialization. It does **not** cover the PQ verifier (whose verdict is an
input, A3), the registry program, replay protection, how the intent digest is computed, or any
deployed program. The compiler is not proved correct: its output is checked, per build.

With `--online`, the bytes of the PQ key registry on Solana mainnet are read from a public RPC and
compared with a pinned SHA-256 (*matched*, C13). This says which program is deployed, not that it is
correct. The program is upgradeable, so the receipt records the slot and the authority.

## What is trusted

The assumptions (A1 to A3) and the trusted base (T1 to T8) are listed in `note.json` and in
[SOUNDNESS.md](SOUNDNESS.md#assumptions). The main gap is A1: the model takes the verifiers'
results as inputs, so the theorems say nothing about whether `pq_shield.py` or an on-chain
verifier computes them correctly. That is what the signature conformance class tests, and it
tests rather than proves.

## How to check

    ./check.sh quick   # everything that can run here; missing tools are reported as not_run
    ./check.sh full --online   # needs the RPC too; exits 3 unless Lean, the ML-DSA provider, z3 and LiteSVM all ran

Both write `results/receipt.json` and regenerate `SOUNDNESS.md`.
`crust note validate results/receipt.json --note .` re-checks the receipt's structure, its
class separation, its verdict and the hashes of the files it names, without running anything.
Requirements: Python 3.11 or later; Lean as pinned in `lean/lean-toolchain` (through elan, or
`CRUST_LEAN`); for `full`, the packages of `requirements-pq.txt`, `z3-solver` and
`solders==0.29.0` (LiteSVM). To regenerate the Lean table after changing the gate:
`python3 -m native.pq_gate --lean-table lean/SvmPqGate.lean`.

## How this maps onto crypto-notes

Crypto-notes note 000012 explores Zcash's Tachyon as a setting for post-quantum
replacements; this note uses the SVM the same way, at the level of format only.

| crypto-notes (000012) | This note |
|-|-|
| `README.md`: the claim, then "What is proved, and how to check it" | `README.md`: Claim, What is proved, What is trusted, How to check |
| `SOUNDNESS.md`: claims with a word (proved, checked, tested, argued, assumed, trusted), A1–A8, T1–T8 | `SOUNDNESS.md`, generated from the receipt: claims per evidence class, A1–A3, T1–T8 |
| `lean/` with `claims.txt`, an audit that fails on `sorry`, `native_decide`, `bv_decide` and extra axioms | `lean/` and `spec.crust`, the theorems listed in `note.json`, the same audit, stricter on `opaque` and `partial` |
| `check.sh quick`, `one`, `full`, `mutants`, `timing` | `check.sh quick`, `full` |
| `results/` with stored runs | `results/receipt.json` |
| Zcash pieces (Orchard keys, Tachyon proofs, ZIPs) | SVM pieces: Ed25519 accounts, the 1232-byte packet, the 1.4M CU transaction cap, sBPF v3, PQ key registry v1 commitments |
