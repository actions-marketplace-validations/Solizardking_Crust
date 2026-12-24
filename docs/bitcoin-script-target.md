# Crust Bitcoin Script target: acceptance plan

Status: research planning; no script emitter, Bitcoin Core test or deployment is claimed.

The existing `chains/bitcoin.py` treats Script execution as a Boolean input. It does not emit Bitcoin Script or model signature validity, relative locktimes, or the actual stack machine. A native Bitcoin target should be a small, distinct spending-policy frontend, not the stateful SVM program syntax.

## R0: owner plus delayed recovery

Specify a policy over fictional role authorizations and a delay measured in chain-defined units. The owner branch may authorize at any age; the recovery branch requires its own authorization and the configured delay to have elapsed. Unknown conditions must fail closed. No wallet or real keys are part of this initial model.

For native Bitcoin research, consult [BIP 68](https://github.com/bitcoin/bips/blob/master/bip-0068.mediawiki), [BIP 112](https://github.com/bitcoin/bips/blob/master/bip-0112.mediawiki) and [BIP 113](https://github.com/bitcoin/bips/blob/master/bip-0113.mediawiki). Bitcoin relative delay units and chain time are not exact wall-clock promises. A 90-day user policy needs explicit review of its time semantics.

Acceptance gates:
1. State the source semantics, intended unit, bounds and trusted assumptions.
2. Demonstrate semantic correspondence from source to script bytes with a reviewed checker. A policy-model proof alone is not compiler correctness.
3. Verify the exact compiled artifact in an isolated Bitcoin Core regtest, using disposable test identities and no value outside the sandbox. Record toolchain, source and artifact hashes, and outcomes for valid and invalid synthetic cases.
4. Require independent review and reproducibility; report any incomplete checks and differences. No claim of native Bitcoin compilation until these gates pass.
5. Do not deploy, generate real custody keys or sign/broadcast real transactions. Never call test results an audit or wallet readiness.

## Stacks separately

The capped-counter work in [#340](https://github.com/Solizardking/Crust/pull/340) and [#342](https://github.com/Solizardking/Crust/pull/342) compares distinct VM models. A future Clarity output target runs on Stacks, not directly on Bitcoin. A source-to-Clarity compiler and checked translation would be separate research milestones. Preserve lean-clarity and Clarinet as independent references.
