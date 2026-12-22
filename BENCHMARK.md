# Crust benchmarks

What Crust measures, the latest numbers, and the loop that keeps measuring them.

Every number here is local compute: LiteSVM on synthetic accounts, or a CPU
timing. None is a live-network cost, a leaderboard result or a formal proof.

<p align="center">
  <img src="marketing/crust-headline.png" alt="110.41 mean compute units for Crust against 139.86 for Rootbit 3.5 on 140,000 accepted inputs. Rootbit is lower on five operations and has the smaller program." width="100%">
</p>

All cards are in the [graphics gallery](benchmarks/graphics/README.md). The newest
loop results are live at [benchmarks.crust.trade](https://benchmarks.crust.trade).

## Sub-100 CU challenge

[Challenge rules and submission instructions](benchmarks/SUB-100-CHALLENGE.md): beat the frozen Finance or Draft AMM local workload, with identical inputs and correctness. No prize is announced. This is separate from the Rootbit head-to-head corpus.

## Latest runs

### Loop: one million fresh transactions

Run on 22 December 2026 against `main` at `53841ba`, seed 20261222, eight shards.
[Receipt](benchmarks/loop/latest-million.json).

| Program | Transactions | Wrong results | Mean CU | Max CU |
| --- | ---: | ---: | ---: | ---: |
| Draft AMM, random pools from 500K to 5T a side | 500,000 | 0 | 95.89 | 187 |
| Finance, all 14 operations | 500,000 | 0 | 92.96 | 589 |

Inputs include rejections, which must fail and leave the account unchanged. Mean
and maximum cover accepted transactions. On the previous run, before the finance
change, that program averaged 131.32 CU with a maximum of 875.
These means use different inputs from the head-to-head tables below, so do not
compare them with those rows.

### Head to head

| Workload | Crust | Compared with | Cases | Receipt |
| --- | ---: | ---: | ---: | --- |
| Draft AMM, mean CU | **109.09** | Rootbit 142.54, Rattle 235.24 | 802 swaps | [same-VM replay](native/receipts/draft-amm-same-vm.json) |
| Draft AMM, ELF bytes | 4,744 | **Rootbit 2,392**, Rattle 6,904 | | same |
| Finance, mean CU | **110.41** | Rootbit 3.5 139.86 | 140,000 | [rematch](native/receipts/finance-full-14-op-rematch.json) |
| Finance, ELF bytes | 9,952 | **Rootbit 3.5 8,392** | | [scope](https://github.com/SrMessiSOL/rootbit/blob/ec5fd4d5fce63b28d5b73841d6b2885266edd277/compare/RANGE35.md) |
| Finance, mean CU, older rival | **110.40** | Rootbit v2.5.0 237.24 | 140,000 | [full corpus](native/receipts/finance-full-14-op.json) |
| Finance, ELF bytes, older rival | **9,952** | Rootbit v2.5.0 10,248 | | same |
| CTC1 transfer, CU | **95** | Pinocchio 0.10.2 127 | 147 | [method](benchmarks/ctc1-pinocchio/README.md) |
| 64 × 64 × 64 matrix product, bit-exact | 12.10 µs | **NumPy 7.93 µs** | 18 rounds | [ML receipt](ml/receipts/boros-comparison.json) |

Bold marks the better result. Crust is behind on three rows: program size
against Rootbit on both the finance suite and the AMM, and the exact 64³ product
against NumPy.

### All 14 finance operations

**Crust has the lower mean on this suite: 110.41 CU against 139.86 for
Rootbit 3.5**, its best published build (`--range-opt --compact-errors`). Rootbit
is still lower on five operations, by 0.2 to 1.5 CU, and its binary is smaller.

| # | Operation | Crust | Rootbit 3.5 | Rootbit v2.5.0 | Crust vs 3.5: lower / equal / higher |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | Wallet | **56.13** | 56.43 | 112.27 | 2,927 / 7,073 / 0 |
| 2 | Claim | **118.04** | 119.19 | 233.63 | 5,000 / 0 / 5,000 |
| 3 | Swap (input fee) | **176.66** | 200.52 | 416.42 | 10,000 / 0 / 0 |
| 4 | Swap (output fee) | **172.69** | 202.42 | 418.77 | 10,000 / 0 / 0 |
| 5 | Add Liquidity | **273.95** | 361.06 | 471.80 | 9,799 / 14 / 187 |
| 6 | Remove Liquidity | **156.79** | 190.25 | 251.88 | 10,000 / 0 / 0 |
| 7 | Pump Curve | **94.35** | 308.99 | 465.69 | 10,000 / 0 / 0 |
| 8 | Fee Schedule | **125.14** | 152.15 | 468.68 | 10,000 / 0 / 0 |
| 9 | Vesting | 52.44 | **51.25** | 68.01 | 0 / 2,851 / 7,149 |
| 10 | Vault Coverage | 50.00 | 50.00 | 53.00 | 0 / 10,000 / 0 |
| 11 | Rent Transition | 60.65 | **59.75** | 73.72 | 0 / 7,928 / 2,072 |
| 12 | Compute Budget | 66.46 | **66.22** | 95.21 | 2,541 / 2,535 / 4,924 |
| 13 | Priority Cost | 88.00 | **87.00** | 120.50 | 0 / 0 / 10,000 |
| 14 | Block Fit | 54.41 | **52.86** | 71.85 | 0 / 0 / 10,000 |
| | **All 14** | **110.41** | 139.86 | 237.24 | 70,267 / 30,401 / 39,332 |

- **Same inputs, same VM.** Both binaries and Rootbit's own runner were
  hash-frozen first. Seed 10443294274603112228 was drawn afterwards and gives 10,000
  accepted inputs per operation. All output words matched.
- **Known seeds agree:** 110.48 against 139.96 on seed 350035, and 110.45 against
  139.89 on seed 350037.
- **Rejections are separate:** 28,000 rejected inputs average 45.79 CU against
  54.89. Both programs refused every one and changed no account.
- We ran both sides. Rootbit has not reviewed or endorsed this result.
- The v2.5.0 column uses an earlier corpus with different inputs. Crust's mean
  there is 110.40.
- These are arithmetic workloads. They exclude signatures, token transfers and CPIs.

Crust ELF SHA-256: `ebf25f9b…36b7`. [Receipt](native/receipts/finance-full-14-op-rematch.json).

### What got faster

**Finance program.** One compiler change, measured on the same 140,000 inputs (seed
350035). The mean fell from 154.55 to 110.48 CU and the program from
10,184 to 9,952 B. The other six operations did not change.
[Receipt](native/receipts/finance-full-14-op-progress.json).

| Operation | Before | Now | Lower by |
| --- | ---: | ---: | ---: |
| Wallet | 57.14 | **56.14** | 2% |
| Claim | 142.21 | **118.01** | 17% |
| Swap (input fee) | 218.72 | **176.68** | 19% |
| Swap (output fee) | 214.29 | **172.68** | 19% |
| Add Liquidity | 371.39 | **272.76** | 27% |
| Remove Liquidity | 206.16 | **156.66** | 24% |
| Pump Curve | 396.90 | **94.69** | 76% |
| Fee Schedule | 184.91 | **127.11** | 31% |

**Common calculations written in Crust.** Arithmetic only, with no account checks,
token movement or CPI. [Receipt](native/receipts/wide-expr-bench.json).

| Calculation | Before, everyday | Now, everyday | Before, very large | Now, very large |
| --- | ---: | ---: | ---: | ---: |
| Payment fee in bps | 80 | **39** | 93 | 89 |
| Launchpad fee split | 138 | **44** | 164 | 144 |
| Swap output | 73 | **37** | 139 | 139 |
| Royalty and marketplace fee | 144 | **50** | 170 | 150 |
| Payment channel balance | 38 | **30** | 38 | 30 |
| Pro-rata stake share | 70 | **34** | 133 | 133 |
| Stock split or dividend | 78 | **36** | 91 | 86 |

**Vault payout.** Building the vault address into the program cuts a payout from
4,307 to 1,220 CU, token call included. It then works only at that address.
[Method](native/CTC1-VAULT.md#compute-units).

### Checked on the compiled bytes

Z3 looked for an input where the compiled program and its specification disagree,
on every path, and found none. Each result covers the named instruction under
stated assumptions, not deployment or the compiler.

| Program | Paths | Bytes | Receipt |
| --- | ---: | ---: | --- |
| x402 escrow release | 59 | 6,776 | [x402-release](native/receipts/x402-release.json) |
| Raydium exact-in quote | 293 | 2,576 | [raydium-exact-in](native/receipts/raydium-exact-in.json) |
| Token-2022 payout check | 86 | 2,136 | [token-2022-payout](native/receipts/token-2022-payout.json) |
| Finance: vault coverage, block fit, unknown opcodes | 18 | 9,952 | [finance-proofs](verify/receipts/finance-proofs.json) |

Crust-C separately proves a constant-product quote and a capped debit in its C
model, and refutes three wrong versions. See [Crust-C](docs/crust-c.md).

### Swaps, routes and perps

<img src="marketing/crust-trading.png" alt="Compute and size of nine trading programs, from 44 to 343 compute units" width="100%">

Nine programs that check a trade. They do the arithmetic only: they read no pool,
move no token and place no order. Lean proves what each source means, and Z3 found
no input where the compiled bytes differ from it. The 128-bit division they share
was tested, not proved.

| Program | Mean CU | Bytes | Compared with |
| --- | ---: | ---: | --- |
| Meteora DLMM, sell X | 290 | 2,464 | Meteora's client, 20,519 swaps for both quotes |
| Meteora DLMM, sell Y | 188 | 2,160 | same |
| Round trip, Raydium then Meteora | 343 | 3,056 | Big integers, 17,381 cases |
| Settlement after any swap | 44 | 488 | Big integers, 57,096 cases |
| Phoenix margin | 63 | 1,824 | Phoenix's Rise code, 4,324 cases |
| Phoenix open | 75 | 1,928 | Rise, 13,740 cases |
| Phoenix health | 85 | 2,040 | Rise, 16,425 cases |
| Phoenix bid | 105 | 2,232 | Rise, 6,916 cases |
| Phoenix leverage between tiers | 58 | 1,768 | Rise, 4,126 cases, 4 one step lower in Rise |

No quote or margin differed from the original code. Two differences are known:
Crust refuses some swaps that empty a Meteora bin exactly, and Rise's floating
point is sometimes one step stricter on leverage. No on-chain program was run.
The benchmark loop now replays 2,000 fixed cases for each of the nine.
[Swap routes](docs/swap-route.md), [Phoenix margin](docs/rise-margin.md).

### What the loop has caught

| Target | Before | Now | What happened |
| --- | ---: | ---: | --- |
| `sbpf-ctc1-vault` | 2,216 B | 1,600 B | [#143](https://github.com/Solizardking/Crust/pull/143) builds the vault address in. The baseline now refuses anything larger. |

The search first suggested 2,112 bytes. The compiler change went further. On the
new program the search finds 8 more bytes, 1,592 B, with the same results and CU
on all 7 replay cases. That is a lead, not a shipped change.

## The loop

[`benchmark-loop.yml`](.github/workflows/benchmark-loop.yml) runs every six
hours, on relevant pushes to `main` and pull requests, and on demand.

1. **Plan** sizes the load and the number of parallel jobs.
2. **Load** replays fresh seeded transactions and checks each result against a
   Python reference.
3. **Search** compiles all 24 targets, then feeds each ELF back through the
   optimizer until its bytes stop changing. A changed ELF is replayed before it
   is reported.
4. **Gate** compares the run with [`baseline.json`](benchmarks/loop/baseline.json).

The gate fails on any wrong result, a larger ELF, a higher mean or maximum CU on
the fixed lanes, or a missing shard. Compile time is reported but never fails a
run, because shared runners are noisy.

### How it scales

| Workflow run number | Transactions | Parallel jobs |
| ---: | ---: | ---: |
| 1 | 100,000 | 1 |
| 5 | 500,000 | 4 |
| 10 | 1,000,000 | 8 |
| 20 and later | 2,000,000 | 16 |

Pull requests always use 50,000. The seed is the run ID, so each run tests new
inputs. The limits are constants at the top of
[`native/bench_loop.py`](native/bench_loop.py).

This scales the test load. It does not change how many transactions Solana can
process: that depends on the network and on which accounts transactions lock.

### How Crust gets smaller and faster

The baseline works as a ratchet:

1. The search reports a candidate, or someone improves the compiler.
2. A person reviews the change and opens a pull request.
3. `python -m native.bench_loop update` lowers the baseline in that same request.
4. From then on, the gate refuses anything larger or slower.

The workflow never changes code, merges, deploys or signs, and it cannot invent
new optimizations: it only finds what the optimizer knows. Its one write is the
[`benchmark-data`](https://github.com/Solizardking/Crust/tree/benchmark-data)
branch, which holds the results of runs on `main`, failures included.
An accepted regression also needs an `update`, so it shows up in review.

## Run it yourself

```sh
python -m pip install --only-binary=:all: -r native/requirements-replay.txt
mkdir -p /tmp/loop
python -m native.bench_loop load --transactions 100000 --shards 1 --index 0 --seed 1 > /tmp/loop/load.json
python -m native.bench_loop search > /tmp/loop/search.json
python -m native.bench_loop gate --results /tmp/loop --transactions 100000
```

## Limits

- Replay is sampling. Zero wrong results means none on the inputs tried.
- A candidate that passes replay can still be wrong on other inputs. The
  optimizer had such bugs until
  [#140](https://github.com/Solizardking/Crust/pull/140), so review every
  candidate.
- Ten of the 24 targets have no replay in the loop. Their candidates are marked `untested`.
- GitHub pauses scheduled workflows after 60 days without repository activity.

More recipes: [`benchmarks/`](benchmarks/README.md) and
[`native/BENCHMARK.md`](native/BENCHMARK.md).
