# crust-client and compiler microbenchmark baseline

Status: author-measured baseline, offline, fixed synthetic fixtures only.
No network, RPC, peers, wallet, signing, deployment or real funds. This is not a
validator benchmark, and it makes no throughput claim about Solana.

## What is measured

| File | Measures |
| --- | --- |
| `bench_client.py` | deterministic transcript serialization and bounded parsing, transcript comparison, an in-memory bounded SPSC hand-off **model** (pure Python, not futex IPC), cold startup of `client.py replay` / `check`, peak RSS, artifact bytes |
| `bench_compiler.py` | setup (imports, source read), lex, parse, typecheck, allocation + emission, full compile, and proof wall time only when `--proof` is passed, for `piggy_bank` and the Round 3 `launchpad` |
| `baseline.json` | one recorded run of both scripts, with revision, Python / z3 / solders versions, CPU model, pins and stage status |
| `test_bench.py` | determinism of non-timing outputs across two runs, pinned ELF hashes, queue ordering and bound, unchanged receipts, no machine paths |

Setup, compile and proof times are reported separately and never combined into
one throughput number. Allocation and emission are one phase because the
lowering does not expose a separate allocation boundary; the typecheck and
lowering figures marked `derived` are differences of medians.

## Run

From the repository root, with the hash-pinned environment from
[`../README.md`](../README.md) active (Python 3.10+, `solders==0.29.0`,
`z3-solver==5.5.0`):

```sh
./crust python research/crust-client/bench/bench_client.py --repeats 20 --cold-repeats 5
./crust python research/crust-client/bench/bench_compiler.py --repeats 10 --proof piggy_bank
./crust python research/crust-client/bench/bench_compiler.py --repeats 3 --proof launchpad_round3 --proof-jobs 4
./crust python research/crust-client/bench/test_bench.py
./crust python research/crust-client/client.py check
```

Timings depend on the machine and its load. Compare the
`deterministic_outputs` sections between runs and machines, not raw timings
across different hardware.

## Relation to lean-solana-client

`Solizardking/lean-solana-client` at `01de75c4e38da754983e1436c971552eda28b238`
was studied for its standalone x86-64 backend, static no-libc ELF and futex SPSC
ring. Only ideas are adapted. No code is copied, its history is untouched, and
its published IPC numbers are not reused here. crust-client P0 emits sBPF and has
no host x86-64 ELF, so the queue here is a Python model of bounded hand-off.

## Limits

- One shared Linux x86-64 machine; other workloads were running.
- Compiler timings are host wall time, not on-chain compute units.
- The Z3 proof results are the existing checker's results, not a Lean proof.
