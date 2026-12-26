# IMP-01 documentation and version matrix

Independent catalogue of Imperial public documentation as fetched on 2026-12-26. This page is not affiliated with Imperial and does not claim partnership.  <!-- pragma: allowlist secret -->

Live trading endpoints were not called. The documented OpenAPI URL `https://api.imperial.trade/api/v1/openapi.json` and REST base `https://api.imperial.trade/api/v1` were recorded from the docs and left unprobed.

## Fetch log

| URL | HTTP | Bytes | SHA-256 | Notes |
| --- | ---: | ---: | --- | --- |
| https://docs.imperial.trade/ | 200 | 408312 | f61b414c12ecad3644fa690fe502d82c960021c8fc2657588c0bd3d052055574 | Landing HTML. Visible `Last updated` timestamp `2026-12-04T20:18:22`. |  <!-- pragma: allowlist secret -->
| https://docs.imperial.trade/llms.txt | 200 | 3569 | 05cdb56e82c5f7fd9ab8ea3bc4ec641ad76c9acdf81db9dec38c7803c6e7e996 | Index. |  <!-- pragma: allowlist secret -->
| https://docs.imperial.trade/developers/api.md | 200 | 2524 | d933b8ed1a43867f10f15297723f8f1b011430c1733e09090f4c569243b9ba77 | Available on 2026-12-26. The attached brief said this detail page was unavailable during an earlier review. |  <!-- pragma: allowlist secret -->
| https://docs.imperial.trade/developers/api | 200 | 398514 | (HTML; markdown pin above) | Same API page as HTML. |  <!-- pragma: allowlist secret -->
| https://docs.imperial.trade/llms-full.txt | 200 | 103418 | ebddbc92052505c69bc4000227b91651f52d8c6acefd8e9df350e420803e329a | Full markdown export. |  <!-- pragma: allowlist secret -->
| https://docs.imperial.trade/sitemap.md | 200 | 3569 | 05cdb56e82c5f7fd9ab8ea3bc4ec641ad76c9acdf81db9dec38c7803c6e7e996 | Same bytes as `llms.txt` on this fetch. |  <!-- pragma: allowlist secret -->
| https://docs.imperial.trade/trading/markets.md | 200 | 2686 | d6c53dc2d4f8ca5c6d41b4f382323f5e436397e6d500d163be7daa3d1bad2392 | Current markets page. |  <!-- pragma: allowlist secret -->
| https://docs.imperial.trade/trading/prices.md | 200 | 2075 | c783ae2a69f5b832b7a05f072cf5a4471605e161f3e1b54db20d8d5d4950dbd1 | Three prices. |  <!-- pragma: allowlist secret -->
| https://docs.imperial.trade/imperial/fees.md | 200 | 2705 | 18082b60afa4c4450079dd4071562644553e384fa45287b1e76e3d89347b9bc0 | 1 bp fee. |  <!-- pragma: allowlist secret -->
| https://docs.imperial.trade/margin-and-risk/funding-rates.md | 200 | 1634 | 194d0f2dd4476acbc87c257b02b18f4f4abf6fb3845fb89c67021be99515b6e0 | Continuous funding. |  <!-- pragma: allowlist secret -->
| https://docs.imperial.trade/margin-and-risk/halts.md | 200 | 1631 | 176f9e3c4ca73f72f4a2f17105077d6428dfd5462f73140c592b5887620597b1 | Halt endpoint named. |  <!-- pragma: allowlist secret -->
| https://docs.imperial.trade/trading/order-types.md | 200 | 3718 | cebc8b675017dc4159c154855d96da148f540dc7ea5eb1f9a465f5d8ccb1d148 | Order types. |  <!-- pragma: allowlist secret -->
| https://docs.imperial.trade/developers/builder-codes.md | 200 | 1620 | 450da4c7719557baf1f4c7e1143be9745d1fbcf8e215f532cc96d2ff4bb1a9bc | Builder fee preview fields. |  <!-- pragma: allowlist secret -->
| https://docs.imperial.trade/trade/markets.md | 200 | 2139 | a4f5e38008bb68d7ce0154e5ddf0fe979d0b34227504abb03308f6d58857530c | Body is **Page Not Found**. Guessed `/trade/` path is retired or never published. |  <!-- pragma: allowlist secret -->
| https://docs.imperial.trade/trade/prices.md | 200 | 2174 | 2529b2a2692ff0a927218635cedf0e3426665c102bb3c43792ff911d54196b16 | Body is **Page Not Found**. |  <!-- pragma: allowlist secret -->
| https://docs.imperial.trade/trade/order-types.md | 200 | 2162 | a06408fc4c874271f49430c4b2b3974d27183d6bf49d16de9dc7fc6f741dabc4 | Body is **Page Not Found**. |  <!-- pragma: allowlist secret -->
| https://docs.imperial.space/ | 200 after redirect | 408312 | same as landing | Redirected to `https://docs.imperial.trade/`. Terms still mention `docs.imperial.space` and `imperial.space`. |  <!-- pragma: allowlist secret -->

