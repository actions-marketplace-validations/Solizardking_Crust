# Crust benchmark graphics

Original, unmodified images supplied for the Crust benchmark gallery. These are illustrations of specific runs, not new benchmark receipts.

## ML kernels and Boros

- [Same-machine comparison with Candle, NumPy and PyTorch](boros/same-machine-frameworks.png)
- [Two Boros poster workloads](boros/two-poster-workloads.png)
- [Ten published Boros rows](boros/ten-published-rows.png)
- [AVX2 timings normalized to the C control](boros/avx2-normalized-controls.png)
- [What the schedule checker accepts and rejects](boros/checked-before-run.png)

The Boros medians are published results at revision 8a1a3046 on an Intel Core i5-14400, not a rerun on Crust's Xeon. Five of the ten raw Crust rows use AVX-512; AVX2-only raw timings are lower on six rows. Normalization is a separate comparison, not proof of equivalent hardware. The fused matrix results in the same-machine framework graphic are tolerance-checked rather than bit-exact. Schedule checking does not formally verify the compiler or compiled binaries. The supplied ML graphics reference `ml/receipts/boros-comparison.json`, which is not included in this gallery.

## Rootbit finance

- [Official-corpus poster](rootbit/official-corpus-poster.png)
- [Compute units per operation](rootbit/per-operation.png)
- [Square social card](rootbit/social-card.png)

These graphics refer to the pinned Rootbit 2.5 corpus and do not make a claim about every seed, other Rootbit versions or other workloads. See the [finance receipt](../../native/receipts/finance-full-14-op-vs-rootbit.json) and [benchmark replay notes](../rootbit-vault-coverage/README.md).

## Draft AMM vs Rootbit 3.5

These cards are generated from the committed receipt, unlike the supplied
gallery images above.

- [One-unit boundary swaps](draft-amm/boundary-swaps.png) ([SVG](draft-amm/boundary-swaps.svg))
- [Mean CU across eight pool sizes](draft-amm/pool-sizes.png) ([SVG](draft-amm/pool-sizes.svg))

Regenerate with `python3 -m pip install pillow` and
`python3 benchmarks/graphics/draft-amm/render.py`. The renderer looks for
Inter and JetBrains Mono, then common system sans/mono fonts, and falls back
to Pillow's default font if needed. The figures
come from [`native/receipts/draft-amm-802.json`](../../native/receipts/draft-amm-802.json).
Rootbit CU is the pinned 0sumTX CSV, not a local Rootbit ELF rerun. Mean CU is
lower on all eight pool sizes; 50B, 500B and 5T still include per-swap losses.
