# Crust AMM Performance Research — continuous collaboration

Status: proposed ongoing research lane, December 25, 2026. Invitation to @0sumTX to collaborate on reproducible AMM performance research, subject to their availability. This is not an assignment, grant, employment agreement, automatic bounty, or promise of payment.

## Mission

Keep the native Crust AMM and launchpad benchmark suites useful over compiler releases: compare fixed workloads, preserve observable behavior, improve compute and artifact size, and independently reproduce published results. All experiments use offline synthetic state and local VMs; no live trading, signing, or deployment.

## Starting evidence

- [Draft AMM, 802 matched swaps](../../native/receipts/draft-amm-same-vm.json): Crust 109.09 CU mean, Rattle 235.24, Rootbit 142.54. Different workload from the launchpad.
- [Round 3 frozen launchpad report](../../examples/launchpad/results/round-3.json): accepted buy/sell medians 117/138 CU, fee claim 78 CU. Rejected buy/sell medians 270/329 CU. 20,000 local trades.
- [PR #637](https://github.com/Solizardking/Crust/pull/637) proposes a per-call comparison and performance report against the frozen Round 3 artifact. Contributor-reported comparison highlights the distinction between accepted and refused call costs. Static review supports continued review of this measurement-only change; independent execution and merge remain pending.
- [AMM Arena proposal #632](https://github.com/Solizardking/Crust/pull/632): future matched benchmark across Crust, Rattle, Pinocchio, native Rust and Anchor; not yet measured.

## Continuous research lifecycle

1. Pin compiler and source revision; run the existing published corpus in an isolated local environment with the documented runtime and artifact hashes.
2. Measure accepted and refused calls separately, preserving the existing behavior contract. Record observed outcomes and post-state agreement before publishing CU comparisons.
3. Use scoped compiler measurement, profiling and repeated local runs to investigate performance changes. Keep correctness checks, required validation and logging intact. Record reductions and regressions.
4. Compare compatible workloads only. Include median, mean, maximum, corpus size, runtime, ELF bytes and source/ELF hashes. For the 802-swap suite and launchpad suite publish distinct receipts.
5. Require independent review and a reproducibility check before calling a new result verified or replacing a frozen reference. Preserve historical reports and explicitly label author-reported evidence.
6. On each compiler release, schedule a regular maintainer-controlled offline replay; publish a report if the new result changes materially, and stop to investigate correctness regressions. Routine research is opt-in and does not grant write, execution, deployment or financial authority.

## Contribution

Open small PRs with the research question, input and toolchain pins, regression-test results, output hashes, limitations and AI-assistance disclosure. Maintainers review before merge. The contributor can propose follow-up experiments with a specific deliverable. Any paid bounty requires explicit owner approval, a ledger slot, and one-active-slot eligibility; no ongoing compensation is promised by this lane. Claims and payouts remain governed by the existing program.

Build faster. Prove more. Trust less.
