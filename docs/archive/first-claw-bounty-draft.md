# 🦞 The First Claw Challenge

**Status: DRAFT · 0.25 SOL proposed and sponsor-approved · funding unverified · claims closed**

Build something new in Crust, make its rules explicit, and show another builder how to reproduce your results.

## Challenge

Create a small original Crust program with a meaningful, purely local arithmetic or state-transition model. Use synthetic inputs only. Submit a self-contained reproduction package with:

- Original Crust source, pinned compiler commit, dependency versions and build command.
- At least three meaningful, stated and machine-checked invariants.
- Passing local fixtures with expected outputs, including ordinary arithmetic boundaries.
- Artifact and evidence hashes, raw test results and a README describing assumptions and limitations.
- Instructions that another developer can follow in a clean environment without a wallet, RPC credential or live network transaction.

The maintainer must independently reproduce all stated results. A source-model proof is not a proof of an emitted program; distinguish the evidence categories explicitly. Proofs and receipts are not a security audit.

Submissions must comply with [CONTRIBUTING.md](../../CONTRIBUTING.md) and [LICENSING.md](../../LICENSING.md). Sensitive findings use [SECURITY.md](../../SECURITY.md); exploitation, third-party testing, live deployments and funds are outside scope.

## Prize and status

| Field | Value |
| --- | --- |
| Challenge ID | FIRST-CLAW-01 |
| Prize | 0.25 SOL (250,000,000 lamports) |
| Awards | One |
| Network for eventual prize | Solana mainnet-beta |
| Sponsor-controlled dedicated Squads vault public address | Pending |
| Finalized reserve funding transaction | Pending |
| Verified reserve (reward plus fees) | Pending |
| Opening and deadline (UTC) | Pending |
| Submission contact | Pending |

This is separate from [CRUST-REPLAY-01](replay-01-bounty-draft.md). The First Claw Challenge is **not open for submissions or deposits**. It is not funded or escrowed by this file. The sponsor must independently verify funding, approve dates and contact, and confirm release CI before announcing that claims are open. Do not post payment addresses, personal information, or credentials in public comments.

## Review and award

After opening is explicitly announced, the sponsor records the UTC receipt timestamp of each complete eligible submission via the designated submission contact. Review in timestamp order under the same criteria. First independently reproduced qualifying submission wins. Acknowledge submissions without reserving or promising an award until review is complete.

Review checklist:
- [ ] Eligible scope, original submission and license confirmed
- [ ] Pinned toolchain and dependency provenance checked
- [ ] Clean isolated local reproduction succeeds
- [ ] All three or more named claims checked at their stated scope
- [ ] Fixture results and artifact/evidence digests match
- [ ] Reviewer records result and acceptance date

## Manual payout and public receipt

The sponsor controls a dedicated Squads vault, separate from operational wallets. No signing key, seed, signing service or secret goes in GitHub or CI. No automated payout or agent-controlled signer.

1. Sponsor manually funds the vault with the prize plus applicable transaction fees, confirms the correct network and verifies finalized funding. A public address and finalized funding signature may be recorded here only after review.
2. Maintainer records the winning submission and review result. Confirm the recipient's public SOL address privately using the verified submission contact.
3. Sponsor independently reviews the recipient, network, amount (0.25 SOL), fees and funding status in Squads. Sponsor's own authorized multisig members sign in Squads. This document does not generate or submit any transaction.
4. Verify finality using an explorer or read-only RPC. Record the payout signature only with consent when it may identify the claimant. Mark the bounty paid/closed. Never charge a claimant a fee or ask them for a secret.

**Build faster. Prove more. Trust less.** 🦞
