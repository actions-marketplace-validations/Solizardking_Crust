# Benign mathematical examples

Milestone 3. All identities and weights are invented. No validator records, transactions, keys or network data are used. The full run output is in [receipts/fixtures-receipt.txt](receipts/fixtures-receipt.txt).

## Invented records

| Identity | aster | birch | cedar | dogwood | elm | fir | total |
|-|-:|-:|-:|-:|-:|-:|-:|
| Epoch E | 30 | 25 | 20 | 15 | 6 | 4 | 100 |
| Epoch E+1 | 27 | 23 | 22 | 16 | 12 | 0 (not admitted) | 100 |
| Epoch E+1 (alternative) | 25 | 22 | 21 | 20 | 12 | 0 (not admitted) | 100 |

A weight of 0 means "not admitted in that epoch". In these records fir is admitted in E but not in E+1.

## Assumptions

These assumptions are stated, not checked by the model:

1. **Trusted records.** The epoch records (which identities are admitted, and their weights) are taken as given and correct. The proposal makes the same kind of assumption when it says verifiers assume the current vote account set and keys as trusted, and it explains that an epoch without a direct proof could leave the next epoch's records untrustworthy.
2. **Signature validity is an input.** Whether an identity has a "valid vote" is a boolean supplied by the fixture. The model verifies no ML-DSA-44 signature and makes no claim about signature security.
3. **Signer set S.** In joint-epoch cases, S is computed as "voted and admitted in both epochs", matching the proposal's definition of S as distinct vote accounts admitted in both `E` and `E + 1` with a valid vote. Distinctness is automatic here because each invented identity appears once.
4. **No ancestry, replay or networking.** The model does not represent block ancestry, the voting rules validators follow, replay, or message transport.
5. **Abstract epochs.** Continuity cases use four abstract epochs after activation. "Has a direct proof" is a given boolean per epoch.
6. **Weighted sets are consistent.** The intersection lemmas assume `weight(A) + weight(B) <= total + weight(A ∩ B)`, which holds when A and B are subsets of one record and weights are counted once per identity.

## Weighted-set quorum intersection

Abstract statement (proved, `quorum_intersection_at_least_one_fifth`): if `5·wA ≥ 3·total`, `5·wB ≥ 3·total` and `wA + wB ≤ total + overlap`, then `5·overlap ≥ total`. In words: two quorums of at least 60% overlap in at least 20%.

Finite examples in epoch E:

| Case | Sets | Weights | Overlap |
|-|-|-|-|
| QI-01..03 | A = {birch, cedar, dogwood}; B = {aster, cedar, elm, fir} | 60 and 60 | {cedar} = 20, exactly one fifth |
| QI-05..06 | C = {aster, birch, elm}; D = {birch, cedar, dogwood} | 61 and 60 | {birch} = 25 |
| QI-07..08 | F = {aster, birch} (not a quorum); D = {birch, cedar, dogwood} | 55 and 60 | {birch} = 25; the bound does not apply because F is below 60 |
| RJ-01 | claimed overlap 10 with two 60-weight sets | — | rejected: 100 + 10 − 60 − 60 underflows, so the inputs are inconsistent with one record |

The proved lemma `overlap_exceeds_part_below_one_fifth` is the counting step behind the proposal's "strictly less than 20%" assumption: an overlap of at least 20% cannot lie entirely inside a part weighing strictly less than 20%. The model has no notion of honest or Byzantine participants; "part" is only a weight. Turning this counting step into a statement about honest validators also needs the proposal's ancestry-rule assumption, which is not modeled here.

## Single-epoch evidence vs joint-epoch evidence

The proposal requires both tallies. Its "Alternatives Considered" section explains why counting only the block's epoch is not enough.

