# DEFAI-04: fictional LP accounting and reward distribution

Refs #814. Owner-approved activation 2026-12-28, sole assignment under the
one-active-slot rule. Offline fictional fixtures only. No real assets,
custody, signing, network, or deployment. Integer units throughout, so
every receipt can be checked by hand.

## Pins

- Base revision: `82af2c067b6f4b92229bdecbdeaae9e009a6e8c6` (upstream main
  at branch time).
- Toolchain: Python 3.12.3, standard library only, no dependencies.
- Fixtures: `fixtures.json` in this directory, hash in `SHA256SUMS`.
- Results receipt: `results.json`, SHA-256
  `7a868aa9e4be68c993fec22e33e29a36f4e44a5667712251f6ce2e39cb2dcc1d`.

## Reconciling the #777 position accounting limit

PR #777 merged the compiled LP program with one recorded known difference:
a single call sees one position, so the program checks
`position.shares <= pool.lp_supply` on deposit but cannot check that all
positions together equal `lp_supply`. On the
`deposit-position-sum-mismatch` case the reference rejects and the program
accepts. The DeFAI README says the same thing in shorter form: one known
global-position accounting difference remains, and the model should not be
called protocol-equivalent until it is resolved and independently tested.

What a single-position view can prove:

- This position's shares do not exceed the pool's recorded supply.
- This position's payout arithmetic, given the pool totals it is shown.
- Conservation inside one call: paid plus dust plus undistributed equals
  the pool handed to that call. That is the property this submission
  checks, epoch by epoch.

What it cannot prove:

- That the sum of all positions equals `lp_supply`. Two positions can each
  pass `shares <= lp_supply` while together exceeding it.
- That the fee and reward pools shown to a call are the real accumulated
  pools, or that no other call already paid from them.
- Anything about provider behavior: Raydium and Orca fee accrual,
  concentrated-liquidity tick ranges, and emission schedules are outside
  this model and are not claimed here.

So the accounting below is scoped on purpose. It demonstrates pro-rata
distribution arithmetic and its edge cases against an independent
reference. It does not close the #777 global-sum gap, and a reader should
not treat it as evidence about a live pool.

## Model rules

- Fixed epochs. Each epoch carries a fee pool and a reward pool, both
  nonnegative integers.
- A position's weight is `shares * active_permille`. Full epoch is 1000,
  withdrawing at the epoch midpoint is 500, absent is 0.
- Payout per pool is `floor(pool * weight / total_weight)`.
- Rounding dust, the pool minus the sum of floors, stays in the pool
  reserve. It is never paid out, created, or destroyed. Dust per epoch is
  always smaller than the number of positions.
- A zero-liquidity epoch pays nobody. The whole pool moves to the reserve
  labelled undistributed. There is no division by zero.
- Conservation is checked on every receipt: paid plus dust plus
  undistributed equals the pool, for both pools, every epoch.

## Fixtures and results

Four fixtures, 12 epochs, two fictional positions (alice 300 shares, bob
100 shares, except the dust fixture at 1 and 2 shares):

| Fixture | What it covers | Headline numbers |
|---|---|---|
| two-positions-staggered-entry | bob enters one epoch late | alice fees 1755, bob 251, fee dust 2 |
| mid-epoch-withdrawal | alice exits at an epoch midpoint | that epoch splits fees 600/400, reward dust 1 |
| zero-liquidity-epoch | nobody present for one epoch | 777 fees and 111 rewards undistributed to reserve |
| dust-heavy-small-pools | pools of 1, 2, 5 units, then about a million | dust 3 and 3 across three epochs |

`reference.py` is a separate implementation using exact rational
arithmetic. It shares no code with `model.py`. All 12 epoch receipts and
all totals match between the two, case by case.

Negative controls are in the test suite: tampering with a payout, the
dust, or the pool size each make the conservation check raise, and
negative pools and out-of-range activity are rejected at the door.

## Reproduce

    python3 research/defai/lp-accounting/run.py --check
    python3 research/defai/lp-accounting/test_lp_accounting.py

Observed locally 2026-12-28: `--check` prints OK for 4 fixtures and 12
epochs with the results hash above, and the test suite passes 13/13.

## Limitations

- Host-side Python model only. No Crust program, compiled-byte proof, or
  LiteSVM replay is claimed in this submission.
- Epochs are fixed and activity is quantized to permille. Real providers
  accrue continuously and per tick range; that behavior is unsupported
  here, not approximated.
- The #777 global position-sum gap stays open, as described above.
- Fictional numbers throughout. Nothing here is a yield estimate or a
  statement about any live pool.

## Disclosure

Prepared with AI assistance (Muse) for research and drafting, reviewed by
the author before submission. DCO sign-off is on the commit.
