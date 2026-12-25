# Independent Rerun Report: `RERUN-03` (`EV-0006`, `EV-0034`, `EV-0035`)

- **Slot:** `RERUN-03` (models) — Issue [#444](https://github.com/Solizardking/Crust/issues/444)
- **Contributor:** `@dog-bean` (fork: `https://github.com/dog-bean/Crust`)
- **Date (UTC):** `2026-12-25`
- **Repository Base (`main` at clone time):** `Solizardking/Crust` @ `70cb54b6d86a9ab56465de844a9b5a422a8e7ef7`
- **Scope:** Strictly offline on local machine; no wallets, keys, transactions, or live programs. Catalog files untouched.

---

## 1. Environment & Tool Versions

- **Operating System:** Ubuntu 24.04 LTS on WSL2 (`Linux 6.18.58.1-microsoft-standard-WSL2 #1 SMP PREEMPT_DYNAMIC Tue Oct 27 00:24:11 UTC 2026 x86_64 x86_64 x86_64 GNU/Linux`)
- **Processor:** AMD Ryzen 7 H 255 w/ Radeon 780M (`x86_64`, 16 logical CPUs)
- **Lean:** `Lean (version 4.36.0, x86_64-unknown-linux-gnu, commit 611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9, Release)` (installed via `elan 4.5.0`; `CRUST_LEAN=/root/.elan/bin/lean`)
- **Python:** `Python 3.12.3`
- **Bash:** `GNU bash, version 5.2.21(1)-release (x86_64-pc-linux-gnu)`
- **Git:** `git version 2.43.0`
- **Optional tools not installed in this WSL2 environment:** `z3` (`false`), ML-DSA provider (`false`) — neither is required by `RERUN-03`'s three results, as noted in the `EV-0006` receipt diff below.

---

## 2. Summary Table

| Result | Pinned Commit | Rerun Exit Code | Verdict / Match vs Saved Receipt | Deliberate Local Break Exit Code |
| :--- | :--- | :---: | :--- | :---: |
| `EV-0006` | `4056fca86b2b4eec3fa06daf40b34d0c0de42a72` | `0` (`16s`) | **Match** (`verdict: pass (full)`; all 5 claims, 7 size budgets, 2 model proofs & axioms match identically; only local toolchain metadata lines differ) | `2` (`verdict: fail (full)`, `C1 [model_proofs]: failed`) |
| `EV-0034` | `81843905c8e375709a5eb621da1b59fd3a9b5450` | `0` (`53s`) | **Full match** (all 16/16 obligations `kernel re-check accepted, axioms match`; saved file SHA-256 matches record & catalog) | `2` (`statement substitution refused`, and `model drift` after hash sync) |
| `EV-0035` | `81843905c8e375709a5eb621da1b59fd3a9b5450` | `0` (`64s`) | **Full match** (all 15/15 obligations `kernel re-check accepted, axioms match`; saved file SHA-256 matches record & catalog) | `2` (`statement substitution refused`, and `model drift` after hash sync) |

---

## 3. Result-by-Result Verification

### 3.1 `EV-0006` — Which post-quantum signatures fit in a transaction (`SVMN-0002`)

#### Pinned Checkout & Command
```sh
git checkout 4056fca86b2b4eec3fa06daf40b34d0c0de42a72
export CRUST_LEAN="$(which lean)"
svm-notes/notes/svmn-0002-pq-signature-sizes/check.sh full
```

- **Exit code:** `0` (elapsed `16s`)
- **Final output:**
```text
[model_proofs]
  spec (crust-spec): proved
  lean (lean-file): proved
[signature_conformance]
[executable]
  fn-dsa-packet (size-budget): computed
  fn-dsa-key-packet (size-budget): computed
  fn-dsa-key-v1 (size-budget): computed
  ml-dsa-packet (size-budget): computed
  ml-dsa-key-v1 (size-budget): computed
  ml-dsa-two-v1 (size-budget): computed
  slh-dsa-v1 (size-budget): computed
C1 [model_proofs]: supported
C2 [model_proofs]: supported
C3 [executable]: supported
C4 [executable]: supported
C5 [executable]: supported
receipt -> results/receipt.json
verdict: pass (full)
```

#### Comparison Against Saved Receipt
- Saved receipt at commit `4056fca86b2b4eec3fa06daf40b34d0c0de42a72`:
  - `svm-notes/notes/svmn-0002-pq-signature-sizes/results/receipt.json`
  - Saved SHA-256: `0c868651923655537c9eb8a0df8475ae35996122c255170f14f99e6cace57f3d` (matches `evidence/catalog/records.json`)
- Rerun SHA-256: `00fcb388fbd7ac97e35a200eda4b0e65833750eebdd98a08d0553a6499b9efb1`
- **Exact diff:** Running `check.sh full` regenerates `results/receipt.json` and `SOUNDNESS.md` in place. Every substantive field—all 5 claims (`C1`–`C5`), all 7 computed byte budgets (`666`, `1563`, `1563`, `2420`, `3732`, `4840`, `7856`), both model proofs (`spec.crust` SHA-256 `920bfedd...` with 2 obligations and empty axioms; `lean/Note.lean` SHA-256 `f5cc37f5...` with 4 theorems and axioms `["Quot.sound", "propext"]`), `manifest_sha256` (`1aaa9c50...`), `svm` parameters, and `verdict: "pass"`—matched **byte-for-byte identically**. The **only** differences were the local environment probe fields:

```diff
diff --git a/svm-notes/notes/svmn-0002-pq-signature-sizes/results/receipt.json b/svm-notes/notes/svmn-0002-pq-signature-sizes/results/receipt.json
@@ -379,9 +379,9 @@
   },
   "toolchain": {
     "lean": "4.36.0",
-    "mldsa_provider": true,
-    "python": "3.13.18",
-    "z3": true
+    "mldsa_provider": false,
+    "python": "3.12.3",
+    "z3": false
   },
```

```diff
diff --git a/svm-notes/notes/svmn-0002-pq-signature-sizes/SOUNDNESS.md b/svm-notes/notes/svmn-0002-pq-signature-sizes/SOUNDNESS.md
@@ -103,4 +103,4 @@
-Toolchain of this receipt: Python 3.13.18, Lean 4.36.0, ML-DSA provider present, z3 present.
+Toolchain of this receipt: Python 3.12.3, Lean 4.36.0, ML-DSA provider absent, z3 absent.
```

#### Deliberate Local Break (Not Committed)
- **Local change:** Weakened the policy rule in `svm-notes/notes/svmn-0002-pq-signature-sizes/spec.crust` from conjunction (`&&`) to disjunction (`||`):
```diff
diff --git a/svm-notes/notes/svmn-0002-pq-signature-sizes/spec.crust b/svm-notes/notes/svmn-0002-pq-signature-sizes/spec.crust
@@ -6,7 +6,7 @@ spec pq_signature_sizes {
   fn single_transaction(sigFits: bool, restFits: bool) -> bool {
-    sigFits && restFits
+    sigFits || restFits
   }
```
- **Command:** `svm-notes/notes/svmn-0002-pq-signature-sizes/check.sh full`
- **Exit code:** `2`
- **Observed failure output:**
```text
[model_proofs]
  spec (crust-spec): failed - an obligation failed
  lean (lean-file): proved
[signature_conformance]
[executable]
  fn-dsa-packet (size-budget): computed
  fn-dsa-key-packet (size-budget): computed
  fn-dsa-key-v1 (size-budget): computed
  ml-dsa-packet (size-budget): computed
  ml-dsa-key-v1 (size-budget): computed
  ml-dsa-two-v1 (size-budget): computed
  slh-dsa-v1 (size-budget): computed
C1 [model_proofs]: failed
C2 [model_proofs]: supported
C3 [executable]: supported
C4 [executable]: supported
C5 [executable]: supported
receipt -> results/receipt.json
verdict: fail (full)
```
- Reverted immediately via `git checkout -- . && git clean -fd`.

---

### 3.2 `EV-0034` — Solana and Zcash bridge model

#### Pinned Checkout & Command
```sh
git checkout 81843905c8e375709a5eb621da1b59fd3a9b5450
export CRUST_LEAN="$(which lean)"
python3 -m crustcli verify chains/bridge/receipts/solana_zcash_bridge.receipt.json
```

- **Exit code:** `0` (elapsed `53s`)
- **Final output:**
```text
obligation each_lock_mints_at_most_once: kernel re-check accepted, axioms match
obligation minted_lock_cannot_mint_again: kernel re-check accepted, axioms match
obligation each_nullifier_releases_at_most_once: kernel re-check accepted, axioms match
obligation released_nullifier_cannot_release_again: kernel re-check accepted, axioms match
obligation invariant_holds_initially: kernel re-check accepted, axioms match
obligation invariant_preserved_by_every_trusted_step: kernel re-check accepted, axioms match
obligation value_conserved_on_every_trusted_trace: kernel re-check accepted, axioms match
obligation locked_equals_shielded_plus_released_when_settled: kernel re-check accepted, axioms match
obligation release_requires_attested_unreleased_burn: kernel re-check accepted, axioms match
obligation release_backed_by_prior_valid_burn: kernel re-check accepted, axioms match
obligation burn_requires_proof_and_fresh_nullifier: kernel re-check accepted, axioms match
obligation mint_requires_attestation: kernel re-check accepted, axioms match
obligation attestation_requires_quorum_and_finality: kernel re-check accepted, axioms match
obligation mint_backed_by_solana_lock: kernel re-check accepted, axioms match
obligation sapling_hypothesis_is_load_bearing: kernel re-check accepted, axioms match
obligation quorum_hypothesis_is_load_bearing: kernel re-check accepted, axioms match
receipt verified: every obligation proved (model-level; local kernel evidence re-checked, non-local evidence labeled)
```

#### Comparison Against Saved Receipt & Evidence Record
- Verified on-disk file hashes at `81843905c8e375709a5eb621da1b59fd3a9b5450`:
  - `evidence/records/solana-zcash-bridge-model.json`: `bcff819c54bc57d6a2a7246254a660f3928885dfbc3508787df4052d627cd52a` (matches `evidence/catalog/records.json`)
  - `chains/bridge/receipts/solana_zcash_bridge.receipt.json`: `d8cd1ed473bff6e2bdce75e3ff8a66ec20e76de338fc39964626455b29961df4` (matches `evidence/records/solana-zcash-bridge-model.json`)
- Checker version in receipt (`lean 4.36.0`) matches local `Lean 4.36.0`; all 16 obligations passed local kernel re-check and matched recorded axiom lists (`["propext", "Classical.choice", "Quot.sound"]`) with zero modifications to tracked files.

#### Deliberate Local Break (Not Committed)
- **Local change (tested in two stages on `chains/bridge/receipts/solana_zcash_bridge.receipt.json`):**
  1. Negated the rule in obligation `each_lock_mints_at_most_once` (`obligations[0].statement`):
     - Original: `∀ (p : Params) (s : State), Reachable p s → s.minted.Nodup`
     - Broken: `∀ (p : Params) (s : State), Reachable p s → ¬ s.minted.Nodup`
  2. Also updated `obligations[0].statement_sha256`, embedded `source`, and `source_sha256` consistently to test downstream drift detection.
- **Command:** `python3 -m crustcli verify chains/bridge/receipts/solana_zcash_bridge.receipt.json`
- **Stage 1 exit code:** `2`
  ```text
  obligation 'each_lock_mints_at_most_once': statement does not match the spec (statement substitution refused)
  ```
- **Stage 2 exit code:** `2`
  ```text
  receipt.model_module does not match a fresh compile of the embedded source (model drift)
  ```
- Reverted immediately via `git checkout -- .`.

---

### 3.3 `EV-0035` — Bridge model with reorgs and refunds (`v2`)

#### Pinned Checkout & Command
```sh
git checkout 81843905c8e375709a5eb621da1b59fd3a9b5450
export CRUST_LEAN="$(which lean)"
python3 -m crustcli verify chains/bridge/receipts/solana_zcash_bridge_v2.receipt.json
```

- **Exit code:** `0` (elapsed `64s`)
- **Final output:**
```text
obligation accounting_holds_through_failure: kernel re-check accepted, axioms match
obligation escrow_covers_every_claim_exactly: kernel re-check accepted, axioms match
obligation a_lock_is_never_both_minted_and_refunded: kernel re-check accepted, axioms match
obligation a_final_lock_survives_any_allowed_reorg: kernel re-check accepted, axioms match
obligation a_stalled_lock_is_stuck_and_not_lost: kernel re-check accepted, axioms match
obligation an_unminted_lock_can_be_refunded_once_a_quorum_answers: kernel re-check accepted, axioms match
obligation a_burn_can_be_released_once_a_quorum_answers: kernel re-check accepted, axioms match
obligation each_id_is_used_once_on_each_log: kernel re-check accepted, axioms match
obligation nothing_is_both_minted_and_cancelled: kernel re-check accepted, axioms match
obligation a_round_trip_exists: kernel re-check accepted, axioms match
obligation a_refund_after_reorgs_on_both_chains_exists: kernel re-check accepted, axioms match
obligation without_finality_backing_breaks: kernel re-check accepted, axioms match
obligation with_as_many_faulty_attesters_as_the_quorum_backing_breaks: kernel re-check accepted, axioms match
obligation without_sapling_soundness_backing_breaks: kernel re-check accepted, axioms match
obligation with_a_timeout_refund_backing_breaks_though_nobody_lies: kernel re-check accepted, axioms match
receipt verified: every obligation proved (model-level; local kernel evidence re-checked, non-local evidence labeled)
```

#### Comparison Against Saved Receipt & Evidence Record
- Verified on-disk file hashes at `81843905c8e375709a5eb621da1b59fd3a9b5450`:
  - `evidence/records/solana-zcash-bridge-model-v2.json`: `62f10b4c860a6ef62c540131e87aa694f4570182ad9b90c95f8d8fddae9cd493` (matches `evidence/catalog/records.json`)
  - `chains/bridge/receipts/solana_zcash_bridge_v2.receipt.json`: `49ddb3ab08d93c110697fa6effb06f67ee0d10e95a38199191f7b3f32c1c2d8c` (matches `evidence/records/solana-zcash-bridge-model-v2.json`)
  - Embedded `source_sha256` (`f4bf70de080b3635ad7d490509dd0fea4171eca300bb3940ba555890f11823a8`) matches `chains/bridge/solana_zcash_bridge_v2.crust` recorded in `solana-zcash-bridge-model-v2.json`.
- Checker version (`lean 4.36.0`) matches local `Lean 4.36.0`; all 15/15 obligations passed local kernel re-check and axiom matching with zero file modifications.

#### Deliberate Local Break (Not Committed)
- **Local change (tested in two stages on `chains/bridge/receipts/solana_zcash_bridge_v2.receipt.json`):**
  1. Perturbed the value-conservation equation in `accounting_holds_through_failure` (`obligations[0].statement`) by adding `+ 1` to the RHS:
     - Original: `∀ (p : Params), Sound p → ∀ (s : State), Trusted p s → total s.locks = awaitingMint s + supply s + awaitingRelease s + total s.releases + total s.refunds`
     - Broken: `∀ (p : Params), Sound p → ∀ (s : State), Trusted p s → total s.locks = awaitingMint s + supply s + awaitingRelease s + total s.releases + total s.refunds + 1`
  2. Also updated `obligations[0].statement_sha256`, embedded `source`, and `source_sha256` consistently to test downstream drift detection.
- **Command:** `python3 -m crustcli verify chains/bridge/receipts/solana_zcash_bridge_v2.receipt.json`
- **Stage 1 exit code:** `2`
  ```text
  obligation 'accounting_holds_through_failure': statement does not match the spec (statement substitution refused)
  ```
- **Stage 2 exit code:** `2`
  ```text
  receipt.model_module does not match a fresh compile of the embedded source (model drift)
  ```
- Reverted immediately via `git checkout -- .`.

---

## 4. Notes, Limitations, and Unclear / Skipped Items

- **Skipped:** None. All 3 pinned commands and all 3 deliberate breaks were executed locally from a fresh clone.
- **Fixes required:** None to the repository code. On a fresh WSL2 Ubuntu 24.04 environment, Lean `4.36.0` was installed via `elan` and exposed via `PATH` and `CRUST_LEAN`.
- **Minor observations / clarifications:**
  1. **`EV-0006` `check.sh` header comment vs actual dependencies:** `svm-notes/notes/svmn-0002-pq-signature-sizes/check.sh` has a comment saying `./check.sh full ... exit 3 unless every check ran (Lean, ML-DSA provider, z3)`. Because `SVMN-0002` has no `signature_conformance` or Z3 checks, `check.sh full` rightly exits `0` with only Python + Lean `4.36.0`, while updating `toolchain.mldsa_provider` and `toolchain.z3` to `false` in the regenerated `results/receipt.json` and `SOUNDNESS.md`.
  2. **`EV-0006` dirty working tree after rerun:** Running `check.sh full` rewrites `results/receipt.json` and `SOUNDNESS.md` in place; contributors switching to the `81843905` checkout afterward need to restore the working tree (`git checkout -- .`) first.
  3. **Catalog vs receipt path indirection on `EV-0034`/`EV-0035`:** `evidence/catalog/records.json` lists `evidence/records/solana-zcash-bridge-model*.json` as the top-level receipt paths, which in turn record the SHA-256 hashes of `chains/bridge/receipts/solana_zcash_bridge*.receipt.json` verified by `crustcli verify`. Both layers matched cleanly.
  4. **Scope limitation (as stated by the repo):** These checks validate model-level Lean proofs and byte-size arithmetic only; they are not a security audit and do not verify deployed on-chain bytecode or cryptography.

---

## 5. AI Assistance Disclosure

AI assistance (Google Antigravity / Gemini) was used to configure the local WSL2 Lean `4.36.0` toolchain, execute the pinned verification commands and deliberate local break checks, inspect diffs and SHA-256 hashes, and draft this report. Every command, exit code, output block, diff, and Lean kernel re-check reported above was genuinely executed on the local machine described in Section 1; no outputs were simulated or edited.
