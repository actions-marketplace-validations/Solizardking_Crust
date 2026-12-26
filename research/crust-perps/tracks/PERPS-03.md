# PERPS-03 — Replay receipts

**Status: funded in `bounties/ledger.json` — 0.25 SOL. Open for activation.**

**Budget:** 0.25 SOL owner-approved commitment. Unpaid and not escrowed.

## Goal

Make fictional event replay independently repeatable: same tape, same receipt
bytes after canonical serialization, and the same structured rejection codes
for negative tapes.

## Starting files

- [`models/events.crust`](../models/events.crust)
- [`replay.py`](../replay.py)
- [`fixtures/synthetic_tape.json`](../fixtures/synthetic_tape.json)
- [`fixtures/negative_tapes.json`](../fixtures/negative_tapes.json)

## Acceptance criteria

- [ ] Sequence numbers are strictly `previous + 1`; timestamps never move backwards.
- [ ] Equal timestamps are allowed; reversed timestamps are rejected.
- [ ] Event count, timestamp and input size bounds are enforced.
- [ ] Each negative case reports `ok: false` and the expected failure code.
- [ ] Two fresh replays of the positive tape produce the same final book and source hashes.
- [ ] Receipts keep source, model and artifact labels distinct.
- [ ] Replay commands, versions, hashes, DCO and AI disclosure.

## Replay

```sh
python3 research/crust-perps/replay.py > /tmp/perps-replay-1.json
python3 research/crust-perps/replay.py > /tmp/perps-replay-2.json
diff -u /tmp/perps-replay-1.json /tmp/perps-replay-2.json
python3 research/crust-perps/replay.py --negative
```

## Out of scope

Network replay, cluster logs, signing, broadcast, and trade placement.

## Claims

Claims go only through
https://crust.trade/claim and https://bounty.crust.trade under the original
terms. No DMs. One active slot per account. Wait for explicit activation.
