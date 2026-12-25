# SVM Notes bounties

**Owner-approved: five slots open for activation.** Each pays 0.25 SOL or the USDC equivalent; total committed award pool 1.25 SOL. Deadline January 6, 2027. Existing Round 3 tasks are unaffected. Maintainer activation, independent review and acceptance are required before payout. No escrow or payment has occurred.

| Slot | Research question | Expected evidence |
| --- | --- | --- |
| [SVMN-B01](https://github.com/Solizardking/Crust/issues/332) | Deterministic receipt provenance | Define a versioned manifest for benign local arithmetic examples; independently compare two builds; record normalized source, artifact and toolchain identities. |
| [SVMN-B02](https://github.com/Solizardking/Crust/issues/333) | Exact fee rounding | Model integer basis-point fee allocation on fictional balances; prove conservation and explicit rounding remainder; compare with an independent arithmetic oracle. |
| [SVMN-B03](https://github.com/Solizardking/Crust/issues/334) | Portable checked arithmetic | Compare a small synthetic checked-add/sub corpus on Linux and macOS; report toolchain versions, outcomes and reproducibility limits. |
| [SVMN-B04](https://github.com/Solizardking/Crust/issues/335) | Proof/fixture evidence taxonomy | Create a machine-readable claim index for existing benign sample programs, distinguishing model, compiled-program check, fixture and author-reported claims. Independently check citations. |
| [SVMN-B05](https://github.com/Solizardking/Crust/issues/336) | Bounded numerical equivalence | Explore conservative rational error bounds for a small synthetic numerical kernel, report assumptions and separate mathematical bounds from sampled numerical outcomes. No financial execution. |

## Acceptance criteria

All work is offline and synthetic. Include an original note, pinned source revision, reproducible commands, deterministic fixtures, machine-readable evidence using the template, explicit unproved/failed outcomes and a short scope statement. For mathematical claims, supply a checker result that establishes the stated theorem under its assumptions. A second contributor should be able to reproduce the result. No claims of mainnet readiness, no vulnerability reproduction against actual systems, no wallets or fund movement. Reviewers may accept a documented negative result if it answers the scoped research question.

Each task has one owner-approved award. Request activation on the corresponding issue before opening a PR. No social post is required. The original terms of existing SVM Notes slots remain in force. Star and fork [`Solizardking/Crust`](https://github.com/Solizardking/Crust) to support the project; new requirements are disclosed before activation. No duplicate payment for already-funded Round 3 work. The canonical funding ledger remains `bounties/ledger.json`.
