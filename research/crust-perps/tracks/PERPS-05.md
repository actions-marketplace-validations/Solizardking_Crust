# PERPS-05 — Independent review

**Status: funded in `bounties/ledger.json` — 0.25 SOL. Open for activation.**

**Budget:** 0.25 SOL owner-approved commitment. Unpaid and not escrowed.

## Goal

Independently rerun the offline Crust Perps checks from a clean checkout,
compare receipts with the published hashes, and report disagreements, limits,
and any label mix-up between source, model and artifact.

## Starting files

- [`README.md`](../README.md)
- [`check.sh`](../check.sh)
- [`evidence/index.html`](../evidence/index.html)

## Acceptance criteria

- [ ] Reviewer did not author the implementation under review.
- [ ] `sh research/crust-perps/check.sh` is rerun; passed, failed and not-run items are listed.
- [ ] Positive replay, negative replay, parity and bench smoke are each reported.
- [ ] The static evidence page is inspected and confirmed to label everything synthetic/offline.
- [ ] The review states what the receipts do not show: live router, quote validity, custody, returns, deployed-code proof.
- [ ] No security challenge or exploit replay is added.
- [ ] Commands, versions, hashes, DCO and AI disclosure.

## Replay

```sh
sh research/crust-perps/check.sh
```

## Out of scope

Activating slots, signing, broadcast, deployment, trade placement, and
target-specific vulnerability research.

## Claims

Claims go only through
https://crust.trade/claim and https://bounty.crust.trade under the original
terms. No DMs. One active slot per account. Wait for explicit activation.
