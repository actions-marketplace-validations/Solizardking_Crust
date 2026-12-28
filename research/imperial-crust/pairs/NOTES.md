# IMP-07 - written specification

This page is the specification the code is checked against. It is written before the code and
independently of it: `reference_pairs.py` was written from this page, and `pairs_model.crust`
is the Crust side of the same statements.

Fictional, synthetic, offline. No live venue data, no real market, no trading.

## Units and domain

| Name | Meaning | Bound |
| --- | --- | --- |
| `MAX` | every stored value | 4294967295 (2^32 - 1) |
| `price` | synthetic integer price in the pair's price scale | `<= MAX` |
| `size` | synthetic integer size in the pair's size scale | `<= MAX` |
| `price_scale` | display scale of the price, positive | `1 .. MAX` |
| `size_scale` | display scale of the size, positive | `1 .. MAX` |
| `tick` | price grid step, positive | `1 .. MAX` |
| `lot` | size grid step, positive | `1 .. MAX` |
| `base_id`, `quote_id` | numeric asset identifiers | `0 .. MAX` |

Integer wire scales of any live venue are **not** published in the documentation this pack
reads (see `SOURCES-PAIRS.md`), so no scale here is claimed to match a real venue. The scales
are inputs to the model, stated per fixture.

## Status codes

Every function that can refuse returns a status. A refusal is a status, never an exception,
and never a zero that could be mistaken for a computed value.

| Code | Meaning |
| ---: | --- |
| 0 | accepted |
| 3 | `base_id == quote_id`, so the pair order is ambiguous |
| 4 | `tick == 0` |
| 5 | `lot == 0` |
| 6 | a scaled value would pass `MAX` |

## Statements

1. `pair_status(base, quote, tick, lot)` is `3` when the two identifiers are equal, else `4`
   when `tick` is zero, else `5` when `lot` is zero, else `0`. The first failing condition in
   that order is the code returned.
2. `label_status(base, quote)` is `3` when the identifiers are equal, else `0`.
3. `display_price(price, price_scale)` is `price * price_scale`. It is a raw product with no
   rounding, and callers must check `display_status` first.
4. `display_status(price, size, price_scale, size_scale)` is `6` when any input passes `MAX`,
   or when `price * price_scale` or `size * size_scale` passes `MAX`; otherwise `0`.
5. `round_price_down(price, tick)` is `floor(price / tick) * tick`. A `tick` of zero has no
   grid; `pair_status` refuses that pair before this function is used, and the function
   returns `0` for it so that it stays total.
6. `round_size_down(size, lot)` is `floor(size / lot) * lot`, with the same rule for `lot`.
7. `notional(price, size, price_scale, size_scale)` is
   `floor(price * size / (price_scale * size_scale))`, and `0` when either scale is zero.
8. `notional_status(price, size, price_scale, size_scale)` is `6` when either scale is zero or
   either `price` or `size` passes `MAX`; otherwise `0`.

## Program statements

`program/pairs_catalog.crust` is a display catalog. Its rules, all checked by the prover:

- `always authority == old(authority)`
- `always base_id != quote_id`
- `always tick > 0 && lot > 0`
- `always price_scale > 0 && size_scale > 0`
- `always last_shown <= 4294967295`

`create_pair` refuses a pair whose two identifiers are equal, a zero grid, and a zero scale.
`set_display` refuses a caller who is not the pair authority, a price above `MAX`, and a
display value that would pass `MAX`; it stores the price rounded down to the tick and that
rounded price times the display scale.

## What is not claimed

- No live venue, protocol or product is modelled, and no compatibility is claimed.
- No live API was called; the documented interfaces were read, not probed.
- Integer wire scales are not published in the documentation read, so none is claimed.
- The program holds no assets, constructs no transaction, quote or order, and signs nothing.
- The proofs cover the rules written above and nothing else; a rule that is not written is
  not checked.
