# Solana–Zcash interoperability: research evidence plan

Status: offline model research only. No live bridge, asset movement, network integration, Sapling implementation or proof of cryptographic confidentiality is introduced.

## Recorded baseline

- [Crustacean](https://github.com/Solizardking/Crust/blob/b140c82f36ac0d81335d20661b9a58a4ecae7002/docs/omnichain-messaging.md): project documentation reports five Lean model packages, 20 ordered deliveries, 80 misroutes refused and 25 checked model obligations. It emits Lean models, not native executable bytecode for all five chains.
- [Zcash abstraction](https://github.com/Solizardking/Crust/blob/b140c82f36ac0d81335d20661b9a58a4ecae7002/chains/examples/zcash_spend.crust): value conservation and nullifier discipline for an abstract note-pool model. It is not a Sapling cryptographic specification or implementation.
- [CLAWD Chain SDK](https://github.com/Solizardking/clawd-chain-sdk/blob/cc96c8370aeaa7cca45125a31a9c24363e3ec4e7/README.md): experimental test network, SDK and PQ key commitments. Commitments are not signature verification or cross-chain settlement authorization.
- [Dark Protocol](https://github.com/Solizardking/Dark-Protocol/blob/3538189308429e3d39e19aa1378d7d8a6eeba004/README.md): separate alpha note-pool research, with reported devnet rehearsal and scoped source-level deposit-binding proof. Not Sapling or an audited bridge.
- [Zcash protocol specification](https://zips.z.cash/protocol/protocol.pdf): authoritative reference for reviewing Sapling's actual guarantee and assumptions, rather than substituting the abstract model.

## What would establish a new result

| Claim | Minimum evidence | Current status |
| --- | --- | --- |
| Five-chain model routing | Frozen source, independent replay of model packages and fixtures | Reported by existing Crustacean documentation |
| Abstract accounting conservation | Explicit, narrowly scoped theorem over synthetic units, checked by the pinned Lean kernel | Individual model obligations reported; cross-model result not established |
| Native SVM executable corresponds to declared rules | Exact source, target, ABI, artifact hash and scoped verifier receipt | Existing Crust native tools cover selected shapes only; no cross-chain receiver proved here |
| Sapling cryptographic compatibility | Independent standards-based review of the precise supported cryptographic interface and public conformance evidence | Not established |
| Reviewed message-only test-network interoperability | Independently reviewed design and trusted test-network evidence with clearly documented finality/authentication assumptions | Not established |
| Asset bridge, shielding or cross-chain settlement | Separate security design, independent audit and explicit release review | Out of scope; no deployment or custody claim |

## Safe development boundary

Use synthetic values and ordinary public known-answer fixtures, not real user notes, keys, addresses or funds. Keep model statements, compiler equivalence and cryptographic guarantees distinct. Do not derive real wallet signing or bridge authorization from a model checkbox or a reported receipt. The public MCP remains a read-only toolchain interface; no signing, broadcasting or bridge execution capability is added.

The next defensible deliverable is a source-pinned offline accounting model and its actual kernel-check result. This document alone does not constitute that proof.

## First evidence: bridge accounting model proof

[Solana–Zcash bridge via CLAWD Chain: model proof](solana-zcash-bridge-model.md) offers locally kernel-checked theorems against the "Abstract accounting conservation" row only. These are no double mint, no replayed release nullifier, conservation under stated trust hypotheses, and release and mint backed by prior burn and lock. Evidence class: model proof only. It adds no Sapling cryptography, live adapter, asset bridge or native Zcash compiler target. It is not post-quantum, and Crust still compiles native programs only for Solana. [Version 2](solana-zcash-bridge-model-v2.md) extends the same row to reorgs, stalled relayers and refunds, and proves that each of its assumptions is needed. Every other row above stays as stated. Report all unresolved claims as such, and do not imply native compilation for every chain from the shared model compiler.
