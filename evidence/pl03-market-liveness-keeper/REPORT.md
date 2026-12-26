# PL-03 — Market liveness and keeper assumptions: abstract model

**Slot:** PL-03 (Crust issue #471, Percolator-Lean × Crust research wave)
**Contributor:** @Yulius03 (Ben) — AI assistance disclosed: this report and
model were prepared with AI assistance and reviewed before submission.
**Evidence class:** model proof / exhaustive finite check only. Not a
security audit, not production economics advice, no live market, no
production parameters, no wallet/keys/transactions.

## Question

percolator-lean#476 notes that permissionless market creation admits
degenerate parameters (tiny `maxStaleness`, cheap mark, tiny `minMm`)
that break liveness and keeper incentives, and proposes an explicit
`PracticalMarket` predicate so promises can be stated for parameter
sets that satisfy it, without restricting creation. This report
transcribes that predicate into a small abstract model, proves the
three promised properties at model level, and records one precision
caveat about the half-step budget bound.

## Model (synthetic, fictitious units)

All quantities are natural numbers. Slots measure oracle age; bps use
denominator 10_000; price/piece/fee are fictitious integer units.

- `budget(mark, stepBps) = mark * stepBps / 10000` (floor)
- `keeperFee(piece, liqFeeBps, mmBps) = piece * liqFeeBps / mmBps` (floor)
- `windDownEnabled(age, maxStaleness) := maxStaleness < age`
- `PracticalMarket p := 32 ≤ maxStaleness ∧ 2 ≤ maxMoveBps ∧
  20000 ≤ markPrice * maxMoveBps ∧ 0 < minKeeperFee ∧
  minKeeperFee ≤ keeperFee(minMm, liqFeeBps, mmBps) ∧ 0 < mmBps`

Source: `PracticalMarket.lean` (Lean 4 core only, no Mathlib) and the
mirroring exhaustive checker `check_pl03.py`.

## Machine-checked statements

Lean theorems (general, ∀-quantified over naturals):

1. `no_winddown_of_fresh` — age ≤ maxStaleness ⇒ wind-down not enabled.
2. `no_winddown_after_censorship` / `practical_absorbs_K4` — a K = 4
   censored-slot window from a fresh crank cannot enable wind-down
   when 32 ≤ maxStaleness.
3. `budget_pos` — 10000 ≤ mark * stepBps ⇒ budget ≥ 1 (no stall).
4. `budget_full_step_ge_two` — under PracticalMarket, full-step
   budget ≥ 2.
5. `budget_half_step_pos_of_even` — if maxMoveBps = 2 * stepBps, the
   20000 bound implies positive half-step budget.
6. `keeperFee_mono`, `keeper_fee_floor`, `keeper_fee_positive` —
   under PracticalMarket every piece ≥ minMm pays ≥ minKeeperFee > 0.
7. Degenerate witnesses (`decide`): wind-down at maxStaleness = 1,
   age = 2; budget(100, 1) = 0; keeperFee(1, 1, 10000) = 0.
8. `PracticalMarket` is inhabited (concrete synthetic exampleParams).

### Caveat found: odd half-step

`20000 ≤ mark * maxMoveBps` alone does **not** guarantee a positive
budget for a floored half-step `maxMoveBps / 2` when `maxMoveBps` is
odd. Witness: mark = 6667, maxMoveBps = 3 satisfies 20000 ≤ 20001, yet
budget(6667, 3/2) = budget(6667, 1) = 0. The exhaustive checker found
5,977 such witnesses in its grid (mark ≤ 30000, odd maxMoveBps ≤ 63).
The floored half-step is not hypothetical: the accepted PL-02 report
(`evidence/percolator-pl02/`) records the upstream definition
`step = maxMoveBps // 2` for consecutive-slot updates (dt = 1), with
`budget = markPrice * step // 10000`. So the bound as stated in #476
should be strengthened for odd maxMoveBps — e.g. require
`10000 ≤ markPrice * (maxMoveBps / 2)`, or even maxMoveBps — if the
non-stalling promise is meant to cover consecutive-slot updates.
This remains a model-level precision note, not a claim about
production code or live markets.

## Commands, versions, results

Environment: Linux x86_64, Python 3.12.3, Lean 4.36.0
(commit 611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9, the repo-pinned
toolchain in `lean-toolchain`). The Lean file uses only core Lean 4.

```
$ lean PracticalMarket.lean   # exit 0, no output (kernel-checked)
$ python3 check_pl03.py       # exit 0, all_pass: true (12/12 checks)
```

Hashes (sha256, at drafting time 2026-12-25T19:56Z):

- PracticalMarket.lean `e0b14fac9ab2be904e25dcf331424e5748803977b235b4ede9ed002ab402f998`
- check_pl03.py `8b0f0d8e009b6579cf6a663327fd766216f64e3b2f6f349305be52c43a68c73f`
- results.json `19655674141b6e7defbae2ffeafec9bdd205246b2ddd1ca8d4984147e57c3a60`

Upstream context pinned at drafting: Solizardking/Crust main
`8a4c33706bdf7570876e55c54f2006e7ede643d1`; percolator-lean#476 as
published 2026-12-25T03:42:16Z.

## Synthetic fixtures

Three PracticalMarket parameter sets (exampleParams / roomy /
tight-but-practical) satisfy the predicate and all three promises;
three degenerate sets (maxStaleness = 1, cheap mark, tiny minMm) are
excluded by the predicate. Full values are in `check_pl03.py`.

## Limitations

- Abstract model only: no claim about percolator-lean handler code,
  compiled programs, runtime behaviour, or real market parameters.
- Keeper honesty/liveness (cranking at least once per maxStaleness
  slots) is an assumption, not proved; the model shows what follows
  if it holds, and that a K = 4 censorship window is absorbed.
- Half-step definition is assumed floored bps; see caveat.
- Fee formula is the abstract bps share from #476, not the full
  Op 15 Takeover accounting.
- Python exhaustive checks cover finite grids; the Lean theorems
  cover all naturals and were kernel-checked with Lean 4.36.0.

Signed-off-by: Ben (@Yulius03)
