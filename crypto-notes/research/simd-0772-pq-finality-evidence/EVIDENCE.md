# Evidence ledger (version 0.1.0-draft)

Milestone 4. Every item below has exactly one class. The machine-readable copy is [evidence-ledger.json](evidence-ledger.json). All items are author-run and **pending independent review**.

| Class | Meaning | What it does not mean |
|-|-|-|
| **model theorem/check** | A Lean kernel-checked statement about the abstract Crust model | Nothing about Alpenglow, any implementation or any network |
| **finite example** | One synthetic case run with `crust eval` and compared with a pinned expected outcome | Nothing beyond that case; not a theorem |
| **measured runtime result** | A timing, throughput or resource measurement | None recorded here |

**No runtime or cryptographic certification is claimed by this abstract model.** No ML-DSA code was run, no signature was generated or verified, and no performance was measured.

## Model theorems and checks

Source: [`spec/pq_finality_model.crust`](spec/pq_finality_model.crust). Receipt: [`receipts/pq_finality_model.receipt.json`](receipts/pq_finality_model.receipt.json) (SHA-256 `b0394e3d7334ad947a15a3368c578869ebfa9313959a5dd51530052afeb19e96`). Result: `crust prove` 16/16 proved (model-level); `crust verify` re-checked every obligation. Kernel: Lean 4.36.0. No `sorry`, `admit`, `native_decide` or added axioms.

| Obligation | Kind | Status | Axioms |
|-|-|-|-|
| `quorum_intersection_at_least_one_fifth` | model theorem (abstract, universally quantified) | kernel-checked | Classical.choice, Quot.sound, propext |
| `quorum_intersection_via_threshold_fn` | model theorem (abstract, universally quantified) | kernel-checked | Classical.choice, Quot.sound, propext |
| `small_overlap_rules_out_two_quorums` | model theorem (abstract, universally quantified) | kernel-checked | Classical.choice, Quot.sound, propext |
| `overlap_exceeds_part_below_one_fifth` | model theorem (abstract, universally quantified) | kernel-checked | Classical.choice, Quot.sound, propext |
| `joint_rule_rejects_60_and_59` | finite example checked in Lean | kernel-checked | none |
| `joint_rule_accepts_60_and_60` | finite example checked in Lean | kernel-checked | none |
| `joint_rule_rejects_59_and_60` | finite example checked in Lean | kernel-checked | none |
| `joint_rule_implies_single_epoch` | model theorem (abstract) | kernel-checked | propext |
| `counted_weight_scope` | model theorem (abstract) | kernel-checked | propext |
| `gap_stops_later_reporting` | model check (all boolean inputs, finite domain) | kernel-checked | propext |
| `first_gap_stops_all_reporting` | model check (all boolean inputs, finite domain) | kernel-checked | propext |
| `unbroken_chain_reports` | finite example checked in Lean | kernel-checked | none |
| `reporting_is_monotone_backwards` | model check (all boolean inputs, finite domain) | kernel-checked | none |
| `commitment_alone_is_not_finality` | model check (all boolean inputs, finite domain) | kernel-checked | none |
| `signatures_without_thresholds_are_not_finality` | finite example checked in Lean | kernel-checked | none |
| `all_four_conditions_support_assertion` | finite example checked in Lean | kernel-checked | none |

Scope notes:
- The four intersection obligations are abstract arithmetic over natural numbers. They are the counting core of the proposal's overlap argument, not the proposal's safety proof.
- Obligations over booleans are exhaustive for their finite input domain, but they cover only the four-epoch chain and the four-input predicate as modeled.
- The Lean model uses unbounded `Nat`, while Crust `u64` arithmetic is checked. The examples use weights up to 100.

## Finite examples

Source: [`fixtures/fixtures.json`](fixtures/fixtures.json), run by [`run_fixtures.py`](run_fixtures.py) through `crust eval` on [`model/pq_finality_evidence.crust`](model/pq_finality_evidence.crust). Receipts: [`receipts/fixtures-receipt.json`](receipts/fixtures-receipt.json) (SHA-256 `a59d7b04f4b459bfd337ff57545cc9b729d907c9a8d1c0b1bba23cd230466f6b`), [`receipts/fixtures-receipt.txt`](receipts/fixtures-receipt.txt), and 98 raw per-call receipts in [`receipts/eval/`](receipts/eval/).

| Group | Cases | Matched expected |
|-|-:|-:|
| continuity | 6 | 6 |
| four-notions | 5 | 5 |
| intersection | 10 | 10 |
| joint-epoch | 9 | 9 |
| records | 3 | 3 |
| rejected | 5 | 5 |
| **total** | **38** | **38** |

Two fresh runs, and a run on Crust `c8009ac` before `main` moved to `78c48df`, produced byte-identical receipts. Same-host repeatability only; no claim of determinism across unpinned hosts.

## Measured runtime results

| Measurement | Value | Where |
|-|-|-|
| None | — | Nothing was benchmarked for this draft |

## Signature conformance

None claimed. No ML-DSA-44 implementation or FIPS 204 test vector was used.
