# Synthetic parser measurement

Run `python3 research/arb-replay/measure.py` in the repository. The host Python decoder reads fictional fixed-width records, not Solana transactions. All 1.1M records are checked against the deterministic reference before timing. No live networks or financial actions are involved.

Observed x86-64, Python 3.12.16, seven repeats of 1,100 batches of 1,000 records:

- Median batch decoding: 46.219 µs; p90: 93.851 µs.
- Median whole loop: 72.708855 ms, including invocation and batch length check but not reference verification or fixture creation.
- Traced Python heap allocation peak during a separate decoder pass: 128,288 bytes (excludes prebuilt input, process RSS, and reference allocation).

Original 294.589 ms figure includes per-record correctness checks; it is not directly comparable to this stage-only time or to the owner's supplied live route-search benchmark. No speedup or native Crust parser claim. Independent machine replay remains pending.
