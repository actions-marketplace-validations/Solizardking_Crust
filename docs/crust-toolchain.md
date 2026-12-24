# The Crust toolchain: compiler, prover, client

One language — Crust — for formally verifying programs on four
chains: **Solana, Bitcoin, Ethereum, Zcash**. A user writes a Crust
*spec* of a program's invariants; the compiler lowers it to a
per-chain verification package; the prover discharges the obligations
against a Lean kernel; the user gets a receipt that says exactly what
was checked, and no more.

## Fidelity law (read this first)

Every artifact in this pipeline carries one fidelity label, and the
compiler refuses to mint a label the pipeline cannot back:

- **`model-level`** — the obligation is a statement about the Lean
  *model* of the chain's execution semantics shipped in `chains/`.
  The kernel checked the model. This is the only label chain specs
  can carry today.
- **`fixture`** — the pre-existing conformance lane's label for
  fixture-transition receipts (`crust/verification-receipt/v1` via
  `core.evaluate`). Unrelated to chain specs.
- **`bytecode`** — a claim about deployed program bytecode. **Nothing
  in this toolchain produces bytecode-level evidence**, and a spec
  that asks for the label is a compile error.

Kernel evidence (`crust/kernel-check-evidence/v1`) and chain anchors
(`crust/chain-anchor/v1`) remain separate record types. Toolchain
receipts embed kernel evidence; they never embed an anchor, and
`crust verify` rejects a toolchain receipt that carries one.

Further honesty notes, stated once here and enforced in code:

- The chain models are *simplified* execution models. Each chain
  module lists what it abstracts away (`ABSTRACTS` in
  `chains/<chain>.py`): Solana account data/rent/CPI, the Bitcoin
  Script stack (a boolean predicate result), Ethereum gas and the
  storage trie (one slot), Zcash note plaintext/commitment tree/zk
  proofs. Conservation and guard discipline are what the models check.
- Spec helper functions are modeled over Lean `Nat` (unbounded);
  Crust's checked-u64 semantics (trap on overflow) are **not**
  preserved by the translation. Helper translation covers a pure
  subset (no `match`, no `trap`/`assert`, no if-without-else) and
  refuses the rest at compile time.
- `generate_checked_module` in `compiler/codegen_lean.py` is a separate
  translation for refinement proofs that does keep the checked-u64
  semantics. Each function returns `Option`, and `none` is a trap:
  overflow, underflow, a zero divisor, `trap`, a failed `assert`, or a
  u64 argument out of range. It covers the function layer of a module
  and refuses recursion and `return` inside an operand. Trap messages
  and policies are not modeled. It models `compiler/interp.py`, which
  the tests compare it with; it is not evidence about compiled bytes.
  `python3 -B tools/checked_u64.py` regenerates and checks the example
  in `examples/checked-u64`.
- Python mirrors of the chain transitions exist for differential
  spot-checks. Mirror/model agreement is reported as agreement,
  never as proof.

## Writing a spec

A chain spec is a `.crust` file whose first declaration is a `spec`
block (grammar in `compiler/spec.py`):

```crust
spec solana_transfer {
  chain solana;

  obligation transfer_moves_lamports {
    statement: "step [⟨100, 7⟩, ⟨50, 7⟩] ⟨0, 1, 30, true⟩ = some [⟨70, 7⟩, ⟨80, 7⟩]";
    proof: "by decide";
  }
}
```

`statement` is a Lean proposition over the chain model, carried
verbatim (and hash-pinned) by the compiler — Crust transports the
proposition to the kernel; it does not pretend to parse Lean.
`proof` is an optional Lean tactic script; without one, the prover
tries its automation ladder (`decide`, `simp` over the model
definitions, `omega`). Helper `fn`s may be declared before the
obligations and are translated into the model module.

## Commands (the `crust` client)

From the repository root (`./crust` or `python3 -m crustcli`):

```
crust check   <file.crust>
crust compile <spec.crust> --chain solana --out-dir <dir>
crust prove   <spec.crust> [--out <receipt.json>]
crust verify  <receipt.json>
crust gate
crust cu-report <elf> [--compare <other_elf>] [--json] [--asm]
crust idl-import <idl.json> --out-dir <dir>
crust idl-export <abi.json> --format anchor|codama [--abi-format auto|rootbit-abi-1]
crust client-gen <abi.json> --out-dir <dir> [--abi-format auto|rootbit-abi-1]
crust bench draft-amm|schedule-b [--against name=elf]
```

`cu-report` is a static sBPF ELF profiler (size, instruction CU bounds,
spills, calls). See [cu-report](cu-report.md). It does not execute the
program and is not a LiteSVM receipt.

