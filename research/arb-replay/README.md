# Crust Arb — offline replay research

This is a synthetic research foundation, not a live arbitrage bot or Solana shred decoder. It uses a fictional 17-byte record format and no networks, accounts, transaction generation, routes, tips, signing or order execution. Do not compare this to real transaction decoding.

## Local baseline

Run from repository root:

```sh
python3 research/arb-replay/bench.py
PYTHONPATH=.:sdk/crust-native python3 research/arb-replay/check_crust.py
```

Observed on x86-64, Python 3.12.16, five timed repeats including the per-record reference comparison:

- 1,100,000 fictional records in 1,100 batches per repeat, zero mismatches; truncated record refused.
- Median 294.589 ms, approximately 3.73M fictional records/s.
- 120/120 synthetic predicate cases agreed with the independent Python reference via the Crust sandbox. The predicate is not the decoder and this timing is Python host code, not native Crust performance.
- Corpus SHA-256: `74370cbc1e84fbc5b39b2b856ca4546255b6726b5a7773ecb46bcc1181053653`
- SDK sandbox local checkout hashes: __init__.py 510b9eed63c228bf7dfb4de300f94d285edadb50b3563c7b25e3ba78576c9578; compile.py 7d3ee8ed4c9f942f8984edc4b18a9b8f378485d5d8a088d6a360d4e8dcad537b. Full checkout pin and independent reproduction remain outstanding.

## Reference targets, supplied by project owner; not independently verified

The comparison report refers to a live mainnet system: approximately 14 ms median / 29 ms p90 arrival lead over gRPC, first on 5,700+ matched pool changes, route search 116 µs median, transaction construction 107 µs median and 1.1M transactions with zero failed batches. These are different workloads and cannot be claimed as beaten by this synthetic baseline.

## Research roadmap

1. Standardize replay dataset manifests and timestamp/latency measurement methodology. Use synthetic or rights-cleared historical, non-live examples only, compare like-for-like.
2. Study documented transaction format support and venue data schemas (PumpSwap, Meteora DLMM, Orca, Raydium). Record provenance and coverage; no live shred interception or capture, no operational account addresses or execution paths.
3. Build read-only aggregate historical data-quality and quote consistency reporting, with no actionable route recommendations.
4. Measure parser throughput, memory and deterministic report generation using identical synthetic fixtures across implementations. Publish raw receipts, hardware and compiler pins, and have an independent reviewer replay each measurement.

No claims of live speed, profit, full protocol support or deployed correctness are made.
