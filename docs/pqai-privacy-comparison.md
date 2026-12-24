# Crust PQAI privacy research and comparison

Status: exploratory design, not a private execution platform, anonymous transfer system, cryptographic implementation, deployment or performance benchmark. No world-first claim.

## Scope

Public Solana executable code should be assumed visible. Privacy of selected inputs or records is a distinct goal from transaction-signature security, data encryption and the soundness of a proof system. Never infer any one from the others.

Use a synthetic, non-financial application (a model metadata eligibility assertion) with invented attributes and no private customer or wallet data. Keep any proof or encrypted-content experiments offline and independently reviewed. Do not create an anonymous payment flow, private transaction router, live asset movement, or new cryptographic primitives.

## Documented baseline (December 23, 2026)

[Helius Privacy Rings](https://www.helius.dev/privacy) offers a public network service for confidentiality. Its [PQ roadmap](https://www.helius.dev/docs/privacy/post-quantum) lists separate target milestones: encryption December 31, 2026, signatures February 2027, ZK proofs March 31, 2027. These are provider targets, not verified delivery. The documentation describes current Ed25519 signatures and Groth16 over BN254; full post-quantum security is not established by this roadmap. The default confidential product does not hide the wallet identities.

[Solana's transaction signing roadmap](https://solana.com/upgrades/post-quantum-transaction-signing) describes typed PQ signatures on EdgeNet. This does not change the confidentiality of application inputs or establish that Privacy Rings is deployed there.

## Comparison plan

| Dimension | Helius documentation baseline | Crust research acceptance |
|---|---|---|
| Published privacy scope | Encrypted selected transaction information; provider-specific policy | Explicitly list public and private fields for synthetic non-financial example |
| Signature assumptions | Classical today; PQ roadmap | Track independently reviewed signature conformance separately |
| Encryption assumptions | Provider roadmap | Use only established reviewed libraries and public test vectors |
| Proof assumptions | Provider roadmap | Document model vs cryptographic proof vs runtime evidence |
| Performance | No same-harness measurement obtained | Same harmless model workload, fixed hardware, published latency and memory, uncertainty |
| Network | Mainnet/devnet service reported by provider | EdgeNet support unknown; no live operation proposed |

No winner can be declared until both comparable implementations have measured evidence. If provider scope differs, publish the mismatch and avoid a head-to-head speed or security claim.

## Milestones

1. Record a public feature and trust-boundary matrix and synthetic input corpus.
2. Produce a reproducible offline evidence receipt for the non-financial example, clearly distinguishing mathematical and runtime checks.
3. Seek independent security/privacy review and verify provider capability using public documentation, without credentials or transactions.
4. Evaluate whether a partnership or separate research implementation is appropriate after comparing evidence.

Never collect personal data, private keys, actual payment data or non-public transaction history. Do not represent the catalog as a privacy system or publish private inputs.