GitBook missing pages returned HTTP 200 with a not-found body. Status alone is not availability.

## Current documented public data interfaces

Quoted from official docs. Integer wire scales are **not** published on these pages.

| Interface | Documented role | Fields / units named in docs | Nullable? |
| --- | --- | --- | --- |
| `GET /api/v1/armada/markets` | Current market list and leverage / `marginTiers` | Live list; docs do not publish field types | unknown |
| `GET /api/v1/armada/orderbook?asset=BTC` | Public book | asset query | unknown |
| `GET /api/v1/armada/fills` | Last-24h fill quality | not fully specified on the API index page | unknown |
| `GET /api/v1/armada/quote` | Estimate, not a firm price | `servedAtMs`, `quote.bookAgeMs`, `quoteId`, `expiresAtMs` (20s) | unknown |
| `GET /api/v1/armada/halt?asset=BTC` | Halt, announcement, failover | halted, since, announced, backup liquidity | `since` implied optional when not halted; not schema-specified |
| `GET /trade-preview?...&builderCode=CODE` | Builder fee preview | `builderFeeUsd`, `builderFeeBps` | unknown |
| Docs MCP | `https://docs.imperial.trade/~gitbook/mcp` | documentation search | n/a |

Trading, account, quote-to-order, and builder payout routes are documented and **out of scope** for this showcase.

## Semantics recorded from current docs

- Imperial describes itself as a Solana perpetuals exchange. Fills use external liquidity; positions are recorded on Solana.
- Liquidity docs name Lighter and Hyperliquid as the combined books. Older venue lists are not assumed current.
- Trading fee: 0.01% (1 bp) of notional on open and on close. No platform fee, maker/taker split, or spread markup on top.
- Builder fee: up to 0.10% of filled notional; liquidations carry none.
- Funding: positive rate means longs pay shorts. Accrues every second. Charged on entry notional in USD. Example: long $20,000, +0.001% per hour, 24 hours → $4.80.
- Prices: fill, mark, verification (Pyth). Verification does not refuse trades.
- Profiles: up to six subaccounts.
- Rate limits: 600 requests/minute, bursts to 120; signed-in is per wallet, otherwise per IP.
- Collateral: USDC. Docs state deposits sit in the Imperial program.

## Units this showcase uses

Because the public narrative docs do not publish integer encodings, IMP-02/03 pin **original Crust fixture units**:

- `usd_micro`: 1 USD = 1_000_000
- `usd_nano`: 1 USD = 1_000_000_000
- `bps`: 1 = 0.01%
- `rate_e9_per_hour`: 10_000 = 0.001% per hour

These are labelled fictional. They are not asserted as current Imperial API integers.

## Historical owner-adapter assumptions (unverified)

The private owner repository `Solizardking/imperial-perps-mcp-server` README describes public marks, funding, routes and market reads plus gated trading tools. Historical wire notes in that README include Phoenix/`underwriter=2`, profiles 0–5, `triggerPrice` ×1e9, `marketPrice` ×1e6, and µUSD sizes. Current official docs fetched here do **not** restate those encodings. Treat them as historical until verified against current official Imperial docs. No adapter source was copied.

## Unavailable or retired

- Guessed paths `/trade/markets.md`, `/trade/prices.md`, `/trade/order-types.md` return not-found bodies.
- Full endpoint field schemas live on the documented API reference/OpenAPI URLs, which this research did not call.
- Terms still cite older `imperial.space` documentation hosts; `docs.imperial.space` redirected to `docs.imperial.trade` on this fetch.
