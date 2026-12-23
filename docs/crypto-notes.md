# Crust research notes for the SVM (`crust-svm-research/v1`)

`crust note` packages a piece of Solana/SVM research as a directory that states claims and
links each one to evidence Crust can re-check. The format of the directory, and of its claim
and trust sections, follows Anthropic's
[crypto-notes](https://github.com/anthropics/crypto-notes) repository. Only the format is
borrowed: no cryptography from those notes is reused, and the profile runs only checks that
Crust already has (`PqShield.lean`, `stdlib/pq.crust`, `pq_shield.py`, `pq_registry.py`,
`crust prove`, `crust verify-artifact`, `verify/cu_report.py`, `verify/wide_expr.py`).

    crust note init <dir> --chain solana [--id ID] [--title TEXT] [--force]
    crust note check <dir> [--mode quick|full] [--out receipt.json] [--json] [--no-soundness]
    crust note validate <receipt.json> [--note <dir>]

The worked example is
[`examples/crypto-notes/svm-hybrid-pq-authorization/`](../examples/crypto-notes/svm-hybrid-pq-authorization/README.md):
a hybrid Ed25519 + ML-DSA-44 authorization rule with no escape hatch.

For the independent SVM submissions, see [the contribution guide and pinned research collection](CONTRIBUTING-SVM.md).

## What crypto-notes does, and what we take

These are read from `notes/000000-readme/README.md`, `notes/000012-pq-zcash/` (README.md,
REQUIREMENTS.md, SOUNDNESS.md, check.sh, lean/) and `notes/000011-bitcoin-upgrade/`
(README.md, SOUNDNESS.md, check.sh) at commit `a9d52cd5` of that repository.

- A note's README states the result and ends with a section on what is proved and how to
  check it (000012: "What is proved, and how to check it"; 000011: "Proofs and checks").
- `SOUNDNESS.md` gives each main claim a word from a fixed table (000012: proved, proved°,
  checked, tested, argued, assumed, trusted), the assumptions it rests on (A1 to A8) and a
  trusted base (T1 to T7).
- The Lean proofs rely on no axioms beyond the three standard ones, and an audit "fails on
  `sorry`, `native_decide`, `bv_decide` and any axiom beyond the three" (000012 SOUNDNESS.md,
  Trusted base). Theorems are listed in `lean/claims.txt` and their statements pinned by
  hash in `lean/claims.lock`.
- `check.sh` has levels: `quick`, `one`, `full`, `mutants`, `timing` in 000012; stored runs
  live in `results/`.
- Both notes separate proofs about models from programs that are tested: "The proofs
  concern models; the prototypes are tested, not proved" (000012 README) and "No theorem
  concerns code" (000011 SOUNDNESS.md).

This profile keeps that skeleton and makes the separation mechanical.

## The three evidence classes

Every evidence item belongs to exactly one class, set by its `kind`, and gets a label from
that class's list. A claim names one class and may cite only evidence of that class, so a
measurement can never be the support for a "proved", and a Lean theorem can never stand in for
a bytecode check.

