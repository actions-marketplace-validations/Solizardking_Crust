# Candidate research note: post-quantum finality evidence (SIMD 0772)

**Status: independent research draft, dated 2026-12-24. Not a SIMD submission, not a funded bounty, not a submitted `notes/svm-*` note.** It sits under `research/`, next to the [candidate svm-000004 roadmap](../svm-000004-evidence-roadmap/README.md), because it is a research plan with a small checked model, not a note that has passed review. Nothing here is merged, published or endorsed by anyone.

Prepared with AI assistance (see "AI contribution disclosure" below) for the owner to review.

## Motivation

[SIMD 0772](https://github.com/solana-foundation/solana-improvement-documents/pull/772), merged as a draft standard, proposes an opt-in post-quantum finalization signal for Alpenglow using ML-DSA-44. Crust, PQai and the SVM crypto-notes series could supply an additional, independent evidence layer for reasoning about that signal. A merged proposal is not evidence that any feature has activated on a live network.

## What this draft contains

| File | Purpose |
|-|-|
| [SOURCES.md](SOURCES.md) | Source and evidence index with pinned revisions (milestone 1) |
| [sources.json](sources.json) | The same index, machine-readable |
| [CONCEPTS.md](CONCEPTS.md) | Key commitment vs proof of possession vs valid signature vs consensus finality assertion (milestone 2) |
| [EXAMPLES.md](EXAMPLES.md) | Benign weighted-intersection and single-epoch vs joint-epoch examples, with assumptions (milestone 3) |
| [EVIDENCE.md](EVIDENCE.md) | Versioned evidence ledger: model theorems/checks, finite examples, measured runtime results (milestone 4) |
| [evidence-ledger.json](evidence-ledger.json) | The ledger, machine-readable |
| [REVIEW-CHECKLIST.md](REVIEW-CHECKLIST.md) | Short independent-review checklist (milestone 5) |
| [PUBLIC-SUMMARY-DRAFT.md](PUBLIC-SUMMARY-DRAFT.md) | Public-facing summary, **draft for owner review, not for publication** |
| [model/pq_finality_evidence.crust](model/pq_finality_evidence.crust) | Executable Crust model (standalone functions, run with `crust eval`) |
| [spec/pq_finality_model.crust](spec/pq_finality_model.crust) | Same arithmetic as a Crust spec with 16 Lean obligations |
| [fixtures/fixtures.json](fixtures/fixtures.json) | 38 synthetic cases with pinned expected outcomes, including 5 invalid inputs that must be rejected |
| [run_fixtures.py](run_fixtures.py) | Offline runner that writes human-readable and JSON receipts |
| [receipts/](receipts/) | Committed receipts: Lean proof receipt, fixture summary (JSON + text), 98 raw `crust eval` receipts |
| [check.sh](check.sh) | Reruns everything from a clean checkout |

## Scope

Weighted quorum arithmetic and the continuity of evidence across abstract epochs, using invented identities (aster, birch, cedar, dogwood, elm, fir) and invented weights. The note states assumptions instead of claiming a security proof of Alpenglow.

## Non-goals

No consensus implementation, attack simulation, live validator operations, key generation or migration, production deployment, network interaction, or mainnet transaction. No changes to upstream repositories. No assertion of network-wide post-quantum security, liveness, or Solana Foundation endorsement.

## Summary of results (author-run, pending independent review)

- **Model proof:** `crust prove` reports 16 of 16 obligations proved in Lean 4.36.0, and `crust verify` re-checks the receipt. Four obligations are the abstract weighted-intersection counting lemmas; the rest are finite checks or small structural facts about the joint-epoch rule, the continuity chain and the four-notions predicate.
- **Finite examples:** 38 of 38 synthetic cases matched their pinned expected outcomes (98 `crust eval` calls). Two fresh runs produced byte-identical receipts.
- **Measured runtime results:** none. Nothing was benchmarked, and no runtime or cryptographic certification is claimed.

## Language boundary (Crust at `78c48df`)

- Supported and used: standalone functions and `spec` helpers over `u64` and `bool`, `if`/`else`, `let`, `+ - *`, comparisons, `&&`, `||`; `crust eval` runs standalone functions offline and writes a JSON receipt per call; `crust prove` proves `spec` obligations in Lean.
- Not supported: array types (`[u64; 4]` fails to parse with "unexpected character '['") and loops. So the six invented identities are passed as separate scalar parameters instead of a set or list.
- Recursion parses and runs in `crust eval`, but a recursive helper failed in `crust prove` ("fail to show termination"), so the model avoids recursion.
- `crust eval` does not accept `spec` files (compile error CSB-E014). That is why the executable model and the proof spec are two files; `check.sh` compares their shared function bodies.
- Crust `u64` arithmetic is checked (overflow or underflow is a typed error). The Lean model uses unbounded `Nat`. All weights here are at most 100, far below 2^64.
- The model does not encode sets, "distinct vote accounts", signature verification, ancestry, replay or networking. Those are assumptions or out of scope, listed in [EXAMPLES.md](EXAMPLES.md).

## Rerun

```sh
git clone https://github.com/Solizardking/Crust.git /tmp/crust && git -C /tmp/crust checkout 78c48dfa9612232755bfd5c9d8ab7ab1c8e88c96
# Lean 4.36.0 must be on PATH for crust prove
cd research/simd-0772-pq-finality-evidence
CRUST=/tmp/crust/crust ./check.sh
```

## AI contribution disclosure

This draft, its Crust model, fixtures, runner and receipts were prepared by an AI coding assistant (Clawd) at the owner's request on 2026-12-24. The owner has not reviewed it yet. Every result above was produced by running the pinned Crust toolchain locally; no result is taken from another party's report.

## Acceptance (from the owner's proposal)

Independently repeatable offline mathematical evidence, explicit assumptions, no unsupported production claims. This is a research plan, not a completed proof or a funded bounty.
