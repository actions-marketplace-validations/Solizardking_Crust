# Phoenix perp margin in Crust

Five small programs with the margin math of [Phoenix](https://docs.phoenix.trade/), compared with the Rust code in its
published SDK, Rise. Each takes numbers in Rise's units and returns one number or refuses.

| Program | Question |
| --- | --- |
| [`rise_margin`](../native/examples/rise_margin.crust) | How much collateral does it take to open this position? |
| [`rise_open`](../native/examples/rise_open.crust) | Is there enough, with the buffer I want on top? |
| [`rise_health`](../native/examples/rise_health.crust) | How far is this position above its liquidation line? |
| [`rise_bid`](../native/examples/rise_bid.crust) | How much margin does one resting bid need, with no position? |
| [`rise_leverage`](../native/examples/rise_leverage.crust) | What is the most leverage allowed between two size tiers? |

```sh
python3 -m pip install solders==0.29.0 z3-solver==5.5.0
python3 -m native.rise_margin --out-dir /tmp/rise-margin
```

You also need `git`, `cargo` and Lean 4.36.0. It takes about two minutes and uses no wallet, RPC, market or account.

## What is checked

**The reference** is the `phoenix-rise-math` crate from
[rise-public at `e181622`](https://github.com/Ellipsis-Labs/rise-public/tree/e181622f568c444ada2d2db217fa0ef49baddb6c)
(MIT). The harness in `sdk/rise-margin-reference` calls its public functions. No Rise code is copied into Crust.

| Program | Size | Beside Rise's code | Mean CU, everyday sizes |
| --- | --- | --- | --- |
| `rise_margin` | 1,824 B | 4,324 cases, all the same | 63 |
| `rise_open` | 1,928 B | 13,740 cases, all the same | 75 |
| `rise_health` | 2,040 B | 16,425 cases, all the same | 85 |
| `rise_bid` | 2,232 B | 6,916 cases, all the same | 105 |
| `rise_leverage` | 1,768 B | 4,126 cases, 4 differ by one | 58 |

- "The same" includes refusals: Crust refuses exactly where Rise overflows or puts the position in a risk tier that is
  not allowed. Every position was priced both long and short.
- Lean proves what each source means on every input. Z3 proves that the compiled bytes equal the source on every input,
  except the 128-bit division routine, which was tested on 21,872 cases.
- 333 single-instruction edits were made to the programs. The byte checker refused 272. The other 61 gave the same
  results on the cases tried.

[Receipt](../native/receipts/rise-margin.json)

## One difference: leverage between tiers

Phoenix lowers the maximum leverage in a straight line as a position grows from one size tier to the next. Rise's client
works this out in floating point. `rise_leverage` uses exact whole numbers.

| Tiers | Sizes tried | Rise one step lower |
| --- | --- | --- |
| Rise's default tiers | 100,057 | 0 |
| Invented tiers, where the exact answer is a whole number | 52,058 | 98 |
| Invented tiers, anywhere else | 47,942 | 0 |

For example, from 54x at 7,119,341 lots to 19x at 8,220,021 lots, a position of 8,031,333 lots is allowed exactly 25x.
Rise says 24x. When they differed, Rise was always the stricter one, so this asks for slightly more margin and never
less. It was not checked against real Phoenix markets or its on-chain program.

## Using it

- The caller supplies the leverage for the position's size. `rise_leverage` gives it when the size lies between two
  tiers. The programs do not pick the tier.
- For a bid below the mark price, pass the mark price as `limit`: Rise charges no fill loss there.
- `rise_health` uses one position's maintenance margin. A real account also counts profit and loss, funding, orders and
  other markets.

## Not covered

- Phoenix's on-chain program. Only its published client math was run.
- Funding, profit and loss, several markets, spot collateral and withdrawals.
- Asks, reduce-only orders, more than one order, and orders beside a position.
- Reading accounts, placing orders or moving money. Perps can lose all of the collateral behind them.
- This is not a security audit, and Ellipsis Labs has not reviewed or endorsed it.
