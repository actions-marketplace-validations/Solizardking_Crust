# Draft collaboration note to Imperial

**Status: draft only. Do not send or post without owner review and approval.**

Hello,

This is an independent research note from the Crust project. It is not a partnership proposal filing, and it does not claim affiliation with Imperial.

On 2026-12-26 we read the public Imperial documentation at `https://docs.imperial.trade/`, including `llms.txt` and `developers/api.md`. Those pages describe Imperial as a Solana perpetuals exchange, document a 1 bp trading fee, continuous funding with the worked example `$20,000 × 0.001% × 24 = $4.80`, and name public data routes such as `GET /api/v1/armada/markets`, `/armada/quote`, and `/armada/halt`.  <!-- pragma: allowlist secret -->

We built a local, paper-only Crust showcase that:

- catalogues those public documentation statements, including guessed `/trade/*.md` paths that currently return not-found bodies;
- normalizes **fictional** market records with checked integer units;
- displays fictional fee and funding amounts that reproduce the two public worked examples above;
- exposes only read-only schema and evidence lookup.

We did not call live Imperial trading or market-data APIs, did not use accounts or keys, and did not copy Imperial source.

If a documentation example or fixture schema review would be useful, we would welcome maintainer comments. Until then this note remains unpublished.

Thank you,
Crust research (draft)
