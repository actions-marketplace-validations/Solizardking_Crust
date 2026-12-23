# Crust: From Sub-100 Compute to Reproducible Post-Quantum Evidence

**8bit / Solana CLAWD (Solizardking) — 22 December 2026 (ET). Research draft v1.0.**

GitHub-readable adaptation of the five-page research report. This document is a project-authored synthesis, not a peer-reviewed paper, an independent audit, or a claim of production quantum security.

## Abstract

Crust combines a programming language, native Solana compilation and verification tooling. This report consolidates the December 22 project benchmark snapshot, the Z3-backed program-language developer preview, and the independent SVM post-quantum research series. Results are explicitly scoped to their evidence class.

## Performance snapshot

| Metric | Project-reported result |
| --- | ---: |
| Synthetic local LiteSVM transactions | 49,000,000 |
| Reference mismatches | 0 |
| Main-branch benchmark runs passed | 29/29 |
| Latest run cases / parallel jobs | 2,000,000 / 16 |
| Finance accepted mean CU | 131.4 → 93.0 (29.2% reduction) |
| Draft AMM endpoint mean CU | 95.9 → 96.2 |
| Latest program artifact count / combined size | 24 / approximately 48 KB |

The graphic records a compiler change at run 14. The draft-AMM inputs vary, rather than receiving that compiler change. These are local synthetic cases, not network activity or proof of general correctness. The raw aggregate receipt named by the source graphic was not independently retrieved during preparation. Counts across different workloads may overlap; do not add them to estimate unique transactions.

### Other reported comparisons

| Workload | Cases | Reported result |
| --- | ---: | --- |
| Rootbit 3.5 fresh rematch | 140,000 | Matching outputs |
| Rejection comparison | 28,000 | All refused; state unchanged |
| Rootbit 2.5 official corpus | 140,000 | All lower CU |
| Rootbit 2.5 five-seed sweep | 274,400 | All lower CU |
| Rootbit 2.5 nightly | 439,040 | No tie or loss in supplied snapshot |
| Raydium exact-input quotes | 31,752 | Accepted outputs and fees equal |
| Phoenix margin/leverage | 45,531 | 45,527 agreements; four one-step differences |
| Meteora one-bin quotes | 20,519 | No differing outputs; some exact fills refused |

Selected artifacts in the run 66 graphic: canary 232 B, token 880 B, CTC1 vault 1,600 B, draft AMM 4,744 B and finance-full 9,952 B. CU relates to each named workload; the artifact graphic's rounded 98-CU AMM value is separate from the 96.2 endpoint above. See [native performance](../native/PERFORMANCE.md) and [benchmark documentation](../benchmarks/README.md) for scope and receipts. The benchmark figures in this report are author-reported, not fresh replay results.

## Program-language and proof engine

[PR 200](https://github.com/Solizardking/Crust/pull/200) introduces Crust source programs and Z3 checks for supported rules and compiled bytes. The owner reports that a fresh starter build checked 9/9 rules without Lean installed. The supported subset is not a general compiler correctness theorem. Unknown or failed checks must remain unresolved. The language and tools move to Apache 2.0 under the per-file [licensing split](../LICENSING.md).

The separate [Research Lab report](https://github.com/Solizardking/Crust/blob/61196bb10262d45a9071ce59e9f4569ddec47bde/research/lab/REPORT.md) reports 67/67 checked Lean artifacts and 532 theorems, and refusal of four invalid proof controls. Most results concern models; signature conformance, symbolic sBPF checks and benchmark replays use separate evidence. This was a project-run report, not independent verification.

## SVM research collection

The independent [crypto-notes snapshot](https://github.com/Solizardking/crypto-notes/tree/366282d873142195e0a968872a1540cfb7052a14) distinguishes model proofs, executable results, conformance and author-reported evidence.

- **svm-000001:** hybrid-to-PQ authorization model, four reported obligations. Registry commitments alone do not enforce signature validity.
- **svm-000002:** four experimental ledger models and twenty reported obligations. A survey of transaction capacity and compatibility constraints, not a protocol upgrade.
- **svm-000003:** six model obligations and reported local vault tests. Unaudited and undeployed; no compiled-program correspondence theorem claimed.
- **CLAWD readiness:** Bunker Mode, wallet provenance, Dark Protocol, and reported test-network challenge experiences.
- **Candidate svm-000004:** independent evidence and review roadmap; not a completed research proof.

See the [canonical SVM submission guide](https://github.com/Solizardking/crypto-notes/blob/main/CONTRIBUTING-SVM.md). The note gate remains Lean-based; the newer Z3 program checks are distinct. The series is independent work inspired by Anthropic's crypto-notes, not an official upstream publication or endorsement.

## Next steps

Pin exact source and artifact hashes, seek independent replication, review assumptions and the specification, and preserve each result's evidence class. A matching hash is not functional correctness; a passing model does not certify a deployed program. Use synthetic data and controlled environments. Multichain adapters, shielding and x402 are research directions; this report does not establish live bridge operation or universal native compilation.

## References

- [Crust program-language PR 200](https://github.com/Solizardking/Crust/pull/200)
- [Research Lab PR 201](https://github.com/Solizardking/Crust/pull/201)
- [SVM crypto-notes pinned source](https://github.com/Solizardking/crypto-notes/tree/366282d873142195e0a968872a1540cfb7052a14)
- [Benchmark landing page](https://benchmarks.crust.trade/)
- [Solana Quantum Readiness Challenges](https://solana.com/quantum/readiness-challenges/)
