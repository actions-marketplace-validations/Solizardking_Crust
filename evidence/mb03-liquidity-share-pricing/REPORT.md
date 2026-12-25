# MB-03 — Liquidity share pricing fairness

Slot: MagicBlock MB-03 (#420), activated for Rahulboss7788.
Question: is liquidity share pricing fair to the depositors already in the pool?
Answer: **yes for every state with existing depositors** — a deposit followed
by a withdrawal cannot take value from the other depositors, and neither step
lowers the existing holders' price per share. One boundary is stated plainly
below: the first deposit into a zero-share pool is credited with any balance
already sitting in the pool account. There are no existing depositors in that
state, so it is not a transfer from depositors, but it is a real design
boundary a reader should know about.

## Pinned source

- `Solizardking/leveraged-prediction` revision
  `18d3d8dfddd5ce41c7e147033d9b953b9cdd6132`
- `programs/leveraged-prediction/src/math.rs`:
  `shares_for_deposit`, `assets_for_shares`,
  `require_valid_withdrawal_remainder`
- `programs/leveraged-prediction/src/instructions/deposit_liquidity.rs`,
  `execute_withdrawal.rs`
- `verification/crust/REPORT.md` lists liquidity share pricing as not proved
  ("Unit tests with a few values"); this report covers that gap at model level.
- `rescue_position` is still under review and not deployed; it is not used here.

Notation: `E` = pool token account balance before the step (the code reads
`equity_before` directly from the pool token account, so it includes any
amount transferred in outside the deposit instruction), `S` = `total_shares`,
`a` = deposit amount, `s` = shares minted, `w` = shares withdrawn.
Both instructions require `market.is_no_risk()` (no open risk), deposits
additionally require the market to be `Open`.

## The pricing rules, as coded

- Deposit, `S > 0`: requires `a > 0` and `E > 0`;
  `s = floor(a * S / E)`, and the deposit is rejected if `s == 0`.
  A caller-supplied `min_shares_out` is also enforced.
- Deposit, `S == 0` (first LP): `s = E + a`. The first deposit amount itself
  must lie in `[MIN_MARKET_EQUITY, MAX_MARKET_EQUITY]`
  (`100_000_000_000` to `100_000_000_000_000`); the capacity check that caps
  `E + a` at `MAX_MARKET_EQUITY` for later deposits is skipped for the first LP.
- Withdrawal: `out = floor(w * E / S)` for `0 < w <= S`, rejected if
  `out == 0` or below the caller's `min_assets_out`. In an `Open` market the
  remainder must keep `remaining_shares > 0` and
  `remaining_assets >= MIN_MARKET_EQUITY`, so the last holder cannot fully
  exit while the market is open; a close-only market can be emptied to
  `(E, S) = (0, 0)`.
- Arithmetic is checked: `a * S` and `w * E` are checked `u128`
  multiplications (`MathOverflow` on overflow, never a wrap), and `out` must
  fit `u64`.

## Proof (model level, exact integers)

Deposit with `S > 0`: `s = floor(a*S/E)` gives `s*E <= a*S`.

1. Existing holders are not diluted:
   `(E+a)/(S+s) >= E/S` is equivalent to `S*a >= E*s`. True.
   The rounding remainder stays in the pool and lifts everyone's price.
2. Round trip cannot extract: withdrawing all `s` immediately returns
   `out = floor(s*(E+a)/(S+s))`, and `s*(E+a) <= a*(S+s)` is equivalent to
   `s*E <= a*S`. So `out <= a` — never more than was deposited, so nothing
   comes out of the other depositors.
3. Rounding loss bound: `a - out <= ceil(E/(S+s))`. Because
   `s > a*S/E - 1`, we get `a - s*(E+a)/(S+s) = (a*S - E*s)/(S+s) < E/(S+s)`,
   and `out` is within 1 below `s*(E+a)/(S+s)`. The loss is at most roughly
   one share's worth of assets, and it accrues to the pool, not to any
   individual. A dust deposit that would mint 0 shares is rejected outright
   instead of being taken.

Withdrawal of `w < S`: `out = floor(w*E/S)` gives `S*out <= w*E`, so the
remaining holders' price does not fall:
`(E-out)/(S-w) >= E/S` is equivalent to `E*w >= S*out`. True.
Full exit `w = S` returns exactly `E` and leaves `(0, 0)`.

So across any sequence of deposits and withdrawals with no external profit or
loss, the price per share never falls, and no depositor can end a round trip
with more than they put in. Value can only move from the transacting user to
the pool (rounding), never from the existing depositors to the transactor.

## Boundary: first deposit into a zero-share pool

When `S == 0`, the first depositor is minted `E + a` shares, i.e. credited
with the whole pre-existing pool balance `E` as well as their deposit. The
program's own unit test pins this: `shares_for_deposit(100, 7, 0) == 107`,
and a later full exit of those 107 shares returns 107. Reachable ways to have
`E > 0` with `S == 0` include tokens transferred directly to the pool token
account before the first deposit (the account balance is what the code reads)
and a transfer in after a close-only market has been emptied to `(0, 0)`.
No existing depositor loses anything — there are none — but whoever funds the
pool outside the deposit instruction should know the first LP receives it.
This appears to be intended behaviour given the unit test; it is reported
here as a boundary, not as a vulnerability.

The mirror case is safe: a transfer into the pool while `S > 0` raises `E`,
which raises every existing holder's price pro-rata and mints a new depositor
correspondingly fewer shares. It cannot be used to dilute existing holders.

## Checks run

`pricing_model.py` in this directory (Python 3, standard library only,
exact integer/`Fraction` arithmetic, deterministic seeds):

```
python3 evidence/mb03-liquidity-share-pricing/pricing_model.py
```

It verifies, and fails loudly otherwise:

- the program's own unit vectors from `math.rs` (`100, 107, 25, 50`);
- exhaustively for `E, S, a` in `1..300`: deposit non-dilution, round trip
  `out <= a`, and the loss bound;
- exhaustively for `E, S` in `1..200` and every `w <= S`: withdrawal
  non-dilution and exact full exit;
- deterministic large values including near the `u64`/`u128` limits and the
  `MIN/MAX_MARKET_EQUITY` scale (accepted cases satisfy the same invariants;
  the rest are dust or checked-overflow rejections, never wraps);
- 2,000 multi-depositor sequences of 60 mixed deposits/partial withdrawals:
  price per share never falls and share accounting always sums to `S`;
- six error cases are rejections (zero amount, zero-share mint, `E = 0` with
  shares outstanding, checked overflow, zero/over-total withdrawal);
- the first-deposit boundary above;
- negative controls: a round-up minting variant extracts value on a small
  round trip, and a round-up withdrawal variant pays out more than the exact
  share `w*E/S`, diluting the remaining holders (round-up withdrawal alone
  cannot beat the round-trip bound, since the ceiling of a value `<= a` is
  `<= a`). The script prints both counterexamples, proving the checks can
  actually fail.

Two consecutive runs produced byte-identical output (hashes in the PR
description).

## Labels and what was not checked

- Label: **model proof + exhaustive model check**. Not a native test and not
  a compiled-program test; the Rust code was read at the pinned revision and
  modelled, not executed.
- Not checked: the oracle, token custody, the delegated MagicBlock runtime
  and the scheduler (all outside this proof, per the slot terms); settlement
  profit/loss flows that change `E` between a deposit and a withdrawal (the
  fairness result is about the pricing step itself, with `E` taken as given);
  account-validation / PDA / signer checks in the instruction account
  structs; `rescue_position` (under review, not deployed).
- Offline only, made-up values; no real wallets, keys, funds, live markets or
  deployment. MagicBlock has not sponsored, reviewed or endorsed this round.
- AI assistance was used and is disclosed here and in the PR.