| Case | Voters | S (admitted in both) | stake(E, S) | stake(E+1, S) | Joint rule | Block epoch only (on voters' E weight) |
|-|-|-|-:|-:|-|-|
| JE-01 | aster, birch, cedar | same | 75 | 72 | direct proof | accepts |
| JE-02 | aster, cedar, elm, fir | aster, cedar, elm | 56 | 61 | no direct proof | accepts (voters weigh 60 in E) |
| JE-03 | aster, birch, elm | same | 61 | 59 (alternative E+1) | no direct proof | accepts |
| JE-04 | aster, cedar, elm | same | 56 | 61 | no direct proof | rejects |
| JE-05 | birch, cedar, dogwood | same | 60 | 61 | direct proof | accepts |
| JE-06 | all six | aster, birch, cedar, dogwood, elm | 96 | 100 | direct proof | accepts |

JE-02 shows the membership restriction: the voters reach 60 in E, but fir is not admitted in E+1, so fir drops out of S and S weighs 56 in E. JE-03 shows the second tally: 61 in E but 59 in E+1. JE-07 and JE-08 repeat the proposal's own abstract numbers: 60/59 fails, 60/60 passes. The proved lemma `joint_rule_implies_single_epoch` says the joint rule never accepts when the block-epoch tally alone would reject.

"Single-epoch evidence" here means only that the block's own epoch tally reaches 60%. It is not a direct post-quantum proof.

## Epoch continuity

Reporting for an epoch needs a direct proof in that epoch and in every earlier epoch since activation.

| Case | Direct proof in epochs 1–4 | Reported for epochs 1–4 | Last reported epoch |
|-|-|-|-|
| EC-01 | yes, yes, yes, yes | yes, yes, yes, yes | 4 |
| EC-02 | yes, yes, **no**, yes | yes, yes, no, no | 2 |
| EC-03 | **no**, yes, yes, yes | no, no, no, no | 0 |
| EC-04 | yes, **no**, yes, yes | yes, no, no, no | 1 |
| EC-05 | yes, yes, yes, **no** | yes, yes, yes, no | 3 |
| EC-06 | EC-02 after the epoch 3 gap is filled late | yes, yes, yes, yes | 4 |

EC-02 shows the difference between single-epoch and continuing evidence: epoch 4 has its own direct proof, yet it is not reported because epoch 3 is missing. The proved lemmas `gap_stops_later_reporting`, `first_gap_stops_all_reporting` and `reporting_is_monotone_backwards` state this for the abstract four-epoch chain.

## Full run output

```text
SIMD 0772 synthetic fixtures: offline Crust evaluation
model sha256:    64389abc72d885d4da70e38406ee9e57f4ba7b7cb67f88f4e3f310ef2dccefff
fixtures sha256: 746868f7188d9e14334ff5a272da2f4de524068e6ed2b5d4b04b9806ff3cccb9
toolchain:       crust 0.1.0
evidence class:  finite examples; no runtime or cryptographic certification


## Epoch records (invented identities and weights)
[PASS] T-01: Epoch E record: aster 30, birch 25, cedar 20, dogwood 15, elm 6, fir 4 -> total(E) = 100
         observed: 100
[PASS] T-02: Epoch E+1 record: aster 27, birch 23, cedar 22, dogwood 16, elm 12, fir 0 (fir not admitted) -> total(E+1) = 100
         observed: 100
[PASS] T-03: Alternative epoch E+1 record: aster 25, birch 22, cedar 21, dogwood 20, elm 12, fir 0 -> total(E+1) = 100
         observed: 100

## Weighted-set quorum intersection
[PASS] QI-01: Quorum A = {birch, cedar, dogwood} weighs 60 of 100 in epoch E
         observed: 60
[PASS] QI-02: Quorum B = {aster, cedar, elm, fir} weighs 60 of 100 in epoch E
         observed: 60
[PASS] QI-03: A and B overlap only in {cedar}, weight 20 of 100: the one-fifth bound is tight in this example
         observed: 20
[PASS] QI-04: Consistency slack total + overlap - w(A) - w(B) = 100 + 20 - 60 - 60 = 0 (consistent)
         observed: 0
[PASS] QI-05: Quorum C = {aster, birch, elm} weighs 61 of 100 in epoch E
         observed: 61
[PASS] QI-06: C and D (={birch, cedar, dogwood}, 60) overlap in {birch}, weight 25 >= 20
         observed: 25
[PASS] QI-07: Set F = {aster, birch} weighs 55 of 100: below 60, not a quorum
         observed: 55
[PASS] QI-08: Non-quorum F and quorum D overlap in {birch}, weight 25: the bound only applies when BOTH sets reach 60
         observed: 25
[PASS] QI-09: 5*55 = 275 < 300 = 3*100, so 55 of 100 misses the threshold
         observed: false
[PASS] QI-10: 5*60 = 300 >= 300 = 3*100, so 60 of 100 meets the threshold
         observed: true

## Joint-epoch rule (S = voters admitted in both epochs)
[PASS] JE-01: S = {aster, birch, cedar}: 75 in E, 72 in E+1 -> direct proof
         S={aster, birch, cedar} stake(E,S)=75/100 stake(E+1,S)=72/100; direct_proof=true; single_epoch_only=true
[PASS] JE-02: Voters {aster, cedar, elm, fir} reach 60 in E, but fir is not admitted in E+1, so S = {aster, cedar, elm} weighs 56 in E -> no direct proof
         S={aster, cedar, elm} stake(E,S)=56/100 stake(E+1,S)=61/100, voters' epoch-E weight 60; direct_proof=false; single_epoch_only=true
[PASS] JE-03: S = {aster, birch, elm}: 61 in E, 59 in the alternative E+1 record -> no direct proof
         S={aster, birch, elm} stake(E,S)=61/100 stake(E+1,S)=59/100; direct_proof=false; single_epoch_only=true
[PASS] JE-04: S = {aster, cedar, elm}: 56 in E, 61 in E+1 -> no direct proof
         S={aster, cedar, elm} stake(E,S)=56/100 stake(E+1,S)=61/100; direct_proof=false; single_epoch_only=false
[PASS] JE-05: S = {birch, cedar, dogwood}: 60 in E, 61 in E+1 -> direct proof
         S={birch, cedar, dogwood} stake(E,S)=60/100 stake(E+1,S)=61/100; direct_proof=true; single_epoch_only=true
[PASS] JE-06: All six voted: S excludes fir (not admitted in E+1); 96 in E, 100 in E+1 -> direct proof
         S={aster, birch, cedar, dogwood, elm} stake(E,S)=96/100 stake(E+1,S)=100/100; direct_proof=true; single_epoch_only=true
[PASS] JE-07: Abstract totals: 60 of 100 in E and 59 of 100 in E+1 -> no direct proof (the proposal's own numeric example)
         observed: false
[PASS] JE-08: Abstract totals: 60 of 100 in both epochs -> direct proof
         observed: true
[PASS] JE-09: The rejected alternative (block epoch only) would accept 60 of 100 in E regardless of E+1
         observed: true

## Epoch continuity of reporting
[PASS] EC-01: Direct proofs in epochs 1-4: reporting continues through epoch 4
         direct proofs by epoch ['yes', 'yes', 'yes', 'yes']; reported ['yes', 'yes', 'yes', 'yes']; last reported epoch 4
[PASS] EC-02: Epoch 3 has no direct proof: reporting stops from epoch 3 on, even though epoch 4 has one
         direct proofs by epoch ['yes', 'yes', 'no', 'yes']; reported ['yes', 'yes', 'no', 'no']; last reported epoch 2
[PASS] EC-03: Epoch 1 (activation) has no direct proof: nothing is reported
         direct proofs by epoch ['no', 'yes', 'yes', 'yes']; reported ['no', 'no', 'no', 'no']; last reported epoch 0
[PASS] EC-04: Epoch 2 has no direct proof: only epoch 1 is reported
         direct proofs by epoch ['yes', 'no', 'yes', 'yes']; reported ['yes', 'no', 'no', 'no']; last reported epoch 1
[PASS] EC-05: Epoch 4 has no direct proof: epochs 1-3 stay reported
         direct proofs by epoch ['yes', 'yes', 'yes', 'no']; reported ['yes', 'yes', 'yes', 'no']; last reported epoch 3
[PASS] EC-06: The epoch 3 gap from EC-02 is filled late by a direct proof for epoch 3: pending epochs are processed in order and reporting resumes
         direct proofs by epoch ['yes', 'yes', 'yes', 'yes']; reported ['yes', 'yes', 'yes', 'yes']; last reported epoch 4

## Commitment / possession / signature / finality assertion
[PASS] FN-01: Key commitment recorded only -> no finality assertion
         observed: false
[PASS] FN-02: Commitment + proof of possession -> no finality assertion
         observed: false
[PASS] FN-03: Commitment + proof of possession + valid signatures, thresholds not met -> no finality assertion
         observed: false
[PASS] FN-04: Thresholds met as arithmetic, but no recorded key, possession proof or valid signature -> no finality assertion
         observed: false
[PASS] FN-05: All four hold -> the model's finality-assertion predicate is true (still only a model predicate)
         observed: true

## Synthetic invalid inputs that must be rejected
[PASS] RJ-01: Claimed overlap 10 with two 60-weight sets in a 100 record is inconsistent (100 + 10 - 60 - 60 < 0): rejected by checked arithmetic
         observed: ArithmeticUnderflow (CSB-E006)
[PASS] RJ-02: A weight given as a string is rejected by type checking
         observed: TypeMismatch (CSB-E004)
[PASS] RJ-03: A record with five weights instead of six is rejected (reported as a type mismatch)
         observed: TypeMismatch (CSB-E004)
[PASS] RJ-04: Weights that overflow u64 are rejected, never wrapped
         observed: ArithmeticOverflow (CSB-E005)
[PASS] RJ-05: A membership flag given as 1 instead of true/false is rejected
         observed: TypeMismatch (CSB-E004)

Result: 38/38 cases matched their expected outcome (98 model calls).
```
