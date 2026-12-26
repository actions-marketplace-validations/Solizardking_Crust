# PERPS-01 — Record schema and provenance

**Status: funded in `bounties/ledger.json` — 0.25 SOL. Open for activation.**

**Budget:** 0.25 SOL owner-approved commitment. Unpaid and not escrowed.

## Goal

Tighten the fictional record schema so every synthetic tape, event and receipt
carries explicit provenance: schema id, source hashes, model label, and artifact
label. Keep those three labels distinct.

## Starting files

- [`schemas/event.schema.json`](../schemas/event.schema.json)
- [`schemas/replay.schema.json`](../schemas/replay.schema.json)
- [`schemas/receipt.schema.json`](../schemas/receipt.schema.json)
- [`schemas/accounting-record.schema.json`](../schemas/accounting-record.schema.json)
- [`abi/`](../abi/README.md)
- [`replay.py`](../replay.py)

## Acceptance criteria

- [ ] Every accepted tape uses `crust-perps-replay/v1`, `synthetic-offline`, and a `FICT:` market id.
- [ ] Receipts record source hashes, a model label, and an artifact hash.
- [ ] Unknown fields, wrong types, and oversized inputs are rejected with a structured failure.
- [ ] A receipt never sets `live_router`, `quote_validity`, `custody`, `returns`, or `deployed_code_proof` to true.
- [ ] Replay commands, toolchain versions, and SHA-256 values are included.
- [ ] DCO sign-off and AI disclosure are present.

## Replay

```sh
python3 research/crust-perps/replay.py
python3 research/crust-perps/replay.py --negative
python3 research/crust-perps/test_perps.py
```

## Out of scope

Live quotes, venue schemas copied from a third party, signing, broadcast,
deployment, trade placement, security challenges, and exploit replay.

## Claims

Claims go only through
https://crust.trade/claim and https://bounty.crust.trade under the original
terms. No DMs. One active slot per account. Wait for explicit activation.