| Class | Kinds | Labels |
|-|-|-|
| `model_proofs` | `lean-file` (a core-Lean file and its listed theorems), `crust-spec` (a Solana chain spec whose obligations `crust prove` discharges) | `proved`, `not_run`, `failed` |
| `signature_conformance` | `registry-intent-vectors` (fixtures/pq-registry-intent-v1.json through `pq_registry.verify_all_and_advance`), `registry-v1-commitments` (fixtures/pq-key-registry-v1.json: records, commitments, inclusion proofs), `pq-shield-policy` (all inputs of `stdlib/pq.crust`), `pq-shield-detached` (`pq_shield.demo()` round trip) | `conformant`, `checked`, `tested`, `fail-closed`, `not_run`, `failed` |
| `executable` | `sbpf-build` (build with an sbpf target, static size and CU via `verify/cu_report.py`), `sbpf-wide-expr-proof` (Z3 check that the bytes compute the source), `sbpf-verify-artifact` (`crust verify-artifact` with an ABI profile), `sbpf-pq-gate-proof` (Z3 check of an `sbpf-pq-gate` ELF against its source and a hand-written rule, `verify/pq_gate.py`), `sbpf-litesvm-cases` (the gate's exit paths in LiteSVM, with CU per path), `sbpf-lean-correspondence` (Z3 plus a LiteSVM grid that must equal a kernel-checked table in a Lean file), `size-budget` (byte sums against the 1232-byte packet or, with `"limit": "tx-v1"`, a 4096-byte v1 transaction), `onchain-program` (a deployed program against a pinned SHA-256; reads a public RPC, only with `--online`), `devnet-tx` (a transaction signature, only ever `referenced`) | `symbolic-checked`, `replayed`, `matched`, `measured`, `computed`, `referenced`, `not_run`, `failed` |

- **proved**: the static audit passed, `leanchecker` replayed the compiled file through Lean's
  kernel, and the theorems' axioms, read from that file by a separate process
  (`prover/lean_audit.py`), are within `propext`, `Classical.choice`, `Quot.sound`. For a
  `crust-spec`, every obligation is proved and its recorded axioms are within those three.
- The audit strips comments and strings and refuses `sorry`, `admit`, `axiom`,
  `native_decide`, `bv_decide`, `decide!`, `opaque`, `partial`, `unsafe`, `extern`,
  `implemented_by`, `ofReduceBool` and `trustCompiler` anywhere in the file (crypto-notes
  allows some of these away from its listed theorems through a basis file; v1 has none, so it
  refuses them everywhere). It also fails when a listed theorem is not declared.
- **fail-closed** means no vector was wrongly accepted, but not every vector was replayed
  (for example, ML-DSA cases without the provider) or some were refused for a different
  reason than the reference gives.
- **measured** is static: read from the ELF bytes, not timed on a validator.
- **matched**: the program's bytes had the pinned hash at the recorded slot. Without `--online` the
  item is `not_run`. The receipt records the upgrade authority: an upgradeable program can change.
- **referenced**: Crust neither fetches nor re-executes a devnet transaction. The receipt
  records `fetched: false` and `re_executed: false`.
- A claim is **partial** when its evidence is `fail-closed`, and the verdict is `incomplete` when
  vectors were skipped for want of a provider.
- **not_run** is never counted as passing. A missing Lean, ML-DSA provider or `z3-solver`
  produces `not_run` with the reason.

## SVM constants

The receipt records the SVM facts the profile is about, and refuses a receipt that changes
them: Ed25519 account keys (32-byte keys, 64-byte signatures), the 1232-byte packet, the
1,400,000 CU transaction cap, sBPF v3, and the `clawd-pqkr-v1` PQ key registry format.
ML-DSA-44 sizes (1,312-byte keys, 2,420-byte signatures) and the 120-byte registry record are
read from `pq_registry.py`, so a note and the verifier cannot disagree. `sbpf-build` fails
unless the ELF is sBPF v3, its static CU bound exists (no loops, no `callx`) and is within the
cap.

## A note directory

    README.md         ## Claim, ## What is proved, ## What is trusted, ## How to check (required)
    note.json         the manifest: profile, chain, evidence by class, claims, assumptions, trusted
    spec.crust        optional Crust chain spec (chain solana)
    lean/             core-Lean files and lean-toolchain
    check.sh          ./check.sh quick | full
    SOUNDNESS.md      generated from the receipt; do not edit
    results/receipt.json

Paths in `note.json` are relative to the note, or start with `crust:` for a file of the Crust
checkout (`crust:fixtures/pq-key-registry-v1.json`). A path may not leave its root. A vector
file may carry a `sha256` pin; a mismatch fails the item.

`crust note init` writes a scaffold that passes `crust note check` as written: a two-theorem
Lean model, a one-obligation spec, the registry v1 vectors and an Ed25519 size budget. Only
`--chain solana` is accepted.

## Checking and exit codes

`crust note check` validates the manifest, checks the README headings, runs every item, and
writes `results/receipt.json` and `SOUNDNESS.md`. The verdict is `fail` if any item failed or
the README lacks a section, `incomplete` if any item is `not_run`, and `pass` otherwise.

| Mode | pass | incomplete | fail | malformed note |
|-|-|-|-|-|
| `quick` | 0 | 0 | 2 | 2 (3 if `note.json` is missing) |
| `full` | 0 | 3 | 2 | 2 |

`crust note validate` re-checks a receipt without running anything: its fields, the class of
every item, every label against its class, that a `proved` item has a passing audit, that no
devnet item is labeled other than `referenced`, that each claim cites only its own class and
carries the labels and status its evidence gives, the summary, the fixed `boundaries` (all
false) and the verdict. With `--note`, it also re-hashes `note.json` and every file the
receipt names. Exit 0 when valid, 2 when not, 3 when unreadable.

The JSON Schema in [`schemas/crust-svm-research-v1.schema.json`](schemas/crust-svm-research-v1.schema.json)
describes both the manifest (`kind: note`) and the receipt (`kind: receipt`). It is
structural only; class separation across claims, verdicts and hashes are enforced by
`crustcli/note.py`.

## Limits

- `lean-file` runs `lean <file>` on one file with core Lean; files that need Mathlib or a lake
  project are out of scope for v1.
- A model proof is about a model. `crust-spec` models are Crust's model-level chain modules;
  nothing in `model_proofs` concerns sBPF bytes.
- `registry-intent-vectors` and `pq-shield-detached` need `cryptography` with ML-DSA
  (`requirements-pq.txt`); `sbpf-wide-expr-proof` and the symbolic part of
  `sbpf-verify-artifact` need `z3-solver`; LiteSVM replay, `sbpf-litesvm-cases` and the grid of
  `sbpf-lean-correspondence` need `solders`.
- `sbpf-lean-correspondence` is executable evidence even though it names a Lean file: it checks
  that executed bytes reproduce the Lean file's table. The theorem that the Lean function matches
  the table is a separate `lean-file` item in `model_proofs`, and neither class cites the other.
- The profile builds and measures; it never deploys, signs, sends or fetches a transaction. The
  one network read is `onchain-program` with `--online`.
- Checking a note elaborates its Lean files, and elaboration can run code. The verdict cannot be
  faked that way, but the check is not a sandbox: run other people's notes in a container.
