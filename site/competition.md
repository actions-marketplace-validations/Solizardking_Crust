The current Crust full-48 local mean is 35.4691 CU. The race graphic and video show the earlier local replay, labeled 35.61 CU, which matches the earlier 35.6115 CU still listed in the PR #773 description. Those earlier labels are not the current score. Crust's SolanaBench number is a local LiteSVM 1.6.4 replay, not an independent replay. Rootbit, Anza Rust, and Rattlec are published baselines.

# Crust Competition — Round 4 + AMM Arena

**Invitation to @0sumTX and the Crust Fellowship | 26 December 2026**

Two independent tracks. One objective: faster, smaller Solana programs without sacrificing correctness. Everyone can participate. This document is an invitation and evidence checklist for offline, synthetic benchmarks only; it does not establish a new funded prize, authorize deployment, or claim production readiness. <!-- pragma: allowlist secret -->

## Track A — Bonding curve, Round 4

The existing community competition is documented on [Round 4 #465](https://github.com/Solizardking/Crust/issues/465) and [the competition page](https://crust.trade/competition). Frozen Round 3 results (accepted-call medians, local VM):

| Entry | Buy CU | Sell CU | Claim CU | Combined | ELF bytes |
|---|---:|---:|---:|---:|---:|
| Crust Round 3 | 117 | 138 | 78 | 333 | 37,608 |
| 0sumTX Round 2 | 120 | 142 | 79 | 341 | 7,240 |
| Crust Round 2 | 142 | 156 | 88 | 386 | 37,504 |
| 0sumTX Round 1 | 166 | 246 | 92 | 504 | 9,096 |

Crust Round 3's 103/103 scoped-rule result is author-reported, distinct from independent verification. Historical binaries cover different instruction counts; do not equate size with full-protocol performance.

**Round 4 target:** accepted buy median under 100 CU, combined buy + sell + claim medians under 300 CU. Standing constraint D1-a: preserve all required validation and checked arithmetic. If the target is missed, publish actual results rather than weakening protections or changing measurement rules. Use only local fictional data and the established authorized benchmark corpus; compare same workload, same VM, same measurement method. Report accepted and refused outcomes separately, and preserve the complete original evidence. No live transaction, wallets, funds or production testing. <!-- pragma: allowlist secret -->

Sources: [Round 3 release #464](https://github.com/Solizardking/Crust/pull/464), [Round 4 #465](https://github.com/Solizardking/Crust/issues/465).

## Track B — AMM Arena: open reproducibility and performance challenge

**New frozen matched run:** Crust versus Rattle, Pinocchio, native Rust and Anchor, on the same local test harness. These are the merged author-reported receipts from #674 and #743, not an independently replicated race yet. The Arena is separate from the bonding curve and results must not be combined with it.

| Lane | Mean swap CU WITH logs | Mean swap CU excluding logs | ELF size |
|---|---:|---:|---:|
| **Crust optimized** | **295.50** | **95.50** | **3,288 B** |
| Crust prior baseline | 401.84 | 201.84 | 5,424 B |
| Rattle | 511.82 | 311.82 | 7,480 B |
| Pinocchio | 743.48 | 543.48 | 12,104 B |
| Native Rust | 1,111.48 | 911.48 | 19,344 B |
| Anchor | 2,099.98 | 1,799.98 | 102,616 B |

Crust compared with Rattle in this workload: 42.3% fewer logged mean CU, 69.4% fewer non-log mean CU, 56.0% smaller ELF. Crust's own prior lane improved non-log mean CU by 52.7% and size by 39.4%. Percentages refer strictly to these measured local artifacts.

### Evidence and limitations

- Frozen runtime LiteSVM 0.18.4 with the recorded feature configuration. 105 corpus outcomes and 19 fixtures reported; seven lane receipt files reproduced byte-identically on the same machine (six lanes, two Rattle pins). Anchor differs on two ABI boundary fixtures. Only compare truly matched operations and make differences visible.
- Small virtual-pool teaching kernel, not a deployed AMM or full protocol. No actual SPL-token CPIs, funds or external venue integration. Local compute measurements are not mainnet performance and scoped proof artifacts are not a security audit.
- [Optimization PR #674](https://github.com/Solizardking/Crust/pull/674), [portable evidence PR #743](https://github.com/Solizardking/Crust/pull/743), [public independent replay request #746](https://github.com/Solizardking/Crust/issues/746), [benchmark readme](https://github.com/Solizardking/Crust/tree/main/benchmarks/amm-arena).
- Original matched receipt SHA-256: `3a38b58f27d2fa6f25ad4fca838db00b687e7ac28ba0fa9ec7b7948163249635`. Optimized ELF SHA-256: `519adb22ae86b62f2479e4402e86918ecb4a19bdeba06787de82cdd7aeeeb381`.
- Separate follow-up [#747](https://github.com/Solizardking/Crust/pull/747) remains unmerged at the time of drafting: author reports 3,152 B and unchanged 95.50/295.50 CU under a different local runtime. Treat this as a candidate, not the frozen leaderboard. Its seven Lean arithmetic lemmas are not an exact whole-program ELF proof.

### How to enter (offline evidence only)

1. Start with the frozen version and published evidence from #743. Record the exact source/artifact pins, local machine, compiler and VM version, and each artifact hash. Independent evidence reproduction is the first milestone. Use only the project-maintained authorized synthetic benchmark and ordinary benign reference arithmetic. Do not connect to live protocols, accounts, wallets or deploy anything. <!-- pragma: allowlist secret -->
2. Submit your own original equivalent standalone teaching kernel or compiler optimization and the accompanying source under a compatible license; preserve the full required checks, same semantics, same accounting, and same logging policy. Do not optimize by weakening protections, hardcoding the fixture answers or excluding unfavorable inputs. If semantics or ABI differ, declare a separate lane instead of comparing as equivalent.
3. Report matched mean CU (logged and non-log), min/max or distribution, separate initialization and refusal costs, binary bytes, corpus coverage, and all observed discrepancies. Use a documented equivalent measurement method and record runtime differences. Independent review must precede any leaderboard claim. If evidence is limited to arithmetic or a local test, label it as such.
4. Challenge targets: beat 95.50 non-log mean CU or 3,288 B on the frozen comparable workload while keeping correctness and all validations intact. A candidate that wins only one metric is a separate size or compute winner; publish tradeoffs. No prize or payment unless explicitly published under an approved funded track.
5. Submit a focused PR to Solizardking/Crust referencing #746, with original code, license, DCO, AI disclosure, pinned environment, results/receipt, reproducibility documentation and limitations. Do not include live exploit procedures, third-party vulnerability demonstrations, confidential material or credentials. Use private responsible disclosure for sensitive security findings.

## Suggested maintainer checklist

- Preserve the historical receipts; do not overwrite benchmarks with a new candidate. Require unchanged conditions for claims of a head-to-head win.
- Add independent verification status and date to every leaderboard entry. Credit 0sumTX and other contributors by their GitHub names; X tags only on opt-in.
- Keep the frontend proposal #722 separate until deployed and checked. Report evidence and source links now, not unsupported live UI claims.
- No mainnet, no signing, no transaction broadcasting or funds. Any later deployment requires its own review and explicit approval.

**Build software better, together. One Claw. One Stack. One Solana. 🦞**

## Track C — Mycelium SolanaBench: 48-workload compiler race

This is the strongest next challenge for 0sumTX after the AMM Arena. [Clean-room inventory #742](https://github.com/Solizardking/Crust/pull/742) is merged; [compiler candidate #773](https://github.com/Solizardking/Crust/pull/773) is still under review at `566109af104b81d76e9ea4697ddf41fdb96b1768`. Upstream [Mycelium v0.1.0](https://github.com/useMycelium/mycelium-benchmarks/releases/tag/v0.1.0) reports results across 48 workloads; their source lacks a root license at the recorded revision, so respect the clean-room boundary and do not copy upstream code/assets.

| Competitor | Full-48 mean CU |
|---|---:|
| Crust candidate, local replay | 35.4691 |
| Rootbit, published | 38.8269 |
| Anza Rust, published | 44.2760 |
| Rattlec, published | 63.5442 |

Crust candidate reports 480,000/480,000 valid outputs and 672/672 expected refusals, zero mismatches and two identical local runs. The later local full-48 mean is 35.4691 CU. The PR #773 description still lists the earlier 35.6115 CU. First 12 workloads average 34.5833 CU versus published Rootbit 37.75. The first 12 have scoped Z3 byte proof results, not an all-48 formal proof. Upstream published aggregate: 1.44M executions across its three languages; do not attribute that number to Crust.

**Challenge:** independent local reproduction, then attempt to lower the full-48 mean below 35 CU using original generic compiler or standalone arithmetic optimizations. Preserve the existing checks, identical corpus, accounting and behavior; no hardcoding, no disabling verification. Compare per-workload CU, ELF sizes, and full correctness coverage; publish any regressions. No overall race victory until independent comparable measurements exist. This is a benign local mathematical performance benchmark, not live network testing. <!-- pragma: allowlist secret -->

## Track D — Crust Query (CQ) vs jq engines

[PR #510](https://github.com/Solizardking/Crust/pull/510), still open; host-only JSON evaluation. Latest reported 9/38 supported race cases, not a complete race entry. Earlier native hybrid `add` result: 1.596 ms vs jq 47.651 ms on 100K integers, 12.255 ms vs jq 541.918 ms on 1M integers; 96 correctness cases passed. Later CQ uses native host Crust for the supported JSON grammar/evaluator, C++ for CLI I/O. At the 41-repeat checkpoint CQ was ahead on eight of its nine supported cases, with bjq winning wide select. Startup-only workloads may execute no Crust code. Randomized accepted results matched jq on 9,880 cases in the reported jq 1.8.2 run.

**Challenge:** expand original supported filter behavior to 38/38 using harmless local JSON fixtures; compare equivalent semantics with pinned jq engines. Only then claim an overall competition score. Report CPU, wall time, peak memory, coverage, startup versus steady-state and independent correctness outcomes. Keep each unsupported filter explicit, do not hardcode benchmarks or silently skip failures.

## Track E — Host compiler, Crust × C++ × Zig ThinLTO

[Research PR #500](https://github.com/Solizardking/Crust/pull/500), still open. Author reports 200,460 synthetic comparisons across direct and Bazel links (zero mismatches), O3 shared library 2,376 B versus O0 2,888 B (17.7% smaller), and path-identical builds. This is host research, not Solana CU or a general compiler proof.

**Challenge:** independently reproduce the host arithmetic/linkage results, compare clean and incremental build times under pinned toolchains, and extend the workload size progressively with original generated programs. Track identical artifacts, dependency/toolchain closure and timing repeatability; never claim 10M-line scale or speedup unless actually measured. No network integrations or deployment.

## Track F — Crust Client startup, compile and proof throughput

[Merged #779](https://github.com/Solizardking/Crust/pull/779). Author reports four-worker launchpad proof-pool startup improved 6.699 s → 0.220 s, but total proof wall time moved 585.749 s → 625.081 s. Both retain 103 scoped proof obligations. Piggy-bank proof wall time was 0.774 → 0.459 s on that machine; cold client timing is separately recorded. Not a validator throughput result.

**Challenge:** repeat the standalone local client/compile benchmarks under controlled machine load and improve end-to-end latency, not merely startup. Use benign starter programs, same source and artifact receipts, measured compiler phases and repeatable worker configurations. Preserve existing proof checks; report proof versus replay separately. No validator exploitation, network throughput claim or mainnet work.

## Recommended order for @0sumTX

1. AMM Arena / Round 4 (A and B): closest to your previous winning contributions and the highest-impact independent result for the community.
2. SolanaBench (C): broader compiler performance challenge and the most useful cross-language comparison.
3. Crust Client (F): practical developer-experience improvement.
4. CQ and host ThinLTO (D and E): optional if you want to work on host performance, distinct from Solana CU.

Pick one lane to begin; if participating in a paid bounty, keep one active paid assignment at a time under its existing terms. Independent research is welcome, but no new rewards are created by this invitation. The maintainer will verify the actual results, give credit, and publish wins or misses honestly. Use the latest public repository and pinned original receipts, not stale marketing numbers.
