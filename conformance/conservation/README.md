# Percolator historical bounty: defensive conservation evidence

The public [Percolator bounty record](https://github.com/Solizardking/percolator-bounties) records Round 1 as claimed on November 25, 2026 and Round 2 as a patch audit with no new claim by this team. These are historical author-reported outcomes, not claims of a new reproduction.

Crust's existing [withdrawal replay](../../docs/solana-protocols.md#percolator-withdrawals) covers 5,037 local instructions in compiled reference programs. It does not cover the full insurance module, all asset flows, deployed bytecode, or historical bounty correctness. Model rules and actual program behavior are separate.

## First defensive invariant

For a pure abstract accounting step, the initial amount must equal the sum of the remaining amount and paid amount. The supplied Crust function checks this relation for ordinary u64 operands. It neither authorizes payment nor processes an account, and it does not model any real protocol.

Run from the checkout root:

    PYTHONPATH=. python3 conformance/conservation/check.py

The bounded local test checks every combination of initial amount, paid amount and remaining amount in 0..16 inclusive against the mathematical equality. On a local Crust checkout at 8821c10574b05726df86f2333fc53969bf7665c6, 4,913 cases passed without disagreement. The companion `Conservation.lean` states the abstract equivalence, overdraw refusal and zero-payment identity. CI runs Lean 4.36.0 on that file separately. Until its run passes, the kernel check is pending; even a pass does not prove the interpreter or protocol.

## Acceptance gates for further defensive review

- Write down the intended conservation and rollback properties for every supported accounting transition.
- Scope the mathematical proof to the declared model and independently check it.
- Obtain maintainer-reviewed correspondence evidence for the patched implementation, with exact source and executable identities.
- Review unsupported states and operations, and require independent reproduction before claiming protocol-level assurance.

This is a pure offline educational fixture, not a reproduction of the historical vulnerability, a bounty submission, an exploit harness, live account inspection or a deployed safety proof. No real account data, network, credentials or assets are used.
