# Crust LP — fictional two-asset pool specification and model

Status: **draft research, not reviewed.** December 26, 2026.
Scope: an original teaching model over made-up numbers. It is not a DEX, not a deployed
protocol, not an audit, and not compatible with or endorsed by any live protocol.
It holds no assets. There are no program IDs, accounts, wallets, transactions, RPC calls,
price feeds or funds anywhere in this folder.

## Files

| File | What it is |
| --- | --- |
| [`README.md`](README.md) | This specification (Phase 1) |
| [`model/fictional_lp.crust`](model/fictional_lp.crust) | Host-Crust functions: status codes, share, fee, output and residue arithmetic (Phase 2 starter) |
| [`reference.py`](reference.py) | Independent exact-integer Python reference written from this README |
| [`fixtures.json`](fixtures.json) | 41 fixed fictional cases, 60 steps, each with its expected status code |
| [`run.py`](run.py) | Runs the `.crust` model in the repository source interpreter, compares every step with the reference, writes `results.json` |
| [`test_lp.py`](test_lp.py) | Unit, property, rejection and negative-control tests |
| [`results.json`](results.json) | Normalized deterministic results and provenance hashes |
| [program/fictional_lp_pool.crust](program/fictional_lp_pool.crust) | Compiled Crust program with the same rules, as Pool and Position accounts (Phase 2) |
| [program/fictional_lp_pool.proof.json](program/fictional_lp_pool.proof.json), [program/fictional_lp_pool.optimized.proof.json](program/fictional_lp_pool.optimized.proof.json) | Saved compiled-byte proof receipts (default and `--optimize` builds), wall-clock `seconds` removed |
| [program/fictional_lp_pool.idl.json](program/fictional_lp_pool.idl.json) | Program IDL (instruction discriminators and account layouts) |
| [program/replay_litesvm.py](program/replay_litesvm.py), [program/replay_results.json](program/replay_results.json) | Local LiteSVM replay of the compiled program against the reference |
| [program/check_program.py](program/check_program.py), [program/proof_results.json](program/proof_results.json) | Rebuild, re-prove, determinism and negative-control checks |
| [program/benchmark.json](program/benchmark.json) | Phase 3 local CU and ELF-size receipt, default vs `--optimize` |
| [program/test_program.py](program/test_program.py) | Tests for the saved receipts, replay and benchmark, plus a full rebuild check |

## 1. Plain-language glossary

| Term | Meaning in this model |
| --- | --- |
| Pool | A record of two fictional reserves and the LP shares issued against them. |
| Asset A, Asset B | Two made-up units. Amounts are whole numbers of each asset's smallest unit. |
| Reserve | How many smallest units of one asset the pool record holds. |
| LP share | A fictional accounting unit recording a position's proportional claim on the reserves. Not a token, not transferable here. |
| LP supply | The total LP shares issued by the pool. |
| Position | One fictional participant label (for example `fict-alice`) and the LP shares recorded for it. |
| Initial deposit | The first deposit into an empty pool, which sets both reserves and mints the first shares. |
| Deposit | Adding both assets in the pool's current ratio and receiving LP shares. |
| Redemption | Returning LP shares and receiving both assets in proportion. |
| Swap | Giving one asset to the pool and receiving the other, priced by the constant-product rule. |
| Fee | A fixed fraction of a swap's input, kept inside the reserves for LP positions unless part is routed to the protocol bucket. |
| Protocol bucket | A fictional bucket outside the reserves that records the protocol part of swap fees, per asset. |
| Rounding residue | The fractional remainder of an integer division, recorded as a numerator over a stated denominator. It always stays in the pool record. |
| Constant product | The rule that a swap never decreases `reserve_a * reserve_b` once the LP fee stays in the reserves. |
| Rejection | A refused operation with a named status code. The state is unchanged. |

## 2. Schema

