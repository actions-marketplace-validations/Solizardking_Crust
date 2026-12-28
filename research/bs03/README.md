# BS-03 · Matched local weight-summary benchmark methodology

[Issue #951](https://github.com/Solizardking/Crust/issues/951) asks for a
comparable, benign, offline weight-summary workload: original fictional
inputs, an independent reference, exact matching outcomes, binary size
and local CU where supported, pinned compiler/runtime, and raw results.
This package is that workload and the method for timing it honestly. It
is independent educational research, inspired by the public Epoch
Stakes documentation and Crust M0 (#948) named in the issue, with no
affiliation or upstream endorsement and no upstream code copied.

## The workload

State after each fictional weight is
`(capped_total, count, max_weight, over)`: the total saturates at a
limit, and `over` counts steps whose weight would have taken the
uncapped total past that limit. Three variants run identical inputs
under identical step semantics:

- `reference` — an independent plain-Python implementation;
- `crust-interp` — `weight_summary.crust` through the repository
  interpreter, one checked function call per state component per step;
- `crust-generated-python` — the same Crust module through the
  repository Python code generator.

The full per-step trace must match exactly before any timing is
reported. Per-step checking is the methodological point: `[2, 5, 13]`
and `[13, 5, 2]` at limit 20 reach the same final state `(20, 3, 13, 0)`
through different traces, so a final-only check would accept a swapped
input order. `verify_trace` rejects it, and the tests and receipt prove
that, plus an uncapped-total variant and a double replay, are rejected.

Fictional inputs are deterministic: a small LCG (seed 951) producing
weights 0..999, at sizes 0, 1, 10, 100, 1000, and 10000, with limit
`max(20, 250 * size)`. Mean weight is about 500, so larger workloads
saturate part-way through on purpose; the capped and over-limit paths
are exercised, not just the easy path.

## Reproduce offline

From the repository root, Python 3.10+ and the standard library only.
No downloads, accounts, credentials, RPC, or network.

    python3 -m compiler check research/bs03/weight_summary.crust
    python3 -m unittest -v research.bs03.test_weight_summary
    python3 -m research.bs03.replay
    python3 -m research.bs03.benchmark

The replay prints the deterministic receipt in
[receipt.json](receipt.json): exact final states and SHA-256 trace
hashes for every hand case and size, all variants matching, negative
controls rejected. The benchmark prints raw timing samples as JSON;
[benchmark-results.json](benchmark-results.json) is the recorded run
summarised below.

## Pinned references

- Base commit: `5a99c93c536e4a7b5333028e1fdb71519f84ecb5`
  (upstream `main` when this branch was cut; activation comment
  https://github.com/Solizardking/Crust/issues/951#issuecomment-8156052063).
- [Blueshift Epoch Stakes README, a14dd59be23ca8c1610836f0a4c4910ffab7b1e6](https://github.com/blueshift-gg/epoch-stakes-program/blob/a14dd59be23ca8c1610836f0a4c4910ffab7b1e6/README.md)
  and [Crust M0, PR #948](https://github.com/Solizardking/Crust/pull/948)
  are context named by the issue. No code, account bytes, or weight
  model were copied from either; the summary semantics here are
  original and fictional.
- Recorded run: CPython 3.12.3, Linux x86_64
  (`Linux-7.0.0-58-generic-x86_64-with-glibc2.39`).

## Exact outcomes

All three variants matched on every hand case and size. Final states
`(capped_total, count, max_weight, over)`:

| Size | Limit | Final state |
| ---: | ---: | --- |
| 0 | 20 | — (empty trace) |
| 1 | 250 | (116, 1, 116, 0) |
| 10 | 2500 | (2500, 10, 690, 5) |
| 100 | 25000 | (25000, 100, 985, 39) |
| 1000 | 250000 | (250000, 1000, 998, 471) |
| 10000 | 2500000 | (2500000, 10000, 999, 4927) |

Trace hashes and hand-case outcomes are in `receipt.json`. The Crust
source is 964 bytes, SHA-256
`aab7f1e38281edb035c771a22a2bf8e3c6f1edf56f110c7b385fcb719858d134`.
Generated Python is 2375 bytes, SHA-256
`9f21c6e9031190ce0c3d719be766df37c7ce0157d3eedfe35c840532c5dced49`;
IR JSON (`--target ir-json`) is 12254 bytes. This is a function-module
benchmark and it uses Python backends only (the repository interpreter
and the generated-Python backend), so there is no ELF binary from this
work: binary size beyond the generated artifacts above and local CU
are **not-run**, not estimated. That is a statement about this
benchmark's scope, not about what the compiler CLI can do elsewhere.
No Solana toolchain, deployment, signing, or broadcast was used.

## Benchmark method and recorded raw results

Setup is measured separately and kept out of the timed samples:
fixture generation 2,738,412 ns, Crust module load 683,424 ns, and
execution of the already-generated Python source 1,129,492 ns in the
recorded run (the generated source is produced at import time, so
that figure measures executing it to build the backend, not
generating it). Timing groups are sequential, not interleaved: for
each size the variants are timed one after another in the order
reference, crust-generated-python, crust-interp, so slow drift in
machine load across a size group is not cancelled out. Each sample
runs the whole workload enough times to cover roughly 20,000 steps
(at least one full run), after 3 warmups, with 9 timed samples per
variant and size. Raw sample nanoseconds for every cell are in
`benchmark-results.json`; medians below are derived from those raw
samples. Size 0 is per empty run, not per step.

Median nanoseconds per step, recorded run:

| Size | reference | crust-generated-python | crust-interp |
| ---: | ---: | ---: | ---: |
| 0 | 274.0 | 275.8 | 276.4 |
| 1 | 1498.0 | 2237.7 | 33025.4 |
| 10 | 1175.9 | 1997.1 | 33136.5 |
| 100 | 1155.2 | 1921.3 | 33727.0 |
| 1000 | 1200.1 | 2001.9 | 34044.0 |
| 10000 | 1241.4 | 2017.3 | 34494.8 |

Reading these honestly: the interpreter variant pays four interpreter
calls per step, so its per-step cost mostly measures interpreter call
overhead, not the summary arithmetic. The generated-Python variant
pays four Python function calls per step against the reference's
inlined loop. The comparison is matched in inputs, semantics, and
exact outcomes; it is not matched in call structure, and that
difference is part of what the numbers show.

## Limitations

- This is a local microbenchmark of a fictional workload. It is not a
  full live epoch update, not on-chain compute units, and must not be
  compared to either. No live targets, accounts, RPC, publishing,
  deployment, funds, signing, or broadcasts.
- Timings are one machine, one run, CPython 3.12.3 on Linux x86_64.
  Raw samples are included so the spread is visible; medians from
  another machine will differ and that is expected.
- Exact matching covers the stated sizes, hand cases, and negative
  controls. It does not prove the Crust module correct for all inputs,
  and the host validates `0 <= weight <= limit` before driving steps;
  out-of-domain inputs trap in Crust and raise in the reference.
- Local CU and ELF size are not-run for the reason stated above, not
  approximated from Python timings.

## AI disclosure

Muse (AI assistant) drafted and built this package for
@tabitha45567-lgtm, including the Crust module, fixtures, tests,
benchmark, and this README, and disclosed AI use in the activation
request and confirmation. Human maintainer review is requested; no
separate human review is claimed.
