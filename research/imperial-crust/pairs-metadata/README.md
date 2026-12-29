# IMP-06 — public pairs-market metadata catalog

Independent research for IMP-06 (#1016), activated for @Yulius03 on
2026-12-28 (activation comment on #1016; activation ledger PR merged before
work started). Not affiliated with, endorsed by or partnered with Imperial.
Documentation only: no live API was called, no trading, transaction
construction, signing, deployment, exploitation or funds.

## Question

What do the current official public Imperial docs actually define about
markets and about a native *pair* product — definitions, source pins, unit
conventions and availability labels — and what is undocumented?

## Sources read (2026-12-28T20:21:17Z)

| Source | Role | Version pin | License |
| --- | --- | --- | --- |
| https://docs.imperial.trade/trading/markets | categories, example symbols, TradFi behaviour | none shown on page; retrieval time is the pin | not shown on page: unknown |
| https://docs.imperial.trade/trading/prices | fill / mark / verification prices | none shown; retrieval time | unknown |
| https://docs.imperial.trade/legal/glossary | defined terms, units | none shown; retrieval time | unknown |
| https://docs.imperial.trade/developers/api | documented public interfaces | none shown; retrieval time | unknown |
| https://docs.imperial.trade/llms.txt | page index, searched for a pairs page | none shown; retrieval time | unknown |
| `../SOURCES.md` (IMP-01, this repo) | prior fetch pins of 2026-12-26: markets.md `d6c53dc2…`, prices.md `c783ae2a…`, llms.txt `05cdb56e…` (full hashes in `catalog.json`) | repository file | repository license covers this pack, not the external docs |

Markdown versions exist by appending `.md` to page URLs (stated on each
page). Short factual paraphrases are used; no documentation text is
reproduced beyond brief terms.

Content hashes (SHA-256 of the markdown version of each source above,
captured 2026-12-28T20:49–20:52Z from current authorized public docs
reads; hashes only, no documentation text copied; full values also in
`catalog.json` as `content_sha256`):

| Markdown source | SHA-256 |
| --- | --- |
| https://docs.imperial.trade/trading/markets.md | `d6c53dc2d4f8ca5c6d41b4f382323f5e436397e6d500d163be7daa3d1bad2392` |
| https://docs.imperial.trade/trading/prices.md | `c783ae2a69f5b832b7a05f072cf5a4471605e161f3e1b54db20d8d5d4950dbd1` |
| https://docs.imperial.trade/legal/glossary.md | `9c7a330d7a055c346f99a4129443584b75006a3c76763d14a6f6a958a4d0ca7e` |
| https://docs.imperial.trade/developers/api.md | `d933b8ed1a43867f10f15297723f8f1b011430c1733e09090f4c569243b9ba77` |
| https://docs.imperial.trade/llms.txt | `05cdb56e82c5f7fd9ab8ea3bc4ec641ad76c9acdf81db9dec38c7803c6e7e996` |

The markets, prices and index hashes match the prior IMP-01 pins above.
These hashes pin the documentation read; they do not verify current
live availability or complete documentation coverage, which remain
explicit unknowns below.

## Findings

1. **Markets are perpetuals.** The markets page says Imperial lists 200+
   perpetual markets; the glossary defines a perpetual as a contract with
   no expiry giving price exposure to an underlying asset. The live list
   changes without an app release; the current list with each market's
   leverage is on the trade screen and at `GET /api/v1/armada/markets`.
   That endpoint was **not** called, so live availability, leverage, tick,
   lot and margin tiers of any individual symbol are **unknown** here.
2. **Documented categories and examples** (examples only, not a live
   list): Crypto (BTC, ETH, SOL, HYPE, XRP, BNB, DOGE, SUI, ZEC, 1000BONK,
   WIF, PENGU, FARTCOIN), US equities and indices (AAPL, NVDA, TSLA, COIN,
   MSTR, HOOD, GOOGL, META, SPY, QQQ, US500, US100), Commodities (XAU, XAG,
   WTI, BRENTOIL, NATGAS, XCU, XPT, XPD), FX (EURUSD, GBPUSD, USDJPY,
   AUDUSD, USDCAD, USDCHF, USDKRW), Rates (US10Y), Pre-IPO (SPCX).
3. **No native pair product is defined in the sources read.** The
   markets, prices, glossary and API pages define no pair record, no
   base/quote semantics and no pair availability; the glossary has no
   "pair" term and the documentation index lists no pairs page. FX
   six-letter labels are listed as FX perpetual markets; the sources read
   do not define a base/quote decomposition, quotation convention, pip or
   tick for them, so those are **unknown** — the label alone is not a
   pair-product definition. Two documented underlying markets do not
   imply a documented pair product between them.
4. **TradFi labels.** Equity, commodity, FX and pre-IPO perpetuals give
   price exposure only — not shares or tokenized assets, no ownership,
   voting or dividend rights. They trade around the clock; when the
   underlying is closed, new market orders are refused ("market
   closed"), triggered orders stay armed and retry, open positions keep
   accruing funding and can still be liquidated against the mark price,
   and prices can gap on reopen. A market can also be halted briefly.
5. **Three prices.** Fill price (volume-weighted execution price; entry,
   exit, settlement), mark price (fair price of the perpetual; unrealized
   PnL, liquidation, TP/SL and other triggers, limit-order band),
   verification price (independent Pyth oracle; only decides whether
   profit can be withdrawn immediately; never refuses or changes a trade).
6. **Units.** Notional is position/order size in USD (fees and funding
   are calculated on it); 1 bp = 0.01%; leverage is position size divided
   by collateral, written as a multiple; collateral is USDC on Solana.
   Integer wire scales for price/size are **unknown** — not published in
   the sources read (also recorded unknown in `../SOURCES.md`).

## Unknowns (explicit)

Native pair definition; pair availability for any two underlyings;
base/quote decomposition and quotation convention of FX labels; live
availability/leverage/tick/lot/margin tiers per symbol; integer wire
scales; documentation version identifiers and license; whether pages
beyond the five read define pairs (the index read lists no pairs page;
other pages were not catalogued).

## Files and replay

| File | What it is |
| --- | --- |
| `catalog.json` | machine-readable catalog: sources, categories, pair finding, prices, units, unknowns |
| `fixtures.json` | original local synthetic fixtures (fictional AAA/BBB/CCC underlyings) |
| `check_catalog.py` | offline checker: catalog consistency + fixture replay |
| `results.json` | recorded checker output |
| `SHA256SUMS` | SHA-256 of the files above |

```sh
python3 research/imperial-crust/pairs-metadata/check_catalog.py
cd research/imperial-crust/pairs-metadata && sha256sum -c SHA256SUMS
```

Fixture rule: a pair product counts as confirmed only if a source defines
one. None does, so every synthetic pair query — two documented
underlyings, an FX label split into two halves, a market against itself,
undocumented underlyings — yields **0 confirmed pair products** and
**unknown** pair availability. A documented category example likewise
keeps **unknown-live** availability.

## Disclosure

AI-assisted (Ben, an AI assistant) research, drafting and checking,
disclosed here and in the pull request. Commit carries a DCO
Signed-off-by. Independent review by the maintainer is the acceptance
gate; nothing here claims live availability or Imperial affiliation.
