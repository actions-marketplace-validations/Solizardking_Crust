# The Crust Sub-100 CU Challenge

Can your compiler beat Crust on the **same local workload**, with identical results?

## Frozen targets

The December 22, 2026 [benchmark receipt](https://github.com/Solizardking/Crust/blob/36439d0c0970b554e0038dca07f54a5e9347c241/benchmarks/loop/latest-million.json) is the comparison baseline (receipt also available [on main](../benchmarks/loop/latest-million.json)). Source revision recorded by the receipt: `53841bac239198f87d99b871dfb91d84278b93d5`. The receipt is pinned separately from the source it measures.

| Track | Mean CU, accepted only | Total transactions | Accepted | Rejected | Wrong results |
|---|---:|---:|---:|---:|---:|
| Finance, all 14 operations | 92.9569 | 500,000 | 277,246 | 222,754 | 0 |
| Draft AMM | 95.8941 | 500,000 | 485,062 | 14,938 | 0 |

These are local synthetic workload measurements, not complete live Solana transactions or safety proofs. This challenge preserves the exact weighting of the benchmark loop; the equal-weight Rootbit RANGE35 rematch is a separate comparison.

The exact finance target is 25,771,917 CU over 277,246 accepted transactions; Draft AMM is 46,514,602 CU over 485,062.

## Score your program

From a checkout of this repository, with Python 3.10 or later:

```sh
pip install -r native/requirements-replay.txt
python -m native.sub100 finance your-program.so              # the frozen workload, about two minutes
python -m native.sub100 finance your-program.so --shards 1   # a quick look
python -m native.sub100 finance your-program.so --seed N     # a fresh workload
```

Use `draft-amm` for the other track. The command builds Crust, runs both programs on the same inputs in a
local LiteSVM and checks every result. It prints the hashes, counts and means that a submission needs.
Your program is one sBPF file with the finance [ABI](../native/FINANCE-FULL.md) or the
[Draft AMM](draft-amm-802/README.md) one. It can come from any compiler, or be written by hand.

## Rules

- Choose either track. Compare the corresponding arithmetic program with exactly the same ABI, arithmetic, rounding, account-state contract, inputs and LiteSVM runtime.
- Reproduce both baselines at the pinned source, seed 20261222, eight shards, one million total transactions split equally across the two tracks. Use the pinned reference generator and runtime; record exact dependencies, binary hashes and input corpus or generator digests.
- Freeze both artifact hashes before a fresh held-out run agreed with the reviewer. Use the same inputs, accepted-case weighting and oracle for both sides. No cherry-picking operations or cases.
- An entry must match every reference output and success/refusal decision and preserve state on rejection. Report accepted and rejected counts, result digest, ELF and executable-text bytes, mean and maximum CU, including all failures. Exact error precedence is only compared where specified by the shared ABI.
- To win a track, the challenger must beat the **unrounded** recorded target on its original workload and retain a lower accepted-case mean than the reproduced Crust artifact on a fresh shared seed. No win is recognized until independent review.
- No real funds, production transactions, keys, network testing or deployment required. Use authorized local synthetic benchmarks only. Do not change the harness, remove required checks or weaken correctness to improve scores.

## Submission

Open a [GitHub issue](https://github.com/Solizardking/Crust/issues/new) titled “Sub-100 CU challenge: finance” or “Sub-100 CU challenge: draft AMM”. Include:

- Compiler and source revision; reproducible build and toolchain information
- Track, baseline and candidate ELF hashes, VM version, seed and corpus digest
- Accepted/rejected counts and semantic agreement, mean/max CU and size
- A public receipt or redacted result artifact with permission to publish
- Known limits and whether independent reproduction has occurred

Do not upload executables or proprietary code without permission, credentials, wallet files or sensitive findings. Report security concerns privately via [SECURITY.md](../SECURITY.md). Review is based on evidence; submissions are not automatically accepted. The compiler and benchmarks are open source under [Apache 2.0](../LICENSING.md), so you may publish your results. [BRAND.md](../BRAND.md) covers the Crust name. **No prize or payout is promised.**

See [BENCHMARK.md](../BENCHMARK.md) and the live dashboard at https://benchmarks.crust.trade. The challenge baseline remains fixed even if the dashboard's later loop results change.
