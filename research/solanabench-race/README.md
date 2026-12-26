# SolanaBench race — clean-room inventory and reference (Stage 0)

Status: **draft research, not reviewed.** December 26, 2026.

This folder starts a Crust entry for the 48 bounded integer workloads published as
Mycelium SolanaBench v0.1.0 (`useMycelium/mycelium-benchmarks`, tag `v0.1.0`,
commit `d02fb48c52324bcb1117da4df01ad3aaf433ea6c`). It contains an inventory, a pin
manifest, an independent exact-integer reference and a coverage matrix. It contains
**no Crust programs yet** and reports **no Crust compute-unit result**.

## Clean-room and license boundary

At the tagged checkout there is no root `LICENSE`, `COPYING` or `NOTICE`, and GitHub
reports no license. The only license file, `benchmarks/solana/Rootbit-LICENSE.txt`, is the
MIT notice of the Rootbit contributors and is cited upstream as attribution. No upstream
source, harness, runner, generated program, binary, CSV data or artwork is copied here.
The reference below was written independently from the publicly documented semantics.
Upstream is cited by repository, tag, commit and SHA-256 only. Nothing here claims an
official partnership or an upstream leaderboard submission.

## Files

| File | What it is |
| --- | --- |
| [`README.md`](README.md) | This inventory and boundary note |
| [`manifest.json`](manifest.json) | Upstream commit, release-asset SHA-256s, Rootbit/Rattlec pins, seed, corpus hashes, author-reported means |
| [`reference.py`](reference.py) | Independent exact-integer oracle for all 48 workloads, corpus generator (seed 20261221) and the 14 rejection descriptors |
| [`coverage.json`](coverage.json) | All 48 workloads with Crust status and the reason each is not yet implemented |
| [`test_stage0.py`](test_stage0.py) | Checks the corpus hash, rejection list, oracle spot values, manifest and coverage |

## Documented contract (summary)

- Standalone sBPF program, one account that must be a signer, writable and owned by the program, with 8 bytes of data.
- Instruction data is 32 bytes: four little-endian `u64` arguments `x, y, z, v`, with no discriminator.
- The `u64` result is written at data offset 0. On success the account keeps its owner, lamports and length.
- Valid domain: `x, y, z` in 1..10000 and `v` in 0..10000. Every workload checks all four arguments.
- Corpus: the same 10 hand-picked inputs followed by 9,990 inputs derived from seed 20261221, 10,000 per workload.
- 14 expected rejections per workload: 8 out-of-domain numeric inputs and 6 malformed cases (`short`, `missing`, `readonly`, `unsigned`, `wrongOwner`, `length`). Each must end in an explicit program error.
- Upstream measures on LiteSVM 1.6.4 in an isolated local VM. Published primary means, author-reported and not re-run here: Rootbit 38.8269, Rust (Anza v1.57) 44.2760, Rattlec 63.5442. The experimental LLVM Rust mean 46.3280 is a separate baseline.

## Workloads

| Group | Workloads |
| --- | --- |
| Arithmetic | sum, multiply, divide, remainder, distance, ceil_div |
| Bits | and_mask, or_mask, toggle, select_bits, update_mask, low12 |
| Ordering | minimum, maximum, cap_sum, floor_sub, above_limit, equal |
| Trading | amm_out, fee_floor, fee_ceil, after_fee, impact_bps, gross_up |
| Allocation | share_floor, share_ceil, vesting, residual, credit, interest |
| Statistics | mean3, weighted_mean, norm2, moving_average, midpoint, squared_difference |
| Risk | utilization, healthy, shortfall, haircut, coverage_bps, escrow |
| Runtime math | priority_fee, cu_headroom, fits_budget, epoch_index, slot_in_epoch, padded_bytes |

## Crust readiness found in Stage 0

- No current Crust target emits this standalone ABI. `crust program` uses Anchor-style 8-byte instruction and account discriminators (40-byte instruction data, 16-byte account data). `sbpf-wide-expr` expects 80-byte instruction data and 48-byte account data. Neither checks the signer flag.
- Crust program source has no bitwise `&`, `|` or `^` operators. `low12` can be written as `x % 4096`; the other five Bits workloads would need a new operator or a much larger arithmetic decomposition.
- Arithmetic expressions for the six Arithmetic workloads are supported by the existing program language, but only behind the ABI gap above.

## Run

```sh
python3 research/solanabench-race/reference.py
python3 research/solanabench-race/test_stage0.py
```

## Status

| Stage | Status |
| --- | --- |
| Inventory, pins, clean-room reference, coverage matrix | included |
| Reference oracle vs published expected results | checked locally, 480,000 / 480,000 valid rows agree (published CSV not committed) |
| Crust programs for the 48 workloads | not run |
| LiteSVM 1.6.4 replay | not run |
| Scoped proof (Z3 / Lean) | not run |
| Deployment | not run |

Agreement with a reference is not a proof, an audit, or a benchmark result.

## Proposed lanes

Proposed community lanes **RACE-01 to RACE-05 remain unfunded proposals** awaiting owner
approval. No bounty, commitment or assignment is created here. All inputs are fictional
integers; there are no wallets, RPC calls, transactions or funds.
