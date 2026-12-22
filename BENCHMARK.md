# Crust benchmarks

What Crust measures, the latest numbers, and the loop that keeps measuring them.

Every number here is local compute: LiteSVM on synthetic accounts, or a CPU
timing. None is a live-network cost, a leaderboard result or a formal proof.

## Latest runs

### Loop: one million fresh transactions

Run on 21 December 2026 against `main` at `aa12136`, seed 20261221, eight shards.

| Program | Transactions | Wrong results | Mean CU | Max CU |
| --- | ---: | ---: | ---: | ---: |
| Draft AMM, random pools from 500K to 5T a side | 500,000 | 0 | 97.33 | 187 |
| Finance, all 14 operations | 500,000 | 0 | 131.32 | 875 |

Inputs include rejections, which must fail and leave the account unchanged.
These means use different inputs from the head-to-head tables below, so do not
compare them with those rows.

### Head to head

| Workload | Crust | Compared with | Cases | Receipt |
| --- | ---: | ---: | ---: | --- |
| Draft AMM, mean CU | **109.09** | Rootbit 142.54, Rattle 235.24 | 802 swaps | [same-VM replay](native/receipts/draft-amm-same-vm.json) |
| Draft AMM, ELF bytes | 4,744 | **Rootbit 2,392**, Rattle 6,904 | | same |
| Finance, mean CU, current | 154.55 | **Rootbit 3.5 139.96** | 140,000 | [Rootbit's receipt](https://github.com/SrMessiSOL/rootbit/blob/ec5fd4d5fce63b28d5b73841d6b2885266edd277/compare/rehearsal35.json) |
| Finance, ELF bytes, current | 10,184 | **Rootbit 3.5 8,392** | | [scope](https://github.com/SrMessiSOL/rootbit/blob/ec5fd4d5fce63b28d5b73841d6b2885266edd277/compare/RANGE35.md) |
| Finance, mean CU, older rival | **154.41** | Rootbit v2.5.0 237.24 | 140,000 | [full corpus](native/receipts/finance-full-14-op.json) |
| Finance, ELF bytes, older rival | **10,184** | Rootbit v2.5.0 10,248 | | same |
| CTC1 transfer, CU | **95** | Pinocchio 0.10.2 127 | 147 | [method](benchmarks/ctc1-pinocchio/README.md) |
| 64 × 64 × 64 matrix product, bit-exact | 12.10 µs | **NumPy 7.93 µs** | 18 rounds | [ML receipt](ml/receipts/boros-comparison.json) |

Bold marks the better result. Crust is behind on four rows: mean CU and program
size on the finance suite against Rootbit 3.5, AMM program size against Rootbit,
and the exact 64³ product against NumPy.

### All 14 finance operations

**Rootbit 3.5 leads this suite.** Its opt-in `--range-opt --compact-errors` build
has a lower mean CU on 13 operations and ties Vault Coverage. Crust still beats
the v2.5.0 build on every case, but that build is no longer Rootbit's best.

| # | Operation | Crust | Rootbit 3.5 | Rootbit v2.5.0 | Crust vs 3.5: lower / equal / higher |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | Wallet | 57.14 | **56.43** | 112.27 | 0 / 2,945 / 7,055 |
| 2 | Claim | 142.21 | **119.21** | 233.63 | 0 / 0 / 10,000 |
| 3 | Swap (input fee) | 218.72 | **200.64** | 416.42 | 0 / 0 / 10,000 |
| 4 | Swap (output fee) | 214.29 | **202.38** | 418.77 | 500 / 2,801 / 6,699 |
| 5 | Add Liquidity | 371.39 | **360.15** | 471.80 | 2,801 / 134 / 7,065 |
| 6 | Remove Liquidity | 206.16 | **190.35** | 251.88 | 318 / 6 / 9,676 |
| 7 | Pump Curve | 396.90 | **309.04** | 465.69 | 0 / 0 / 10,000 |
| 8 | Fee Schedule | 184.91 | **154.23** | 468.68 | 2,404 / 7 / 7,589 |
| 9 | Vesting | 52.50 | **51.31** | 68.01 | 0 / 2,812 / 7,188 |
| 10 | Vault Coverage | 50.00 | 50.00 | 53.00 | 0 / 10,000 / 0 |
| 11 | Rent Transition | 60.63 | **59.74** | 73.72 | 0 / 7,985 / 2,015 |
| 12 | Compute Budget | 66.41 | **66.16** | 95.21 | 2,511 / 2,481 / 5,008 |
| 13 | Priority Cost | 88.00 | **87.00** | 120.50 | 0 / 0 / 10,000 |
| 14 | Block Fit | 54.40 | **52.85** | 71.85 | 0 / 0 / 10,000 |
| | **All 14** | 154.55 | **139.96** | 237.24 | 8,534 / 29,171 / 102,295 |

- The Crust and Rootbit 3.5 columns are Rootbit's own measurement: seed
  350035, 10,000 accepted inputs per operation. We have not rerun it.
- It used the Crust ELF that `main` still builds, SHA-256 `b7cb6b15…e3d1`.
- The v2.5.0 column comes from our earlier corpus with different inputs. Crust's
  mean there was 154.41.
- These are arithmetic workloads. They exclude signatures, token transfers and CPIs.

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
3. **Search** compiles all 15 targets, then feeds each ELF back through the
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

The workflow has read-only access. It never pushes, merges, deploys or signs,
and it cannot invent new optimizations: it only finds what the optimizer knows.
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
- Ten targets have no replay in the loop. Their candidates are marked `untested`.
- GitHub pauses scheduled workflows after 60 days without repository activity.

More recipes: [`benchmarks/`](benchmarks/README.md) and
[`native/BENCHMARK.md`](native/BENCHMARK.md).
