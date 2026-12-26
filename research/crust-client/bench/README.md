# crust-client and compiler microbenchmark baseline

Status: author-measured baseline, offline, fixed synthetic fixtures only.
No network, RPC, peers, wallet, signing, deployment or real funds. This is not a
validator benchmark, and it makes no throughput claim about Solana.

## What is measured

| File | Measures |
| --- | --- |
| `bench_client.py` | deterministic transcript serialization and bounded parsing, transcript comparison, loader negative controls (wrong pin, 64 KiB overflow, non-canonical JSON, producer mismatch), an in-memory bounded SPSC hand-off **model** (pure Python, not futex IPC) that refuses an over-capacity push without evicting, prove-once vs verify-pinned-ELF replay, cold startup of `client.py replay` / `check`, peak RSS, artifact bytes |
| `bench_compiler.py` | setup (imports, source read), lex, parse, typecheck, allocation + emission, hooked attribution of `versions` / `settle` / `Order.run` / emission, full compile, optional `--cu` LiteSVM compute units per instruction with `optimize` and `network` variants, and proof wall time only when `--proof` is passed, for `piggy_bank` and the Round 3 `launchpad` |
| `baseline.json` | one recorded run of both scripts, with revision, Python / z3 / solders versions, CPU model, pins and stage status |
| `test_bench.py` | determinism of non-timing outputs across two runs, pinned ELF hashes, queue ordering and refusal without eviction, loader negative controls, `--cu` determinism, unchanged receipts, no machine paths |

Setup, compile and proof times are reported separately and never combined into
one throughput number. Hooked phase times are inclusive of nested work:
`tight.versions` includes `tight.settle`; `fast_paths` includes planning and
`emit.fast`. The typecheck and lowering figures marked `derived` are differences
of medians. `--cu` records LiteSVM units for a fixed local script; it is not a
mainnet fee claim.

`client.py check` still re-proves and replays the fixture. `replay-pinned`
compiles, checks the ELF against `receipt.json`, and replays without Z3 so the
benchmark can separate prover startup from verification and VM replay.

Workers for `./crust program --jobs N` receive the parent `Build` and check
`elf_sha256`. Compilation happens once.

## Run

From the repository root, with the hash-pinned environment from
[`../README.md`](../README.md) active (Python 3.10+, `solders==0.29.0`,
`z3-solver==5.5.0`):

```sh
./crust python research/crust-client/bench/bench_client.py --repeats 20 --cold-repeats 5
./crust python research/crust-client/bench/bench_compiler.py --repeats 10 --proof piggy_bank
./crust python research/crust-client/bench/bench_compiler.py --repeats 3 --cu --proof launchpad_round3 --proof-jobs 4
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
- Compiler timings are host wall time. `--cu` is a local LiteSVM measurement of a
  fixed script, not a universal per-instruction cost.
- The Z3 proof results are the existing checker's results, not a Lean proof.
