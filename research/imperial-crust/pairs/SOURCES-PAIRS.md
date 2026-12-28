# Sources and pins for IMP-07

Independent research. Not affiliated with, endorsed by or partnered with Imperial.

## What this slot needed from the documentation

The slot asks for fictional pair records and display helpers with explicit units. The only
documented facts this pack uses are: which public interfaces exist, that prices and sizes are
integers on the wire, and that a market list and pair product definitions exist. Everything
else - scales, grids, rounding - is a stated assumption of this pack, not a documented fact.

## Pins

| Item | Pin |
| --- | --- |
| Documentation read | 2026-12-26 (fetch log in `../SOURCES.md`) |
| Crust toolchain | `crust 0.1.0`, compiler sha256 `b1eef74c507092b239e5efc691868be360a9d2f5381a7f3ec807530655e41583`, z3 5.5.0 |
| Crust repository pin | the commit this pack is submitted against (see the pull request) |
| License | Apache-2.0, as the rest of this research pack |

## Documented facts used

| Fact | Where it comes from |
| --- | --- |
| A public market list endpoint exists (`GET /api/v1/armada/markets`) | `../SOURCES.md` fetch log, docs pages read 2026-12-26 |
| Prices and sizes are integers on the wire, scale not published | same; recorded as `unknown` there |
| Pair/market product definitions are documented per product page | same |

## Marked unknown on purpose

- Integer wire scales for price and size. The documentation read does not publish them, so
  this pack does not assert them and treats both scales as model inputs.
- Live availability of any pair. Not inferred anywhere in this pack.
- Fee, funding and tick/lot values of any live venue. None is used.

## Not done

No live API was called, no venue was probed, no credential was used, and no live data was
stored. The only network reads behind this pack are the documentation fetches recorded in
`../SOURCES.md`.
