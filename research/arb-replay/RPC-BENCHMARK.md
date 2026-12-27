# Read-only mainnet RPC service benchmark

Run `python3 research/arb-replay/rpc_latency.py` locally using Python 3.10+. The script prompts privately for your Helius API key if the `HELIUS_API_KEY` environment variable is absent. No key, credentialed URL, slot number, account, pool or transaction payload is printed. Do not commit credentials. The script performs 20 sequential finalized `getSlot` calls per provider, alternating order, with one-second pacing and eight-second timeout. It reports aggregate round-trip median and p90 and counts failures separately. These calls may consume RPC credits; check your plan first. No signing, broadcasting or transaction construction.

Refs: [Helius RPC documentation](https://www.helius.dev/docs/getting-data) and [Solana getSlot](https://solana.com/docs/rpc/http/getslot). The benchmark uses HTTP and finalized commitment, not pre-execution data, shreds, gRPC delivery lead, route search, or transaction-building latency. No head-to-head claim against the supplied arbitrage scanner can be made from these results.

Record date, approximate region, Python and network type separately without credentials. A live run has not been performed by the maintainer in this change.
