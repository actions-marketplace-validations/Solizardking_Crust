# BS-02 — Independent Fictional Weight-Model Proof Evidence

Evidence package for [Crust issue #950](https://github.com/Solizardking/Crust/issues/950) (`BS-02`, activated for `@lendernode` on `2026-12-28`, `0.25 SOL` commitment, target deadline `2027-01-06`).

> **Scope notice:** Purely fictional, offline, educational research inspired by [Crust M0 PR #948](https://github.com/Solizardking/Crust/pull/948) and the public [Blueshift Epoch Stakes README](https://github.com/blueshift-gg/epoch-stakes-program/blob/a14dd59be23ca8c1610836f0a4c4910ffab7b1e6/README.md). No affiliation or upstream endorsement. **No Solana stake syscalls, no consensus implementation, no live RPC/accounts, no keys, no signing, no deployment, and no protocol-level assurance.**

---

## 1. Pins & Toolchain

| Item | Pinned Value |
|---|---|
| Crust base commit | `336dd12e7` (`Solizardking/Crust` `main`) |
| M0 reference PR | `Solizardking/Crust` PR `#948`, head `b5e8bbe0abae3a8706acc1e65eb81169ce406ffd` |
| Blueshift public README | `blueshift-gg/epoch-stakes-program` commit `a14dd59be23ca8c1610836f0a4c4910ffab7b1e6` |
| `m0_epoch_weights.crust` SHA-256 | `9c374b9674287ee0f92f68e36235e5770dc6b89b8497d4d4d09d4fc40176bde7` |
| `fictional_weight_thresholds.crust` SHA-256 | `dd4d7de01266064fb719bcd6dbbaae8f59ae10d91698b73dc324533b112b6565` |
| `FictionalWeightModel.lean` SHA-256 | `60790d39d1883ef94b15ffe81cd276ac41a5e3cb1026c25f2bbb23840a58c0ee` |
| Crust compiler SHA-256 | `b1eef74c507092b239e5efc691868be360a9d2f5381a7f3ec807530655e41583` (`crust 0.1.0`) |
| Z3 | `5.5.0` (`z3-solver 5.5.0.0`) |
| Solders (LocalVm) | `0.29.0` |
| Lean | `4.36.0` (`leanprover/lean4:v4.36.0`, commit `611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9`, `x86_64-unknown-linux-gnu`, Release) |
| Python | `3.10.12` |

---

## 2. Review of Crust M0 (`#948`) & Independent Reproduction

We pinned a verbatim copy of PR `#948`'s `research/epoch-weights/epoch_weights.crust` as `m0_epoch_weights.crust` (exact SHA-256 `9c374b9674287ee0f92f68e36235e5770dc6b89b8497d4d4d09d4fc40176bde7`) and independently reproduced its compilation, Z3 proof receipt, and `LocalVm` replay twice in fresh temporary directories:

| Check | PR #948 Claim | Independent Reproduction (Dual Run) |
|---|---|---|
| ELF size | `952` bytes | `952` bytes (byte-identical across runs) |
| ELF SHA-256 | `12f55363be4ef94f070440885e6eb4740753d38e047b62ec8b0be36520ee47ba` | `12f55363be4ef94f070440885e6eb4740753d38e047b62ec8b0be36520ee47ba` (**exact match**) |
| Z3 rules proved | `9 / 9` (`41` paths, `502` queries) | `9 / 9` (`41` paths, `502` queries) |
| `LocalVm` positive replay | 5 steps (`open(100)`, `record` 40/30/20/10) | `5 / 5` PASS (`192` CU open, `59` CU/record) |
| `LocalVm` negative refusals | *(not tested in PR #948)* | `2 / 2` PASS (`weight = 0` rejected, `weight = 1` over full limit rejected; state unchanged) |

### M0 Scope Gap Review
M0 (`WeightSummary`) cleanly establishes scalar bounds (`counted <= limit`, `entries <= counted`, `weight > 0`), but intentionally stops short of:
1. **Order enforcement:** M0 accepts weights in arbitrary order (`last_weight` is not tracked).
2. **Entry identity / uniqueness:** M0 stores scalar counters, not `(id, weight)` pairs, so duplicate entry prevention is out of M0's scope.
3. **Threshold definitions & crossing indices:** M0 does not define `ag_slow_index` (`>= 60%`), `supermajority_index` (`> 2/3`), or `ag_fast_index` (`>= 80%`), nor prove their existence, minimality, or ordering.
4. **Multi-step trace induction & quorum intersection:** Z3 proves single-instruction transitions; multi-step `foldl` trace soundness, canonical list uniqueness, and `> 2/3` quorum intersection require an external mathematical proof.

---

## 3. Deliverable A — Original Native `.crust` Program (`fictional_weight_thresholds.crust`)

`fictional_weight_thresholds.crust` extends M0's `WeightSummary` into a fictional `ThresholdSummary` account that enforces:
- Strictly positive bounded fictional total (`0 < limit <= 10^15`, preventing `u64` overflow in `5 * counted` and `5 * limit`),
- Non-increasing weight order (`entries == 0 || weight <= last_weight`),
- Exact cross-multiplied integer thresholds with zero floating-point or floor-division rounding:
  - **Slow (`>= 60%`):** `5 * counted >= 3 * limit`
  - **Supermajority (`> 2/3`):** `3 * counted > 2 * limit` (strict inequality!)
  - **Fast (`>= 80%`):** `5 * counted >= 4 * limit`
- Monotonic boolean flags (`0 <= fast_reached <= supermaj_reached <= slow_reached <= 1`) and first-crossing 0-based indices (`slow_index <= supermaj_index <= fast_index < entries`).

### Measured Results (Dual Run)
- **Z3 proof receipt:** **`37 / 37` rules PROVED** on the compiled **`1856`-byte** sBPF ELF (`113` paths, `5276` queries).
- **ELF SHA-256:** `d4faa6d5f7425546b87214538950874f406115bc7f7deec9ee8b94065a00877c` (**byte-identical** across two fresh runs).
- **`LocalVm` positive fixtures (`3 / 3` PASS):**
  1. `m0_weights_100` (`[40, 30, 20, 10]`): `slow_index = 1`, `supermaj_index = 1`, `fast_index = 2` (`open`: 218 CU; `record`: 76–135 CU).
  2. `distinct_threshold_indices_100` (`[60, 10, 10, 10, 10]`): strictly distinct crossings `slow_index = 0`, `supermaj_index = 1`, `fast_index = 2`.
  3. `exact_two_thirds_boundary_300` (`[200, 50, 50]`): after `record(200)` (`200/300 = 2/3`), `slow_reached = 1` (`index = 0`), **`supermaj_reached = 0`** (strict `> 2/3` enforced!), `fast_reached = 0`; after `record(50)` (`250/300`), `supermaj_index = 1`, `fast_index = 1`.
- **`LocalVm` negative refusal suite (`5 / 5` PASS):**
  - `open(0)` rejected, `open(10^15 + 1)` rejected, `record(0)` rejected, out-of-order ascending weight (`30` then `40`) rejected, and over-limit weight (`71` when `70` remaining) rejected — state unchanged on every refusal.

---

## 4. Deliverable B — Independent Lean 4.36.0 Mathematical Model (`FictionalWeightModel.lean`)

Standalone Lean `4.36.0` (`Init` only, zero external packages), compiling with **0 errors and 0 warnings**:

| Model Component | Key Verified Theorems |
|---|---|
| **M0 exact model** | `m0Open_inv`, `m0Record_sound`, `m0Record_refuses_zero`, `m0Record_refuses_over_limit`, `m0Run_sound` (multi-step `foldlM`), `m0Run_u64_no_overflow` |
| **Canonical ordering & uniqueness** | `entryLt_irrefl`, `entryLt_trans`, `entryLt_asymm`, `entryLt_trichotomy`, `canonical_nodup`, **`canonical_unique`**, `canonicalList_unique`, `uniqueIds_implies_nodup_entries` |
| **Totals & prefix sums** | `totalWeight_pos_of_nonempty`, `prefixWeight_le_total`, `prefixWeight_last_eq_total`, `prefixWeight_mono`, `prefixWeight_strict_mono` |
| **Exact integer threshold hierarchy** | `fast_implies_supermajority` (`>= 80% -> > 2/3` for `total > 0`), `supermajority_implies_slow` (`> 2/3 -> >= 60%`), `fast_implies_slow`, monotonicity (`meets*_mono`), `total_meets_all` |
| **First-crossing indices** | `findCrossing_exists_and_minimal`, `findCrossing_le_of_imp`, **`threshold_indices_ordered`** (`slowIndex <= supermajorityIndex <= fastIndex < length`) |
| **Quorum intersection** | `subsetWeight_inclusion_exclusion`, `exists_of_subsetWeight_pos`, **`supermajority_quorum_intersection`** (any two `> 2/3` subsets overlap by strictly `> 1/3` total weight and share at least one positive-weight entry) |
| **Native `.crust` refinement** | `thresholdOpen_inv`, `thresholdRecord_inv` (mirrors all invariants of `fictional_weight_thresholds.crust`) |
| **Kernel-checked fixtures** | `sampleM0_replay`, `sampleEntries_*`, `distinct_*`, `exactTwoThirds_*` (`rfl`) |

### Axiom Audit & Negative Controls (Dual Run, Byte-Identical Logs)
- **48 / 48 named theorems audited** via `#print axioms` (`logs/lean-axioms-run1.log` == `logs/lean-axioms-run2.log`):
  - `14` theorems: **no axioms**
  - `2` theorems: `{propext}`
  - `28` theorems: `{propext, Quot.sound}`
  - `4` theorems: `{propext, Classical.choice, Quot.sound}`
  - **`sorryAx`: 0 · custom `axiom`: 0 · `native_decide`: 0**
- **3 / 3 negative Lean controls rejected** (`logs/negative-*.log`):
  1. `negative-flipped-hierarchy` (`meetsSlow -> meetsFast`): rejected by kernel (`omega` counterexample).
  2. `negative-strict-two-thirds` (`meetsSupermajority 200 300`): rejected by kernel (exact `2/3` is NOT strictly `> 2/3`).
  3. `negative-m0-zero-weight` (`m0Record (m0Open 100) 0 = some ...`): rejected by kernel (`none ≠ some`).

---

## 5. Reproducible Verification Commands

From the Crust repository root (Python 3.10+ with `z3-solver==5.5.0.0`, `solders==0.29.0`, and Lean `4.36.0` on `PATH` or at `~/.elan/toolchains/leanprover--lean4---v4.36.0/bin/lean`):

```sh
# Passive check only (no solvers): verify every listed artifact against sha256-manifest.json
python3 research/blueshift-bs02/verify.py --verify-manifest

# Full active check: re-run M0/BS-02 Z3 proofs, LocalVm fixtures, Lean 4.36.0 + axiom audit +
# negative controls, compare selected evidence.json fields, and verify sha256-manifest.json
PYTHONPATH="$PWD:$PWD/sdk/python" python3 research/blueshift-bs02/verify.py --check

# Regenerate build/, logs/, evidence.json, and sha256-manifest.json from scratch
PYTHONPATH="$PWD:$PWD/sdk/python" python3 research/blueshift-bs02/verify.py --write-evidence --check
```

- `--verify-manifest` passively hashes all `17` listed files in `research/blueshift-bs02/` and checks exact equality against `sha256-manifest.json` (no solvers or `LocalVm` executed).
- `--check` re-runs the M0/BS-02 Z3 proofs, `LocalVm` positive/negative suites, Lean `4.36.0` compile, `#print axioms` audit, and negative Lean controls; compares the selected fields in `evidence.json` (`source_sha256`, `elf_sha256`, `rules_proved` for M0 and BS-02, plus `source_sha256`, `theorems_audited`, `theorem_axioms` for Lean); and runs the passive `sha256-manifest.json` check. Exit code is `0` iff every check passes.

---

## 6. Assumptions, Scope & Explicit Limitations

### What is assumed
1. **Crust compiler & Z3:** Native `.crust` proof receipts trust the Crust compiler's sBPF lowering, Z3 `5.5.0`'s refutations, and `LocalVm`'s local execution model (as stated in `build/*.proof.json` `limits`).
2. **Lean kernel:** `FictionalWeightModel.lean` trusts the Lean `4.36.0` kernel and standard foundations (`propext`, `Classical.choice`, `Quot.sound`).
3. **Scalar `limit` cap in native `.crust`:** `fictional_weight_thresholds.crust` enforces `limit <= 10^15` so `5 * limit` and `5 * counted` stay well below `u64::MAX` (`~1.84 * 10^19`). In `FictionalWeightModel.lean`, `Nat` arithmetic is unbounded and the exact non-overflow bound for M0 is proved separately (`m0Run_u64_no_overflow`).
4. **Canonical list vs. duplicate IDs:** `entryLt` orders by `(weight desc, id asc)`. As noted in `FictionalWeightModel.lean`, `Pairwise entryLt` rules out duplicate `(id, weight)` pairs and ties with the same ID, while distinct weights sharing an ID are ruled out only when `UniqueIds` is additionally enforced (e.g., by an external map/set check or runtime stake oracle).

### What was NOT proved and NOT run
- **No Solana runtime / stake syscalls:** `sol_get_epoch_stake`, vote-account deserialization, PDA derivation, `grow`, `quote`, and buffer/account layout decoding were **not** modeled or executed.
- **No consensus or protocol assurance:** Nothing here proves properties of Solana consensus, Alpenglow, or the deployed `blueshift-gg/epoch-stakes-program` binary.
- **No live network / funds / deployment:** No RPC calls, devnet/mainnet accounts, wallets, signing, or transaction broadcasts were performed.
- **No cross-benchmarking:** `LocalVm` CU counts in `evidence.json` measure only local fictional state transitions and are not comparable to mainnet epoch-update CU figures.
- **No `leanchecker` external replay:** `FictionalWeightModel.lean` was verified with the pinned `lean 4.36.0` kernel and `#print axioms`, not an external third-party `.olean` checker.

---

## 7. AI Assistance Disclosure & Licensing

- **AI disclosure:** Drafted and verified with assistance from Antigravity (AI coding assistant). All source files, Lean theorems, Z3 receipts, negative controls, and scope boundaries were executed and inspected locally before submission.
- **License & DCO:** Original files in `research/blueshift-bs02/` are contributed under the repository's Apache-2.0 terms with DCO `Signed-off-by` sign-off (`m0_epoch_weights.crust` is an unmodified pinned copy from `Solizardking/Crust` PR `#948` for offline verification).