All numbers are unsigned integers. The domain bound is `MAX = 2^32 - 1 = 4,294,967,295`
for every reserve, protocol bucket, amount, LP supply and position balance, so every product
of two domain values fits in `u64`. Host Crust has checked `u64`, `muldiv` and `ceildiv`,
but no `u128`, no `sqrt` builtin and no loops, so the integer square root is written with recursion.

```text
Pool {
  reserve_a:         integer   // 0 <= reserve_a <= MAX
  reserve_b:         integer   // 0 <= reserve_b <= MAX
  lp_supply:         integer   // 0 <= lp_supply <= MAX
  protocol_bucket_a: integer   // 0 <= protocol_bucket_a <= MAX, outside the reserves
  protocol_bucket_b: integer
  fee_bps:           integer   // 0 <= fee_bps <= 1000 (teaching cap of 10%)
  protocol_bps:      integer   // 0 <= protocol_bps <= fee_bps
  positions:         map<label, integer>   // sum of values == lp_supply
}
```

The pool is **empty** when `lp_supply == 0` and both reserves are 0 (then `positions` is empty).
The pool is **open** when `lp_supply > 0` and both reserves are positive. Any other combination
is an inconsistent state. Pool labels and asset names are documentation only; the model works on numbers.

## 3. Accounting rules

1. **Exact integers only.** No floating point. Every division states its rounding.
2. **Rounding favours the pool.** Shares minted and redemption outputs are rounded down.
   The matching deposit amount is rounded up. Swap outputs are rounded down. Swap fees are rounded up.
3. **Residue stays in the pool.** Units dropped by rounding down stay in the reserves.
4. **Initial deposit (T1).** `shares = floor(sqrt(amount_a * amount_b))`, with an exact integer
   square root. This is a generic teaching choice and is not claimed to match any live protocol.
5. **Later deposit (T2).** Given `amount_a`, the matching amount is
   `matched_b = ceil(amount_a * reserve_b / reserve_a)` and the shares minted are
   `floor(amount_a * lp_supply / reserve_a)`. Rejected if `matched_b > max_b`.
6. **Redemption (T3, T4).** `out_a = floor(shares * reserve_a / lp_supply)`,
   `out_b = floor(shares * reserve_b / lp_supply)`. Rejected if both outputs are 0; one zero
   output is allowed. Redeeming the last shares empties the pool.
7. **Swap, exact input (T5, T6).** For input `dx` on the input side:
   `fee = ceil(dx * fee_bps / 10000)` (0 if `fee_bps == 0`),
   `protocol = floor(fee * protocol_bps / fee_bps)` (0 if `fee_bps == 0`),
   `net = dx - fee`, `out = floor(reserve_out * net / (reserve_in + net))`.
   The input reserve grows by `dx - protocol`, the input-side protocol bucket grows by
   `protocol`, and the output reserve shrinks by `out`.
8. **Determinism.** The same state and input always give the same result. No time, randomness or external data.

### Status codes and check order

| Code | Name | Meaning |
| ---: | --- | --- |
| 0 | accepted | Operation applied |
| 1 | zero_amount | Amount or shares is zero |
| 2 | above_max | An input or state value is above MAX |
| 3 | pool_not_empty | Initial deposit on an open pool |
| 4 | pool_empty | Operation needs an open pool |
| 5 | inconsistent_state | Mixed empty state, open pool with a zero reserve, position sum differs from supply, or bad fee settings |
| 6 | result_above_max | A reserve, supply or protocol bucket would exceed MAX |
| 7 | zero_shares | No shares would be minted |
| 8 | matching_above_max_b | Matching B amount is above `max_b` |
| 9 | shares_above_position | Redeeming more shares than the position holds |
| 10 | zero_output | Nothing would come out |
| 11 | below_min_out | Swap output is below `min_out` |

Checks run in this order, and the first failing check decides the code:

- **T1:** above MAX (2) → pool not empty or inconsistent (3 if open, else 5) → zero amount (1) → zero shares (7).
  Because a zero amount is rejected first, code 7 cannot occur for T1.
