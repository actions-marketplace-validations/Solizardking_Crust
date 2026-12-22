# The Crust Solana Protocol Challenge 🦞

Calling all Solana developers: help us build a reliable, reproducible body of evidence for proof-oriented programming on Solana. We invite maintainers, developers, researchers and independent reviewers to evaluate the following four research tracks, under the [Crust Evaluation License](EVALUATION-LICENSE.md).

## Compiler performance challenge

[The Sub-100 CU Challenge](benchmarks/SUB-100-CHALLENGE.md) invites developers to beat Crust's fixed local Finance and Draft AMM benchmark targets using identical inputs and correctness requirements. Evaluation is permitted under the [Crust Evaluation License](EVALUATION-LICENSE.md). No prize is promised.

## Four tracks

| Track | Question | Existing evidence to review |
| --- | --- | --- |
| [Percolator](https://github.com/Solizardking/percolator-crust) | Does the withdrawal reference model agree with the compiled reference programs? | 5,037 local instructions; documented scope and refusal-code differences |
| [Raydium](https://github.com/Solizardking/Crust/pull/148) | Does the exact-in quote math agree with the pinned reference? | 44,136 local reference cases; pricing only |
| [Token-2022](https://github.com/Solizardking/Crust/pull/153) | Does the local payout demo preserve the expected accounting and all-or-nothing behavior? | 20 local cases; scoped math evidence; on-chain binding is not implemented |
| [Metaplex](https://github.com/Solizardking/Crust/pull/156) | Does the advisory agent permission model agree with the declared policy? | 4,000 local reference records and 12 named cases; no native enforcement |

The numbers refer to the linked research results, not to a claim about every protocol operation. The contribution is independent; none of the protocol maintainers is presumed to have reviewed or endorsed it.

## Participate

1. Read the linked project documentation and the [Crust Evaluation License](EVALUATION-LICENSE.md). It lets anyone run, test and write about Crust for free, with no request needed. Production use, real funds and redistribution still need separate written permission.
2. Choose one track and use its approved local synthetic-data research procedure. Review the published receipt and assumptions, and record whether the result reproduced.
3. Share feedback in [GitHub Issues](https://github.com/Solizardking/Crust/issues) where the license permits. Report a possible security concern privately using [SECURITY.md](SECURITY.md); do not publicly post sensitive details or exploit reproductions.

## Submission template

- Track and repository revision:
- Reference revision / toolchain / runtime version:
- Receipt schema and artifact digest:
- Result (matched, not matched, not run, or incomplete):
- Existing assumptions and coverage limits:
- Proposed documentation, compatibility or correctness improvement:
- Permission to publish the submitted materials:

Include only authorized, redacted research evidence. Keep wallet credentials, private keys, service tokens, real account data and sensitive source out of submissions. Use local synthetic fixtures only; no production network, deployment, signing, broadcasting, or real assets are required. Do not turn the challenge into an automated public-target security scan.

## What success looks like

A reviewer can understand which claims follow from testing, which follow from scoped proofs, what remains unknown, and how independently reproduced results differ. Report disagreements honestly. No whole-protocol verification, mainnet readiness, endorsement, bounty award or guaranteed payment is implied.

Contributions and bug reports are welcome. Any separate reward program will have its own published rules and funding confirmation. Let's build evidence together.
