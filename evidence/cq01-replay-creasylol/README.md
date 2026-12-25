# CQ-01 independent replay — creasylol

Pinned candidate PR #510 commit `b233e305c740136b74ad36099b3623b82bfd4968`.
AI assistance disclosed: prepared with Muse agent; all commands/results below were run locally and raw JSON is included.

## Host/tools
Linux x86_64, Intel Xeon Platinum 8321HC @1.40GHz, 4 cores, 7.8 GiB RAM, Python 3.12.3, jq 1.7, Zig 0.15.2 pinned binary SHA-256 `2858dc89dbbfdd08cceda1b841e7fd0a793a1a67b49f150bc3d0d1de44ed7f51`. Bazel not used: pinned native build path is `research/crust-query/native/build.py` using Zig ThinLTO/musl; no Bazel invocation in that path. Compiler is Zig cc/c++.

## Build
`python3 research/crust-query/native/build.py --zig /path/to/zig-0.15.2 --out cq`
Result in `build.json`: 45.75s clean-cache build, binary 20,912 bytes, SHA-256 `9cd13e5fd5b66e9d3062dd7b638f26b3aa05e197e2af87139bb1858f880f2f90`.

## Correctness
`python3 research/crust-query/native/test_native.py cq --jq /usr/bin/jq`
Exact reproduction: 2,918 accepted + 3,187 refused = 6,105; jq agreed 318/318 accepted-domain documents. See `correctness.json`.
Fresh seeded/boundary run (`run_evidence.py`, seed 20261226): 506 cases, 504 accepted, 2 refused (sum/value at/above 2^53), jq agreed 504/504, zero disagreements. Semantics: flat nonnegative integers, each and sum <2^53, empty=null. See `fresh.json`.

## Benchmark
25 shuffled paired rounds, same fixture file/process boundary, warmup unrecorded, no discarded trials. Raw CPU/wall/peak RSS samples in `benchmark.json`.
- 100,000 ints: CQ median CPU 1.986ms, jq 78.563ms.
- 1,000,000 ints: CQ median CPU 14.444ms, jq 766.206ms.
Fixture hashes/expected sums in `benchmark.json`. Slower absolute times than reported candidate medians (1.38/10.49ms CQ; 52.20/508.35ms jq), consistent with slower/shared host; ordering preserved. Specialized one-query lane vs general jq; no general replacement claim.

## Limitations
One shared VM, generated inputs, finite tests, no formal verification, optional engines not run.