- **T2:** amount or `max_b` above MAX (2) → pool problem (2, 4 or 5) → zero amount (1) → result above MAX (6) → zero shares (7) → matching above `max_b` (8).
- **T3/T4:** position or shares above MAX (2) → pool problem (2, 4 or 5) → zero shares (1) → shares above position (9) → zero output (10).
- **T5/T6:** bucket, input or `min_out` above MAX (2) → pool problem (2, 4 or 5) → bad fee settings (5) → zero input (1) → result above MAX (6) → zero output (10) → below `min_out` (11).

A pool problem is: a state value above MAX (2); position sum differs from supply (5); empty pool (4);
or inconsistent state (5).

## 4. State transitions and status

| ID | Transition | Spec status | Model status |
| --- | --- | --- | --- |
| T1 | initial deposit | specified | implemented in host Crust and in the compiled program, compared with the reference |
| T2 | proportional deposit | specified | implemented in host Crust and in the compiled program, compared with the reference |
| T3 | partial redemption | specified | implemented in host Crust and in the compiled program, compared with the reference |
| T4 | full redemption of the last shares | specified | implemented (same rule as T3) in host Crust and in the compiled program, compared with the reference |
| T5 | swap A to B, exact input | specified | implemented in host Crust and in the compiled program, compared with the reference |
| T6 | swap B to A, exact input | specified | implemented (same functions with reserves swapped) in host Crust and in the compiled program, compared with the reference |
| T7 | swap, exact output | deferred | not started |
| — | single-asset deposit, share transfers | excluded from v0 | — |

Every rejected step leaves the pool record unchanged; the runner checks this for every fixture.

The `.crust` file computes status codes and arithmetic. `run.py` keeps the position map and
applies accepted results to the reserves, supply and buckets, passing the position sum and the
acting position's balance into the model.

## 5. Evidence in this folder

Reproduce from the repository root with Python 3.10 or newer. No network, keys or funds are used.

```sh
python3 research/liquidity-pools/run.py --check
python3 research/liquidity-pools/test_lp.py
```

`run.py --write` regenerates `results.json`. The recorded result: 41 cases and 60 steps,
29 accepted and 31 rejected, 0 disagreements between the host-Crust interpreter and the
reference, and every rejection code 1–11 exercised. `test_lp.py` also checks the recursive
square root against `math.isqrt`, supply conservation, rounding directions, and four
deliberately wrong models (ceil share mint, floor matching amount, floor swap fee, ceil
redemption), each of which the comparison catches.

These are fixture-level checks of a source model. They are scoped properties on finite inputs,
not a compiled-byte proof, a Lean theorem or a security audit.

| Stage | Status |
| --- | --- |
| Host-Crust source interpreter vs reference | passed |
| Compiled ELF build (default and `--optimize`) | passed |
| Local LiteSVM replay of the compiled program | passed, with one recorded known difference |
| Agave replay | not run |
| Compiled-byte Z3 proof (`crust program`) | passed, 74 of 74 rules in both builds |
| Lean exact-ELF proof | not run |
| Deployment | not run |

## 5a. Compiled program, byte proof and local replay (Phase 2)

[program/fictional_lp_pool.crust](program/fictional_lp_pool.crust) writes the same rules as a
Crust program with two account types: `Pool` (authority, reserves, LP supply, protocol buckets,
fee settings) and `Position` (pool, holder, shares). It keeps fictional numbers only: no token
accounts, no `send` or `close`, nothing moves.

Differences from the host-Crust model, forced by the program subset:

- Programs have no recursion, so the initial deposit takes the claimed shares and checks
  `shares^2 <= a*b` and, when `shares < MAX`, `(shares+1)^2 > a*b`. That is exactly
  `shares = floor(sqrt(a*b))`.
- Programs have no `ceildiv`, so `ceil(x / d)` is written `(x + d - 1) / d`.
- A failed `require` stops the instruction. The numeric status codes are not returned.
- One call sees one position. The program checks `position.shares <= pool.lp_supply` on deposit,
  but it cannot check that all positions together equal `lp_supply`. On the fixture
  `deposit-position-sum-mismatch` the reference rejects and the program accepts. This is recorded
  as a known difference in `replay_results.json`.

