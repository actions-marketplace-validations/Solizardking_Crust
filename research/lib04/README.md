# LIB-04: Routing and quote metadata library (offline display only)

Activated for @creasylol on
[#1007](https://github.com/Solizardking/Crust/issues/1007#issuecomment-8161507719)
(parent [#1003](https://github.com/Solizardking/Crust/issues/1003)):
catalogue documented public Jupiter and other available routing interfaces;
implement pure offline display types and fixture conversions with units and
source provenance. **No route selection, transactions or trading.** This
package is a metadata catalogue plus display/validation helpers over
synthetic fixtures. It makes no network calls, builds no transaction, signs
nothing, and chooses no route.

## Sources (exact references, accessed 2026-12-28)

| Interface | Official source | Version/date | Status here |
|---|---|---|---|
| Jupiter Swap API v2, `GET /swap/v2/order` | https://developers.jup.ag/docs/api-reference/swap/order | Page updated 2026-10-02T07:38:24Z; accessed 2026-12-28 | Catalogued; display types implemented |
| Jupiter Swap API v1 (legacy), `GET /swap/v1/quote` | https://raw.githubusercontent.com/jup-ag/jupiter-quote-api-node/6dbd33abfaa1f495f28ad122b3c06edf4ce28360/swagger.yaml (official `jup-ag` org, pinned to immutable commit `6dbd33abfaa1f495f28ad122b3c06edf4ce28360`, `swagger.yaml` blob `80c7c58c183057cd7c2b66be6d7444bceb5dba4e`) | OpenAPI 3.0.2, API version 1.0.0; accessed 2026-12-28 | Catalogued; display types implemented |
| Jupiter Swap v2 `/build`, `/execute`; v1 `/swap`, `/swap-instructions` | Same sources as above | As above | Catalog-only, **not implemented**: they build transactions/instructions, which is outside this slot's scope |
| DFlow, OKX (named as routers inside Jupiter v2 `router`/`excludeRouters`) | Named in the v2 `/order` page above | As above | Catalog-only rows: no separate official interface documentation was sourced for this slot, so no fields are claimed for them |

Provenance/licensing: field names, types and unit semantics above are facts
taken from Jupiter's public documentation. No Jupiter code, schema text or
documentation prose is copied; `quote_display.py` and `quote_display.crust`
are original implementations. No licence grant for the documentation itself
was found at the sources above, so nothing beyond factual interface metadata
is reused. If Jupiter publishes different terms, the catalogue rows should
be re-checked against them.

## Documented field catalogue (display-relevant subset)

### Swap v2 `GET /order` response

| Field | Type | Unit / meaning |
|---|---|---|
| `inputMint`, `outputMint` | string | Mint addresses (base58) |
| `inAmount`, `outAmount` | string | Atomic (smallest) units of input/output mint; request `amount` is likewise "in the smallest unit of the input token" |
| `otherAmountThreshold` | string | Minimum output after slippage, output atomic units |
| `swapMode` | enum | `ExactIn` only (currently) |
| `slippageBps` | integer | Basis points, 0–10000; auto-determined if unset |
| `priceImpact` | number | Price impact in **percentage points** (−0.1 = −0.1%); divide by 100 for a decimal fraction |
| `priceImpactPct` | string | **Deprecated** decimal price-impact ratio; superseded by `priceImpact` |
| `routePlan[]` | array | Steps with `swapInfo{ammKey,label,inputMint,outputMint,inAmount,outAmount}`, `percent`, `bps`, `usdValue`, `hopSlippageBps`, `candidateSwaps[]` |
| `router` | enum | `metis`, `jupiterz`, `dflow`, `okx` (which router won — display metadata only here) |
| `feeBps`, `platformFee{amount,feeBps,feeMint}` | number/object | Fee rate in basis points; fee amount in `feeMint` atomic units |
| `signatureFeeLamports`, `prioritizationFeeLamports`, `rentFeeLamports` | number | Lamports (1 SOL = 10^9 lamports) |
| `transaction`, `requestId`, `quoteId`, `expireAt` | string | Transaction assembly/execution fields — catalogued, never used here |

### Legacy Swap v1 `GET /quote` response (`QuoteResponse`)

Required: `inputMint`, `outputMint`, `inAmount`, `outAmount`,
`otherAmountThreshold`, `swapMode`, `slippageBps`, `priceImpactPct`,
`routePlan`. Optional: `instructionVersion` (`V1`/`V2`, nullable),
`platformFee{amount,feeBps}`, `contextSlot` (uint64 slot), `timeTaken`.
`swapMode` is `ExactIn` or `ExactOut`; `slippageBps` is uint16;
`routePlan[]` steps carry `swapInfo{ammKey,label,inputMint,outputMint,
inAmount,outAmount}`, `percent` (uint8, nullable) and `bps` (uint16).
`outAmount` includes platform and DEX fees, excluding slippage;
`otherAmountThreshold` is the minimum output after `slippageBps` (ExactIn).

### Unit traps this library exists to prevent

1. **Atomic vs display amounts.** Neither interface returns mint decimals
   in the quote. `parse_quote` therefore requires a `decimals_by_mint`
   provenance map and refuses to guess; reading a 6-decimal amount as
   9-decimal is a silent 1000× error (negative control in the tests).
2. **`priceImpactPct` (v1) vs `priceImpact` (v2).** The v1 string is a
   decimal *ratio* (`"0.0012"` = 0.12%) despite its name; the v2 number is
   *percentage points* (`-0.12` = −0.12%). They differ by 100× and are
   separate, version-named helpers here.
3. **Threshold direction.** ExactIn thresholds floor the output;
   ExactOut (v1 only) thresholds ceil the input. `threshold_matches()`
   recomputes the documented value for cross-checking a payload.
4. **Route shares.** `percent` shares total 100, `bps` shares total 10000,
   when present; `percent` may be null in v1, reported as `None`, not 0.

## Implementation

- `quote_display.py` — pure stdlib display types (`AtomicAmount`,
  `QuoteDisplay`, `RouteStepDisplay`), exact integer/`Fraction` arithmetic,
  no floats in conversions, strict rejection of malformed amounts
  (signs, decimal points, JSON numbers where strings are documented).
- `quote_display.crust` — original native helpers for the same threshold /
  share-total arithmetic in checked-u64 style, with the overflow bound
  asserted explicitly.
- `fixtures.json` — three synthetic payloads (fictional mint labels, round
  amounts; nothing fetched live): v2 ExactIn two-step, v1 ExactIn, and v1
  ExactOut with a zero-decimal mint and null `percent`.
- `test_quote_display.py` — fixture checks against an independent
  `Fraction` reference recomputed in the test, a threshold sweep, and
  negative controls (missing decimals provenance, wrong-decimals scale,
  off-by-one threshold, share totals ≠ 100/10000, malformed amounts,
  out-of-range bps, v2 ExactOut, empty route plan).
- `verify_native.py` — pinned compiler/runtime receipt for the `.crust`
  helpers (see Native receipt below); writes `crust_receipt.json`.
- `run.py` — regenerates `receipt.json` + `SHA256SUMS` offline.

## Reproduce (offline, stdlib only)

```bash
cd research/lib04
python3 -m unittest test_quote_display -v
python3 run.py        # rewrites receipt.json and SHA256SUMS
sha256sum -c SHA256SUMS
# Native leg (from the repo root of a Crust checkout):
./crust check research/lib04/quote_display.crust
./crust compile --target python --out /tmp/quote_display_gen.py \
    research/lib04/quote_display.crust
python3 research/lib04/verify_native.py   # rewrites crust_receipt.json
```

## Coverage: `.crust` vs host-only vs catalog-only

Every operation in this package, marked honestly. The `.crust` module is a
scoped scalar slice (checked-u64 arithmetic only); string/JSON/`Fraction`
work is host-only Python and is not claimed as native. The deliverable is
scoped offline display metadata, not a live routing client.

| Operation | Where | Status |
|---|---|---|
| `exact_in_threshold(out, bps)` — ExactIn `otherAmountThreshold` floor | `quote_display.crust` + `quote_display.py` (`slippage_threshold_atomic(..., "ExactIn")`) | Implemented in `.crust`; compiled and run (see Native receipt) |
| `bps_percent_floor(bps)` — whole-percent floor of bps | `quote_display.crust` only (host `bps_to_percent` is the exact `Fraction`, not the floor) | Implemented in `.crust`; compiled and run |
| `percent_total_ok(total)` / `bps_total_ok(total)` — route-share total must be 100 / 10000 | `quote_display.crust` (host sums shares in `QuoteDisplay.route_share_totals`) | Implemented in `.crust`; compiled and run, incl. trap cases |
| `slippage_threshold_atomic(..., "ExactOut")` — ceil input threshold (v1 only) | `quote_display.py` | Host-only (Python); no `.crust` helper claimed |
| `bps_to_percent(bps)` — exact `Fraction` percent | `quote_display.py` | Host-only (Python) |
| `AtomicAmount` / `from_quote_field` / `display()` / `as_fraction()` — atomic-string parsing, decimals provenance, exact decimal display | `quote_display.py` | Host-only (Python): string parsing + decimals map |
| `price_impact_fraction_v1` / `price_impact_fraction_v2` — decimal-string parsing, version-separated units | `quote_display.py` | Host-only (Python): string/`Fraction` parsing |
| `parse_quote`, `QuoteDisplay` (`threshold_matches`, `route_share_totals`), `RouteStepDisplay`, `QuoteDisplayError`, `_parse_atomic`, `_check_decimals`, `_parse_decimal_fraction` — payload validation, JSON-shape checks, decimals-by-mint map | `quote_display.py` | Host-only (Python): JSON/dict assembly |
| Jupiter v2 `/build`, `/execute`; v1 `/swap`, `/swap-instructions` | README catalogue | Catalog-only, not implemented (transaction building, out of scope) |
| DFlow / OKX router rows; USD-value fields; `transaction`/`requestId`/`quoteId`/`expireAt`/`contextSlot` freshness | README catalogue | Catalog-only, not implemented / not converted / not freshness-checked |

## Native receipt (pinned compiler and runtime)

Updated against Crust `main` at
`6a8217fbbb3b2ce4ff1dffd0f6ee31006a5a2163` (maintainer checked against
`7b619844`; main had moved on, and `research/lib04/` does not exist on
current main, so this package remains additive with no conflicts).
Toolchain: `crust 0.1.0`, compiler SHA-256
`b1eef74c507092b239e5efc691868be360a9d2f5381a7f3ec807530655e41583`
(`compiler.version.toolchain()`), Python 3.12.3. Full machine-readable
receipt: `crust_receipt.json`, regenerated by `verify_native.py`.

```
./crust check research/lib04/quote_display.crust
  -> research/lib04/quote_display.crust: ok            (exit 0)
./crust compile --target python --out /tmp/quote_display_gen.py \
    research/lib04/quote_display.crust
  -> compiled (python backend)                        (exit 0)
./crust eval --value-only research/lib04/quote_display.crust \
    exact_in_threshold '[300000000, 50]'   -> 298500000
./crust eval --value-only ... bps_percent_floor '[250]'   -> 2
./crust eval --value-only ... percent_total_ok '[100]'    -> 1
./crust eval --value-only ... bps_total_ok '[10000]'      -> 1
python3 research/lib04/verify_native.py
  -> type-check: ok; generated python backend: ok
  -> ALL 733 comparisons per backend + 14 trap checks passed
     (interpreter == generated backend == independent Fraction/int
      reference; exact_in_threshold 330, bps_percent_floor 401,
      percent_total_ok 1, bps_total_ok 1; traps: bps 10001, amount
      above the u64 bound, share totals 99/101 and 9900/10001)
```

Scope note: sBPF/program build not run — this is a scalar fn module, not a
program. No live Jupiter call, by design.

## Evidence

| Leg | Result |
|---|---|
| Unit/fixture tests (`python3 -m unittest test_quote_display -v`) | Pass — see `receipt.json` for exit code and file hashes |
| Independent reference | Thresholds and price-impact fractions recomputed with `Fraction` inside the tests, not imported from the module |
| Negative controls | Included, listed above; each asserts rejection or detection |
| `.crust` helpers compiled and run with the pinned Crust toolchain | Pass — `crust 0.1.0` at main `6a8217fbbb3b2ce4ff1dffd0f6ee31006a5a2163`; `./crust check` + `compile --target python` + `eval` exit 0; 733 comparisons per backend (interpreter == generated == independent reference) + 14 trap checks; see `crust_receipt.json` / `verify_native.py` |
| Live Jupiter API call | **Not run, by design** — scope is offline display of documented metadata; fixtures are synthetic |
| Repo-wide test suite | **Not run** — this package is additive under `research/lib04/` and touches no existing code |

## Scope and limitations

Display and validation of documented quote metadata only. Not a router, not
a quote client, not price advice: fixture amounts are invented, and a
payload passing these checks says nothing about whether a route is good,
current (`contextSlot`/expiry are catalogued, not freshness-checked), or
executable. USD-value fields (`inUsdValue`, `usdValue`, …) are catalogued
but not converted, since their pricing provenance is not documented at the
sources above. DFlow/OKX rows are catalog-only until their own official
interface docs are sourced.

## Disclosures

- AI assistance (Muse) used for research, implementation and this PR;
  disclosed per slot terms.
- Original work; no third-party code copied. DCO sign-off on the commit.
- Offline only: no funds, keys, signing, broadcasting, trading or deployment.
