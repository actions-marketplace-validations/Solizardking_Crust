# PL-02: Cumulative Funding Accounting Bounds (Abstract Mathematical Treatment)

**Track:** Percolator-Lean × Crust Independent Research Fellowship (`Solizardking/Crust#471`, slot `PL-02`)  
**Context:** [`aeyakovenko/percolator-lean#474`](https://github.com/aeyakovenko/percolator-lean/issues/474)  
**Pinned Upstream Revision:** `aeyakovenko/percolator-lean@31340bcae425e1399eb7a8a4e8b637e2cb4a1929`  
**Scope:** Offline, purely synthetic integer arithmetic and abstract mathematical proofs. No live markets, no deployed program testing, no vulnerability reproduction, no keys, no transactions, no deployment.

---

## 1. Exact Constants & Model Definitions (from `31340bc`)

From `Percolator/Layout.lean`, `Percolator/Core/Audit/Funding.lean`, `Percolator/Core/Audit/Trade.lean`, `Percolator/Core/Audit/Cranks.lean`, and `Percolator/Core/Audit/Positions.lean`:

| Symbol | Value | Meaning |
|---|---|---|
| `POS_SCALE` | `1_000_000` (`10^6`) | Fixed-point size & price scale |
| `K_SCALE` | `10_000` (`10^4`) | Extra precision digits in `kLong`/`kShort` |
| `BPS_DEN` | `10_000` | Basis-points denominator |
| `SLOTS_PER_8H` | `72_000` | 8 hours at 400 ms/slot |
| `OUTAGE_CAP_SLOTS` | `720_000` | `10 * SLOTS_PER_8H` (80 hours) |
| `PREM_ZERO` | `2^62` | Unbiased zero offset for stored `premiumEwma` and `fundingOwed` |
| `PREM_FULL` | `1_000_000_000_000` (`10^12`) | 100% premium (`10^8` = 1 bps) |
| `MAX_PRICE` | `1_000_000_000_000` (`10^12`) | `$1,000,000` at E6 |
| `MAX_MOVE_BPS_LIMIT` | `1_500` | `m.maxMoveBps ≤ 1500` in `Positions.Limits` |
| `Price.perUnit` | `7_200_000_000_000` | `PREM_FULL * SLOTS_PER_8H / K_SCALE` |

Key pure integer definitions:

- `capBps(m) = (m.fundingCfg >> 32) & 0xFFFF`
- `fadeSlots(m) = (m.fundingCfg >> 48) & 0xFFFF`
- `top(m) = min(m.maxMoveBps, capBps(m)) * (PREM_FULL // 10_000)`
- `speed(m) = 0` if `fadeSlots(m) == 0` else `top(m) // fadeSlots(m)`
- `size(m, i) = max(0, |premium(m)| - speed(m) * i)` (Nat truncating subtraction)
- `counted(m, slot) = m.lastOracleSlot + min(slot - m.lastOracleSlot, 720_000)`
- `owedAt(m, slot) = owed(m) + sign(premium(m)) * sum_{i=from'}^{to-1} size(m, i)`  
  where `from' = max(m.lastOracleSlot, m.premiumSlot) - m.premiumSlot` and `to = counted(m, slot) - m.premiumSlot`
- **Trade rule (`Trade.lean`, `PremiumMoves`):** whenever a trade at `slot` with `tradeFeeBps ≠ 0` and `moved ≠ 0` updates the premium, it **first** writes `fundingOwed' = 0` if `rawBasisLong = 0 ∧ rawBasisShort = 0`, else `owedAt(m, slot)`, and then sets `premiumSlot' = slot` and updates `premiumEwma`. Thus funding accrued before any mid-silence trade is preserved rather than discarded.
- `step(m, dt) = m.maxMoveBps // 2` if `dt == 1 and m.maxMoveBps > 1` else `m.maxMoveBps`
- `budget(m, dt) = m.markPrice * step(m, dt) // 10_000`
- `diff = |newMark - oldMark|`
- `funding = 0` if `empty(m)` else `min(|owed| * oldMark // perUnit, (budget - diff) * K_SCALE)`
- `charged = 0` if `empty(m)` else `(funding * perUnit + oldMark - 1) // oldMark` (when `oldMark > 0`; `0` when `funding == 0`)
- `left = 0` if `empty(m)` else `sign(owed) * min(|owed| - charged, top(m) * 720_000)`

Note: `Funding.lean` and `Cranks.lean` use Lean's saturating `Nat` subtraction for `size` and `diff` (implemented via `(a - b) + (b - a)`). `verify_pl02.py` mirrors these exact semantics with arbitrary-precision Python integers.

---

## 2. Main Bounds (Proof Sketches)

Assume `Positions.Limits(m)` holds at every reachable state (in particular `|premium(m)| ≤ top(m)` and `m.premiumSlot ≤ c.slot`), and every `Op 4 UpdateOracle` satisfies `Price.Allowed` (in particular `diff ≤ budget` when `¬empty(m)` and `c.slot > m.lastOracleSlot`).

### Theorem 1 — Per-Update Combined Step Bound

For every valid `Op 4 UpdateOracle` on a non-empty market:

$$
|\text{newMark} - \text{oldMark}| \cdot K_{\text{SCALE}} + \text{funding} \le \text{budget} \cdot K_{\text{SCALE}}
$$

**Proof.**
By `Price.Allowed`, `diff ≤ budget`, so `budget - diff ≥ 0` in $\mathbb{N}$. By definition:
`funding = min(⌊|owed| * oldMark / perUnit⌋, (budget - diff) * K_SCALE) ≤ (budget - diff) * K_SCALE`.
Adding `diff * K_SCALE` to both sides gives:
`diff * K_SCALE + funding ≤ diff * K_SCALE + (budget - diff) * K_SCALE = budget * K_SCALE`.
Consequently `|Price.gain| = |(newMark - oldMark) * K_SCALE - sign(owed) * funding| ≤ budget * K_SCALE`.
On an empty market (`empty(m)`), `funding = 0`. $\square$

### Theorem 2 — Single-Outage Ceiling (`OutageFundingCappedAt80h`)

Across any oracle silence of arbitrary length `S - L ≥ 0` (where $L = \text{lastOracleSlot}$ and $S = \text{slot}$), with any sequence of $k \ge 0$ trades at slots $L \le s_1 \le s_2 \le \dots \le s_k \le S$ that flush `owedAt` into `fundingOwed` via `Trade.lean` (`PremiumMoves`):

1. The total gross (and hence net) premium-slots **added across all segments** in the silence satisfies:
   $$
   \left|\sum_{j=1}^{k+1} \Delta_j\right| \le \sum_{j=1}^{k+1} |\Delta_j| \le \text{top}(m) \cdot \min(S - L, 720{,}000) \le \text{top}(m) \cdot 720{,}000,
   $$
   where $\Delta_j$ ($j \le k$) is the accrual flushed at trade $s_j$ and $\Delta_{k+1}$ is the accrual flushed by the oracle update at $S$.
2. After the update completes, the residual `Price.left` satisfies:
   $$
   |\text{Price.left}| \le \text{top}(m) \cdot 720{,}000.
   $$

**Proof.**
Let $C = L + \min(S - L, 720{,}000)$ be the 80-hour cap boundary for this silence, and set $s_0 = P_0$ (the `premiumSlot` active at $L$) and $s_{k+1} = S$. Note that because `counted(m, s_j) = L + min(s_j - L, 720_000) = min(s_j, C)`:
- At trade $j \in \{1, \dots, k\}$, `owedAt` flushes the slot interval $[\max(L, s_{j-1}), \min(s_j, C))$ (empty if $\min(s_j, C) \le \max(L, s_{j-1})$).
- At the oracle update $S$, `owedAt` flushes $[\max(L, s_k), C)$ (empty if $C \le \max(L, s_k)$).
Because $s_0 \le s_1 \le \dots \le s_k \le s_{k+1} = S$, these $k + 1$ half-open intervals are **pairwise disjoint** and every one is contained in $[\max(L, P_0), C) \subseteq [L, C)$. Therefore, the sum of their lengths satisfies:
$$
\sum_{j=1}^{k+1} \ell_j \le C - \max(L, P_0) \le C - L = \min(S - L, 720{,}000) \le 720{,}000.
$$
By `Positions.Limits`, at every segment $j$ we have $|p_j| \le \text{top}(m)$, and `size(m_j, i) = max(0, |p_j| - speed(m) * i) ≤ |p_j| ≤ top(m)`. Thus $|\Delta_j| \le \text{top}(m) \cdot \ell_j$. Summing over all segments $j = 1, \dots, k+1$ yields:
$$
\sum_{j=1}^{k+1} |\Delta_j| \le \text{top}(m) \sum_{j=1}^{k+1} \ell_j \le \text{top}(m) \cdot \min(S - L, 720{,}000) \le \text{top}(m) \cdot 720{,}000.
$$
If a trade occurs on an empty market, `PremiumMoves` resets `fundingOwed` to `0`, which only reduces the carried balance and never exceeds the bound. By the triangle inequality the net addition $|\sum_j \Delta_j|$ is bounded by the same quantity. Part (2) follows directly from `min(|owed| - charged, top(m) * 720_000) ≤ top(m) * 720_000`. $\square$

### Theorem 3 — Cumulative Interval Ceiling (`CumulativeFundingWithinCap`)

Over any sequence of $N$ valid `Op 4 UpdateOracle` calls spanning slots $t_0 \le t_1 \le \dots \le t_N$ with $\Delta t = t_N - t_0$, starting from `owed_0 = 0`, with any finite number of trades $t_{i-1} \le s_{i,1} \le \dots \le s_{i,k_i} \le t_i$ inside each silence $i$ (each flushing `owedAt` per `Trade.lean` `PremiumMoves`) and `mark_i ≤ maxMark` at every update:

1. **Gross premium-slots accrued:** By Theorem 2 applied to each silence $i \in \{1, \dots, N\}$, the segments $[\max(t_{i-1}, s_{i,j-1}), \min(s_{i,j}, C_i))$ are pairwise disjoint and contained in $[t_{i-1}, C_i) \subseteq [t_{i-1}, t_i)$, so:
   $$
   \sum_{j=1}^{k_i+1} |\Delta_{i,j}| \le \text{top}(m) \cdot \min(t_i - t_{i-1}, 720{,}000) \le \text{top}(m) \cdot (t_i - t_{i-1}).
   $$
   Summing over $i = 1, \dots, N$ yields:
   $$
   \sum_{i=1}^{N} \sum_{j=1}^{k_i+1} |\Delta_{i,j}| \le \text{top}(m) \cdot \sum_{i=1}^{N} (t_i - t_{i-1}) = \text{top}(m) \cdot \Delta t.
   $$
2. **Gross premium-slots charged:** On step $i$, `owed_i = left_{i-1} + \sum_{j=1}^{k_i+1} \Delta_{i,j}` (or `0` after an empty-market trade, which only decreases magnitude), so by the triangle inequality `|owed_i| ≤ |left_{i-1}| + \sum_{j=1}^{k_i+1} |\Delta_{i,j}|`. Since `|left_i| ≤ |owed_i| - charged_i`, telescoping from `left_0 = owed_0 = 0` yields:
   $$
   \sum_{i=1}^{N} \text{charged}_i + |\text{left}_N| \le \sum_{i=1}^{N} \sum_{j=1}^{k_i+1} |\Delta_{i,j}| \le \text{top}(m) \cdot \Delta t.
   $$
   Note: this holds **even when `owed` flips sign** multiple times within a single silence or across updates, because $|a + b| \le |a| + |b|$ and cancelling segments only reduce `|owed|` (never increase it).
3. **Cumulative funding index units:** For each update $i$ with `funding_i > 0` (which implies `oldMark_i > 0`), ceiling division in `Price.charged` guarantees:
   $$
   \text{funding}_i \cdot \text{perUnit} \le \text{charged}_i \cdot \text{oldMark}_i \le \text{charged}_i \cdot \text{maxMark}.
   $$
   Summing over $i = 1, \dots, N$ and dividing by `perUnit`:
   $$
   \sum_{i=1}^{N} \text{funding}_i \le \left\lfloor \frac{\text{top}(m) \cdot \Delta t \cdot \text{maxMark}}{\text{perUnit}} \right\rfloor = \left\lfloor \frac{\min(\text{capBps}, \text{maxMoveBps}) \cdot \text{maxMark} \cdot K_{\text{SCALE}} \cdot \Delta t}{10{,}000 \cdot 72{,}000} \right\rfloor.
   $$
   Because `PREM_FULL` cancels between `top(m)` and `perUnit` (note `PREM_FULL = 10^12` is exactly divisible by both `10_000` and `K_SCALE = 10_000`), the bound in issue `#474` holds cleanly **and** is even slightly tighter than the issue's `+ (#updates)` cushion (which conservatively absorbs per-update integer rounding if one bounds from `charged` in the opposite direction).

**Observation on `charged ≤ |owed|`:** When `funding_i = ⌊|owed_i| * oldMark_i / perUnit⌋`, we have `funding_i * perUnit ≤ |owed_i| * oldMark_i`, so `⌈funding_i * perUnit / oldMark_i⌉ ≤ |owed_i|` always holds in exact integers — no underflow occurs in `|owed| - charged`.

---

## 3. Reproducible Verification

Verified on **Python `3.14.4`** (standard library only):

```sh
python3 evidence/percolator-pl02/verify_pl02.py --write-results
python3 scripts/check_evidence.py evidence/percolator-pl02/evidence.json
```

`verify_pl02.py` checks:
- Exact integer identity checks for constants (`Price.perUnit == 7_200_000_000_000`, `PREM_FULL` divisibility).
- 13 synthetic scenarios in `fixtures.json` spanning Theorems 1, 2, and 3 (including `dt = 1` half-budget, price-move consuming full budget, 100h/1000h outages, fade decay, empty market, `capBps = 0`, `S12_mid_silence_trade_preserves_owed` where a trade resets premium to `0 bps` mid-silence, and `S13_multi_trade_within_single_silence` with 4 alternating trades inside one 100h silence).
- Deterministic stress sweep (fixed seed `20261225`, 200 multi-step histories, 1,291 oracle updates, 2,063 trades — 0 to 4 sorted trades per silence) checking all three bounds plus `charged ≤ |owed|`.
- Negative/regression checks:
  1. Disabling the 80h cap on `S04_outage_100h_single_step` confirms the verifier rejects uncapped accrual.
  2. Running `S12_mid_silence_trade_preserves_owed` under the old rule (replacing `premium` without calling `owedAt`) drops pre-trade funding from `25_000_000_000` (`1_800_000_000_000_000` premium-slots) to `0`, confirming the verifier catches the regression.

---

## 4. Explicit Limitations

1. **No Lean 4 proof checked locally:** This environment does not have `lean` or `elan` installed. The proofs above are paper-level mathematical arguments paired with an exact Python integer model check; they are **not** machine-checked Lean 4 theorems committed to `percolator-lean`.
2. **Model level only:** All checks use the abstract definitions read from `aeyakovenko/percolator-lean@31340bcae425e1399eb7a8a4e8b637e2cb4a1929` (`Layout.lean`, `Funding.lean`, `Trade.lean`, `Cranks.lean`, `Positions.lean`). This does not verify compiled sBPF bytecode, runtime CU usage, or any deployed program.
3. **Precondition assumption:** Theorem 3 assumes `owed_0 = 0` at the start of the interval and `mark_i ≤ maxMark` at every update; if `owed_0 ≠ 0`, an additive term `|owed_0| * maxMark / perUnit` is required.
4. **Side-level vs. trader-level funding:** As warned in `Funding.lean`, funding is charged to whoever holds the position when the oracle update lands, not prorated to who held it while the premium accrued.
5. **No live or production claims:** No live markets, keys, RPC endpoints, or real prices were used. `authorization` in `evidence.json` is strictly `false`.

---

## 5. AI Assistance Disclosure

This deliverable (`README.md`, `fixtures.json`, `verify_pl02.py`, `results.json`, `evidence.json`) was researched, drafted, and verified with AI coding assistance (Google Antigravity CLI agent) operating autonomously under contributor `@cjc-0`. All outputs were checked deterministically via `verify_pl02.py` and `scripts/check_evidence.py`, and commits are signed off (`git commit -s`).