Reproduce from the repository root with a Python that has the pinned Z3 and Solders 0.29.0
(see `native/requirements-install.lock`). Nothing is installed by these commands.

```sh
python3 research/liquidity-pools/program/check_program.py --check
python3 research/liquidity-pools/program/test_program.py
```

Recorded result:

- Default build: PROVED, 74 of 74 rules, ELF 9,792 bytes, SHA-256 `e6d50c70...ba73`.
- `--optimize` build: PROVED, 74 of 74 rules, ELF 9,736 bytes, SHA-256 `8422e73b...efa9`.
- Two builds of each kind give identical ELF, IDL and receipt (ignoring the wall-clock `seconds`).
  Saved receipts match a fresh proof. An edited source and a receipt with a zeroed ELF hash are rejected.
- Local LiteSVM replay (Solders 0.29.0): 41 cases, 60 steps, 30 accepted and 30 rejected by the VM,
  0 mismatches apart from the one known difference above, no rejected step changed account bytes,
  and the lifecycle through `create_pool` and `open_position` behaved as expected, including a
  wrong claimed share count (sent while the pool is still empty, before the successful initial
  deposit, so the square-root check itself is exercised) and a redemption above the position,
  both refused with every account byte unchanged. For the known difference, the accepted state
  is compared with the ordinary deposit transition.

The byte proof covers the rules written in the program. It is not a Lean exact-ELF proof and not an audit.

## 5b. Local benchmark (Phase 3)

Same runtime (LiteSVM / Solders 0.29.0) and same fixed fixtures for both builds. Accepted calls only.

| Operation | Accepted calls | Baseline median (range) CU | `--optimize` median (range) CU |
| --- | ---: | --- | --- |
| initial deposit | 7 | 163 (140-163) | 163 (140-163) |
| deposit | 7 | 243 (243-243) | 243 (243-243) |
| redeem | 8 | 251 (251-251) | 251 (251-251) |
| swap A to B | 5 | 225 (162-225) | 225 (162-225) |
| swap B to A | 3 | 236 (173-236) | 236 (173-236) |

Init: `create_pool` 227 CU baseline, 220 CU optimized (-7). `open_position` 237 CU in both.
ELF size: 9,792 -> 9,736 bytes (-56). No accepted-call CU regression. This LP benchmark is separate
from the bonding-curve and AMM Arena benchmarks and says nothing about mainnet throughput.

## 6. Scope exclusions

- No deployed program IDs, addresses, mints, accounts or actual positions.
- No transaction construction, signing, wallets, RPC, external price feeds or live data.
- No real assets, liquidity provisioning, token issuance, trading or financial execution.
- No comparison against, or claim of compatibility with, any live protocol. Public documentation
  may be cited for terminology only.
- No exploit derivation, extraction-path analysis, or testing against third-party infrastructure.
- No performance or mainnet claims.

## 7. Boundary with existing work

- **RAY-02 (#655, active):** bounded fictional liquidity share and rounding calculations compared
  against pinned public Raydium reference material. This folder does not pin, port or compare
  against that reference.
- **MET-01 (#652, accepted):** synthetic Meteora liquidity-position bookkeeping against pinned docs. Not repeated here.
- **MET-02 (#653, accepted):** synthetic Meteora fee allocation conformance. The fee split here is an original teaching rule.
- **MB-03 (#440, accepted):** fairness of share pricing. Cited, not re-run.
- **#229 / #273:** graduation accounting and CPMM handoff evidence. Not modified.
- **#638 / #646 / #674 / #722:** AMM performance and Arena work. Any later LP benchmark stays separate.

Proposed community lanes LP-01 to LP-05 are unfunded proposals awaiting owner approval. Nothing
here creates a bounty, commitment or assignment.
