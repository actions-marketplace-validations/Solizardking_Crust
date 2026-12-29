# Read-only devnet observer

It follows finalized Solana devnet blocks, checks what a block's own data allows, and keeps a record that survives a crash. A small web page shows how it is doing.

**It is not a validator.** It holds no key, signs and sends nothing, and does not vote. It trusts one RPC server for which blocks are final and what each transaction did. The status of a Crust validator stays NO-GO.
“Health reports freshness of the last stored block, not independent verification of the chain. A verified-observation error is reported separately. The observer trusts RPC finality and does not execute transactions or participate in consensus.”

## Run it

```bash
python3 -m pip install --require-hashes -r research/observer/requirements.lock
```

```bash
python3 -m research.observer.observer --data ~/crust-observer
```

Then open <http://127.0.0.1:8080/>. `/status.json` has the same data, and `/health` answers 503 when no block was stored for two minutes. The page says "waiting" after 15 seconds; the other numbers are then from the last block. Start it with the same folder to continue where it stopped.

Or in a container, with the record in a volume:

```bash
docker build -f research/observer/Dockerfile -t crust-observer .
```

```bash
docker run --read-only --cap-drop ALL -p 127.0.0.1:8080:8080 -v crust-observer:/data crust-observer
```

The container runs as user 10001, which must be able to write to `/data`.

### Which server

Without a setting it uses the public server, `api.devnet.solana.com`. That server limits `getBlock` to less than devnet's speed of about 4.2 blocks a second, so the observer slowly falls behind. When it is 5,000 slots behind (about 20 minutes), it continues at the newest block and counts a gap.

To follow every block, put the address of your own devnet RPC endpoint in `OBSERVER_RPC_URL` and allow a higher `--rate`. The address can contain an access key, so the observer never logs or shows it.

## What it checks

| Check | How |
| --- | --- |
| The right chain | The genesis hash is devnet's. Mainnet is refused |
| Blocks follow each other | Parent slot, parent blockhash and block height all match the last stored block |
| Signatures | Every required Ed25519 signature, over the message bytes, for legacy, version 0 and version 1 transactions |
| Recent blockhash | It belongs to one of the last 150 blocks. Durable nonces are counted apart |
| No repeats | The first signature was not in the last 300 blocks |
| Lamports | Balances before and after differ by exactly the fee |

The first 151 blocks after a start or a gap are too few to judge a blockhash, so those are counted as not checked. A block that does not fit is never stored or skipped, also after a restart: the observer asks again and reports that it is not healthy. If the server never gives a block that fits, start again with a new folder. A failed transaction check is recorded as a problem, and the block is kept.

## What it does not check

- Which blocks are final. That is what the server says.
- Proof of history, leader signatures and votes.
- What a transaction did. Results and balances come from the server, and no program is run. Only their sum is compared.
- The accounts a version 0 transaction loads from a lookup table.

The transaction parser is Crust's own code. The Ed25519 check itself is done by `solders`.

## Tried on 29 December 2026

- Live devnet, public server: 1,120 blocks in a row, 13,407 transactions and 14,964 signatures, across two restarts. No problem was found, but it fell 1,116 slots behind.
- A local Agave 4.5.2 test node: 87 empty blocks in a row, no problem.
- The container, with a read-only file system and no capabilities, stopped and continued on live devnet.

`tests/test_observer.py` uses made-up blocks and a local server. It changes every byte of a transaction of each format, breaks each check above, and kills the process with `SIGKILL` twice while it writes.