Exit codes follow the conformance conventions: **0** ok / all
obligations proved / receipt verified; **2** invalid (compile error,
malformed, mismatched or overclaiming receipt); **3** unverifiable
or failed (open obligations, missing toolchain, IO errors).

`compile --chain` emits the verification package:
`<spec>.lean` (the model module) and `<spec>.obligations.json`
(schema `crust/obligations/v1`: per obligation, the statement, its
sha256 — of the statement text exactly as written, whitespace
stripped — and the fidelity label).

## The prover

`crust prove` discharges each obligation in order, recording every
attempt in the receipt:

1. **Local Lean kernel** (pinned toolchain, `lean-toolchain`:
   leanprover/lean4:v4.36.0). Provided proof first, then the
   automation ladder. The verdict derives only from the Lean exit
   code; the axiom list is read back from `#print axioms` in the
   same run and recorded per obligation. A refused obligation keeps
   its last refusal in the receipt.
2. **Prover v2 endpoint** (fallback, only when configured):
   `CRUST_PROVER_URL` + `CRUST_PROVER_API_KEY`. URL without key
   fails closed — recorded as not attempted, nothing submitted. A
   response counts only when it carries an explicit kernel-checked
   verdict; the receipt labels the obligation as endpoint-reported
   and *not locally replayable*.
3. **Aristotle intake** (fallback, only behind
   `CRUST_ARISTOTLE_LIVE=1`), through the existing conformance
   adapter and its verdict law (only a PROVED property on a COMPLETE
   task counts). Its caveats — host-only, not independently
   replayable, no SBF target — are copied into the receipt.

The receipt is a `crust/verification-receipt/v1` document of kind
`toolchain`, embedding the spec source, the model module, the
per-obligation records (status, backend, attempts, proof script and
its artifact hash, axioms, kernel evidence) and a summary.
`summary.verified` is true only when **every** obligation proved;
`crust verify` re-compiles the embedded source, rebuilds every
artifact, re-runs the kernel, compares axiom lists and evidence
digests, and rejects any receipt whose summary overclaims its
per-obligation statuses.

## The frozen corpus and the gate

Modeled on rattle-prover's frozen-manifest pattern:
`prover/corpus/` pins the four example specs, their obligations
manifests and their expected local-only receipts in
`prover/corpus/manifest.json`, which carries a sha256 per pinned
file plus `manifest_sha256` (the sha256 of the manifest with that
field removed, canonical serialization). `python3 -m prover.freeze`
regenerates the pins — an explicit act, never a side effect.
`crust gate` (or `python3 -m prover.gate`) runs the whole corpus
through compile → prove → verify and prints the scoreboard; any
drift between disk and manifest fails the gate.

## Worked examples (all model-level)

- **Solana** (`chains/examples/solana_transfer.crust`) — a
  program-owned transfer: lamports move, total is conserved,
  unsigned / unowned / insufficient transfers are rejected (the last
  two as general theorems over the model, via its guard lemmas).
- **Bitcoin** (`chains/examples/bitcoin_spend.crust`) — a UTXO
  spend: value moves with a 5000-sat fee, overspend / script failure
  / missing input are rejected (missing input also in general form).
- **Ethereum** (`chains/examples/ethereum_call.crust`) — a message
  call: value moves, the destination storage slot is written, total
  balance conserved, insufficient balance rejected (concrete and
  general).
- **Zcash** (`chains/examples/zcash_spend.crust`) — a shielded
  spend: pool conservation, nullifiers recorded, double spend and
  non-conserving spends rejected (already-nullified also in general
  form).

Current gate standing: **18/18 obligations proved** (5 Solana,
4 Bitcoin, 4 Ethereum, 5 Zcash), local kernel only.

## Modeled on rattle-prover — and where Crust differs

The prover's *discipline* follows the dev's `rattle-prover`
(harness layout read from the local checkout): the frozen,
self-hashed corpus manifest; statement pinning by sha256 of the
text as written; the verdict-of-record rule (a claim counts only
when the real checker accepts it, with the axiom audit attached and
the last refusal kept for open goals); and the gate-run scoreboard.

Crust differs in that: the language being proved is **Crust itself**,
not Rattle/AnTT — there is no AnTT dependency and no AnTT verdict is
claimed for any Crust artifact; the checker of record is the **Lean
kernel** (rattle-prover's is `antt check` / `antt-core`); receipts
use Crust's own `crust/verification-receipt/v1` +
`crust/kernel-check-evidence/v1` records instead of rattle-prover's
receipt writer; and Crust's fallback backends (prover v2 endpoint,
Aristotle intake) have no rattle-prover counterpart — their evidence
is labeled with its provenance and never upgraded to a local kernel
verdict.

See [the workbench guide](crust-workbench.md) to inspect model coverage and compact source as you save on Mac or Linux.
