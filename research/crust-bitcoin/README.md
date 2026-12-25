# Crust-Bitcoin research route

Independent research based on the public [rust-bitcoin reference fork](https://github.com/Solizardking/rust-bitcoin/tree/8f7d59aeb2d8765d84d76d90d9903ecc659eaf5e), pinned at 8f7d59aeb2d8765d84d76d90d9903ecc659eaf5e. The upstream library expressly does not guarantee Bitcoin consensus equivalence; use Bitcoin Core as the reference for consensus and distinguish library tests from consensus claims.

## Already started (do not duplicate)

- [#342](https://github.com/Solizardking/Crust/pull/342), merged: research-only Bitcoin witness script policy compiler and Lean byte correspondence; reported 4,650 local comparisons against Bitcoin Core 32.1. Separate Clarity capped-counter model with 2,000 official VM calls, 1,606 in Crust's representable u64 domain. Clarity runs on Stacks, not Bitcoin itself.
- [#398](https://github.com/Solizardking/Crust/pull/398), merged: restored pinned reference, preserved research scope, and added a native Crust evidence-review example (5/5 scoped rules on a 760-byte sBPF artifact). Not a Bitcoin signature verifier.
- [#436](https://github.com/Solizardking/Crust/pull/436), merged: reported 83 local wait comparisons, including long relative delays, with explicit scope. This is evidence, not a completed independent acceptance gate.
- Existing readiness plan and correspondence spec: [bitcoin-script-target](../../docs/bitcoin-script-target.md), [bitcoin-script-correspondence](../../docs/bitcoin-script-correspondence.md); code and receipts under [bitcoin/](../../bitcoin/). Preserve prior pinned evidence and claim ceilings.
- Existing independent research bounties [#348](https://github.com/Solizardking/Crust/issues/348) and [#372](https://github.com/Solizardking/Crust/issues/372). Do not duplicate assignments or commitments.
- Related PQ architecture: [pqai #37](https://github.com/Solizardking/pqai/pull/37), [bunker-mode #20](https://github.com/Solizardking/bunker-mode/pull/20), [Crust #370](https://github.com/Solizardking/Crust/pull/370). SHRINCS remains experimental.
 
## First new native Crust library

`amount.crust` is pure educational amount-domain arithmetic. It checks validity, whether a sum fits the chosen limit and whether a subtraction is permitted; no wallet, transactions, network, custody or consensus validation. Two local tests cover 2,078 deterministic calls against Python integers (6 scalar boundaries, 36 paired boundary inputs with two predicates, 1,000 seeded pairs with two predicates). A rust-bitcoin comparison remains unrun. Not formally proved.

Run from the Crust checkout using the repository interpreter:

    PYTHONPATH=. python3 research/crust-bitcoin/test_amount.py

## Research progression

1. BTC-R1: bounded amount arithmetic and units, pinned Rust reference differential over ordinary synthetic data; document domain differences. Exact integer comparison and independent replay.
2. BTC-R2: canonical encoding utilities for inert numeric fixtures, fixed known vectors and explicit byte-format coverage; measure only equivalent workloads after correctness.
3. BTC-R3: ordinary block-header and transaction-data representation research, structural fixtures and round-trip encoding. Independent reference checks; no network, signing, wallet, or transaction construction.
4. BTC-R4: complete the existing independent policy-review gates without duplicating previous bounties; document trust assumptions and the distinction between executable artifact, model proof, and local Core comparison.
5. BTC-R5: separate Clarity/Stacks translation evidence and cross-model specifications. No claim that stateful SVM programs are Bitcoin scripts.
6. BTC-R6: evidence catalog, independent reproductions across platforms, license provenance and public read-only research discovery.

Proposed first round: three 0.25 SOL slots for R1, R2 and R3, 0.75 SOL total, only if owner approves. No active bounty or reward created by publishing this plan. Existing bounties continue unchanged.

No real keys, funds, deployment, mainnet testing or unsupported consensus/security claims. Scope any future proofs and independently review results.
