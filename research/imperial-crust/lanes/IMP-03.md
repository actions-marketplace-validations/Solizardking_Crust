# IMP-03 Fictional cost display consistency

**Status:** funded in `bounties/ledger.json`. **0.25 SOL.** Open for activation. Unpaid and not escrowed.

## Scope

Model fixed-point fees and funding display for made-up records. Verify rounding and reconciliation against a separate independent reference. No live trade quotes and no leverage optimization.

## Acceptance criteria

- Floor fee and two-step funding documented.
- Display cents plus remainder reconstruct the integer micro amount.
- Missing funding stays unavailable, not zero.
- Public worked examples reproduced only on fictional records: $10,000 at 1 bp → $1; $20,000 at 0.001%/hour for 24h → $4.80.
- Independent reference, commands, versions, pass/fail/not-run, limitations, AI disclosure, DCO.

## Slot rules

One active slot per account. Prospective star/fork requirement on `Solizardking/Crust` when this lane is published. Claims only through https://crust.trade/claim. Paper-only. No affiliation claim with Imperial.
