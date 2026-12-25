# Crust benchmark graphics

## Native Solana

These cards are generated from committed receipts by [`render.py`](render.py). No
figure is typed in by hand, and `test_benchmark_graphics` fails if a receipt
changes and the cards do not.

| Card | Shows |
| --- | --- |
| [Headline](../../marketing/crust-headline.png) | Finance suite against Rootbit 3.5 |
| [Per operation](../../marketing/crust-per-operation.png) | All 14 operations, including the five where Rootbit leads |
| [Progress](../../marketing/crust-progress.png) | The finance program before and after one compiler change |
| [Square social card](../../marketing/crust-social.png) | The finance mean, for sharing |
| [Draft AMM](../../marketing/crust-amm.png) | Crust, Rootbit 3.5 and Rattle at eight pool sizes |
| [Everyday math](../../marketing/crust-everyday-math.png) | Seven common calculations, before and after |
| [Proofs](../../marketing/crust-proofs.png) | Programs checked on their compiled bytes |
| [What ran](../../marketing/crust-what-ran.png) | Every test, its size and its result |
| [Trading](../../marketing/crust-trading.png) | Compute and size of the nine swap, route and perp checks |
| [Same answers](../../marketing/crust-same-answers.png) | Crust beside code from Phoenix, Raydium and Meteora |
| [Trading art](../../marketing/crust-trading-art.png) | Artwork, not data. Drawn by formula in `trading_art` |
| [Benchmark loop](../../marketing/crust-loop-runs.png) | Mean compute across the runs frozen in `benchmarks/loop/recent-runs.json` |
| [Programs](../../marketing/crust-programs.png) | Every program in the newest of those runs |
| [Sub-100](../../marketing/crust-sub-100.png) | The frozen challenge targets |
| [Runs art](../../marketing/crust-runs-art.png) | One ray per run: length is load, colour is finance mean compute |
| [Launchpad, every version](../../marketing/crust-rust-launchpad.png) | One bonding curve in Crust, sBPF by hand, three Rust versions and the earlier mainnet program |
| [Beat this curve](../../marketing/crust-curve-race.png) | The round 3 race: trail length is buys per compute unit |
| [Rust examples](../../marketing/crust-rust-examples.png) | Crust beside the Solana Foundation's counter and SOL transfer |
| [Crust, meet Rust](../../marketing/crust-rust-art.png) | Artwork, not data. Drawn by formula in `rust_art` |

```bash
python3 benchmarks/graphics/render.py --images
```

To freeze newer loop runs first, save `latest.json` and `history.json` from the
`benchmark-data` branch into a folder and add `--snapshot FOLDER`. The dates on
the cards are checked, so reword them when the runs cross a day.

This needs Playwright with Chromium, Pillow and the Inter font. Keep the footer
when you share a card: it says what the number covers.

## ML kernels and Boros

Supplied images of specific runs, unmodified. They are not benchmark receipts.

- [Same-machine comparison with Candle, NumPy and PyTorch](boros/same-machine-frameworks.png)
- [Two Boros poster workloads](boros/two-poster-workloads.png)
- [Ten published Boros rows](boros/ten-published-rows.png)
- [AVX2 timings normalized to the C control](boros/avx2-normalized-controls.png)
- [What the schedule checker accepts and rejects](boros/checked-before-run.png)

The Boros medians are published results at revision 8a1a3046 on an Intel Core i5-14400, not a rerun on Crust's Xeon. Five of the ten raw Crust rows use AVX-512; AVX2-only raw timings are lower on six rows. Normalization is a separate comparison, not proof of equivalent hardware. The fused matrix results in the same-machine framework graphic are tolerance-checked rather than bit-exact. Schedule checking does not formally verify the compiler or compiled binaries. The supplied ML graphics reference `ml/receipts/boros-comparison.json`, which is not included in this gallery.
