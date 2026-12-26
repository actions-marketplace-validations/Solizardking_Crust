# Crust Client Community Research Track

Status: **proposed, not funded or activated.** These are proposed research tasks for the Crust Fellowship; no reward is committed until the maintainer approves the exact budget and publishes the canonical ledger entries.

## Mission

Build the Crust Solana research client together, in public, with independent contributors, pinned evidence, reviewed source and transparent limitations. The historical Lean client remains a pinned reference, never a claim of Crust compatibility. Crust is an independent project, not affiliated with Solana Labs, the Solana Foundation, or any other validator team.

## Proposed first cohort

| ID | Research lane | Acceptance evidence | Proposed reward |
|---|---|---|---:|
| CL-01 | Independent P0 replay | Reproduce the existing compiled program and synthetic transitions on a clean machine; include pinned toolchain, source and result hashes, raw output and any discrepancies. | 0.25 SOL |
| CL-02 | Portable client fixtures | Build a small offline typed decoder for the existing synthetic account data and compare it with the SDK on fixed known-good fixtures; distinguish unsupported formats explicitly. | 0.25 SOL |
| CL-03 | Deterministic replay transcript tooling | Add a separately implemented comparison/normalization of the existing synthetic state records and document reproducibility; no real ledger or cluster claims. | 0.25 SOL |
| CL-04 | Native host arithmetic | Port a small pure integer accounting routine to supported Crust host syntax when available, compare against a pinned independent reference, publish a fair local benchmark with raw data. | 0.25 SOL |
| CL-05 | Developer experience | Create a five-minute client tutorial, reproduce it from a clean checkout, document platform prerequisites and submit improvements to the CLI/help/receipt reader. | 0.25 SOL |

Proposed total: 5 slots / 1.25 SOL. No assignment until explicitly activated by a maintainer. One active bounty per contributor across Crust repositories; finish or close an existing assignment before taking another. Stars, forks, follows and social engagement are optional and never acceptance or payout criteria.

## Evidence and acceptance

- Source revisions and dependency versions pinned; include license notices and AI-assistance disclosure.
- Local, synthetic fixtures only for this cohort. No network probes, peer messaging, credentials, signing, real funds, voting, deployment or exploitation work.
- Publish commands, raw outputs, artifact hashes, negative controls when appropriate, known limitations and failed experiments.
- Keep measured performance, checked properties, and hypotheses separate. No claim of full validator functionality or security assurance.
- Independent reproduction and maintainer review are required before acceptance. Approval and payout are separate and individually authorized.
- Link accepted evidence to the Crust Research Registry, contributor directory and read-only MCP once reviewed.
