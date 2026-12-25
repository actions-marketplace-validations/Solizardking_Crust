# MagicBlock bounty round

**Owner-approved: five slots, posted December 25, 2026.** The [bounty board](../BOUNTIES.md) shows which are still open. Ask on a slot's issue and wait for a maintainer to activate you before you start.

Each slot pays 0.25 SOL or the USDC equivalent, 1.25 SOL in total. Deadline: January 6, 2027. No payment has been made.

This is a Crust round about programs that run on MagicBlock's ephemeral rollup. MagicBlock has not sponsored, reviewed or endorsed it.

## What it studies

[Lever](https://github.com/Solizardking/leveraged-prediction) is an Anchor program for 10-second prediction positions. Positions live on a MagicBlock ephemeral rollup, and a scheduler there settles them. A Crust [conformance report](https://github.com/Solizardking/leveraged-prediction/blob/18d3d8dfddd5ce41c7e147033d9b953b9cdd6132/verification/crust/REPORT.md) lists what is proved about it and what is not. Each slot closes one gap from that report.

Every slot uses this pinned revision: [`18d3d8d`](https://github.com/Solizardking/leveraged-prediction/tree/18d3d8dfddd5ce41c7e147033d9b953b9cdd6132). It includes `rescue_position`, which is still [under review](https://github.com/Solizardking/leveraged-prediction/pull/30) and is not deployed.

## Slots

| Slot | Question | Deliver |
| --- | --- | --- |
| [MB-01](https://github.com/Solizardking/Crust/issues/418) | Can the refund rules be written and proved in Crust itself? | A native `.crust` program for a synthetic refund: not before the deadline, exact collateral, only to the owner's escrow, at most once. Include checker receipts, and a broken version of each rule that the checker rejects. |
| [MB-02](https://github.com/Solizardking/Crust/issues/419) | Does the compiled program pay a win or a loss as the ledger model says? | A LiteSVM test that runs `settle_position` from the compiled program with made-up accounts. Cover a win, a capped win, a loss with no payout, break-even, the escrow path, and a repeat after each. Compare every balance and counter with a separately written calculation. |
| [MB-03](https://github.com/Solizardking/Crust/issues/420) | Is liquidity share pricing fair to the depositors already in the pool? | A model of deposits and withdrawals with their rounding. Prove that a deposit followed by a withdrawal can't take value from the other depositors, or give the smallest counterexample. The report has no proof here today. |
| [MB-04](https://github.com/Solizardking/Crust/issues/421) | When does a position close, if some scheduler runs are missed? | A model of the timeline: open, expiry, 25 tries, refund window, rescue. State which patterns of missed runs end in a settlement, a scheduler refund, or only a rescue. List every assumption about the scheduler, the clock and the rollup. |
| [MB-05](https://github.com/Solizardking/Crust/issues/422) | Where do the model and the compiled program disagree? | An adversarial search over opens, settlements, refunds and rescues with synthetic accounts. Deliver either a minimal, repeatable mismatch, or the generator, seeds, coverage and limits of a search that found none. |

MB-01 is native Crust work. MB-02 to MB-05 are independent-checker tasks about an existing Anchor program, so Lean, Python or Rust is fine. For the difference, see [contribution priorities](../CONTRIBUTING.md#contribution-priorities).

## Rules

- Work offline with made-up accounts and values. No real wallets, keys, funds, live markets or deployment.
- Put the work in a pull request to this repository, with exact revisions, tool versions, commands, and hashes of any compiled program.
- Label each result as a model proof, a native test or a compiled-program test. Say what was not checked.
- The oracle, token custody, the delegated runtime and the scheduler are outside every proof here. State them as assumptions. A model of the scheduler is not evidence about the real one.
- A documented negative result counts if it answers the question.
- If you find a problem that could put real funds at risk, don't post it in an issue or pull request. Follow [SECURITY.md](../SECURITY.md).

## Claiming a slot

- Ask for activation on the slot's issue before starting. New contributors get first pick, then it is first come, first served.
- One active slot per contributor, unless separately approved.
- [Star and fork Crust](https://github.com/Solizardking/Crust) to claim on the [claim page](https://bounty.crust.trade/claim).
- Payment follows independent review and maintainer acceptance. Nothing is held in escrow.
