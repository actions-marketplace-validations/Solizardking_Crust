# IMP-02 Synthetic market record normalization

**Status:** funded in `bounties/ledger.json`. **0.25 SOL.** Open for activation. Unpaid and not escrowed.

## Scope

Pin an original fixture schema, compile native Crust checked numeric conversions, and verify parity against an independent decimal/integer reference for stated units and missing/nullable fields.

## Acceptance criteria

- Original schema, not a copied third-party OpenAPI file.
- Numeric units stay aligned with `crust-perps-accounting-record/v1` (`usd_micro`, `usd_nano`, `fee_bps`).
- Absent, null, and present zero stay distinct.
- Crust checked conversions compile and match the independent reference on the pinned fixtures.
- Overflow and non-canonical decimals fail closed.
- Pass/fail/not-run table, commands, versions, hashes, limitations, AI disclosure, DCO.

## Out of scope

Live markets, live quotes, and unverified historical wire scales presented as current fact.

## Slot rules

One active slot per account. Prospective star/fork requirement on `Solizardking/Crust` when this lane is published. Claims only through https://crust.trade/claim. No live API calls, signing, wallets, or order execution.
