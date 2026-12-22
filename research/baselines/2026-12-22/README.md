# SVM research baseline | December 22, 2026

Independent Solana CLAWD research release candidate. This is an immutable reference bundle, not software enabling custody, an audited release, or a claim of quantum readiness. It links the original artifacts at exact commits rather than duplicating source or executable material. The [manifest](manifest.json) records the full Git blob IDs verified by reading each artifact at its pinned revision. Git blob IDs identify the source files; they are not SHA-256 hashes of deployed programs.

## Research outcomes

- SVM-000001: four initial model obligations; the later experimental gate reports 8/8 source-model obligations and 512/512 local correspondence fixtures.
- SVM-000002: thirteen chapters, four experimental ledger designs and twenty reported Lean obligations.
- SVM-000003: merged exploratory vault research; not deployed, no independent audit. Local tests and model statements are not proof of safe custody.
- PQai: all ten official challenge passes reported in the December 22 snapshot; seven successful devnet receipts. Leaderboard scores and transaction receipts are distinct.
- Registry provenance: separate devnet (77,896 bytes) and mainnet (78,280 bytes) rebuilds match the respective recorded on-chain artifacts. Upgradeability remains a separate trust assumption.
- Published signature vectors: ML-DSA and SLH-DSA results distinguish run and skipped cases; Falcon round-3 and pre-standard FN-DSA have separate tracks. FN-DSA final-standard conformance remains pending.
- Cross-chain research: v2 models failure and conditional recovery; no live bridge, custody or native Zcash executable claim.
- Crust #180/#185 harden proof verdicts. Previously recorded verdicts require fresh independent replay; this bundle does not re-certify them.
- Crust #183 documents the registry/gate integration gap. Keep authorization unsupported.

## Immutable evidence index

| Repository | Pinned artifact | Git blob (prefix) |
|---|---|---|
| Crust | [docs/crypto-notes.md](https://github.com/Solizardking/Crust/blob/459bf86abbf14938e57417f63b99aa71a4ca49e7/docs/crypto-notes.md) | `aab6d40dbd3e` |
| Crust | [evidence/records/pq-signature-conformance.json](https://github.com/Solizardking/Crust/blob/459bf86abbf14938e57417f63b99aa71a4ca49e7/evidence/records/pq-signature-conformance.json) | `589f676d3df5` |
| Crust | [evidence/records/pq-stack-link.json](https://github.com/Solizardking/Crust/blob/459bf86abbf14938e57417f63b99aa71a4ca49e7/evidence/records/pq-stack-link.json) | `e57091c1ed38` |
| Crust | [examples/crypto-notes/svm-hybrid-pq-authorization/results/receipt.json](https://github.com/Solizardking/Crust/blob/459bf86abbf14938e57417f63b99aa71a4ca49e7/examples/crypto-notes/svm-hybrid-pq-authorization/results/receipt.json) | `975cbe1b7e79` |
| Crust | [chains/bridge/receipts/solana_zcash_bridge_v2.receipt.json](https://github.com/Solizardking/Crust/blob/459bf86abbf14938e57417f63b99aa71a4ca49e7/chains/bridge/receipts/solana_zcash_bridge_v2.receipt.json) | `9673c4e8d279` |
| Crust | [docs/pq-stack-review.md](https://github.com/Solizardking/Crust/blob/459bf86abbf14938e57417f63b99aa71a4ca49e7/docs/pq-stack-review.md) | `b5c1ebfb5b10` |
| pqai | [challenges/quantum-readiness/results-2026-12-22-v2.json](https://github.com/Solizardking/pqai/blob/a2ab3272a45ad99f379db6ab3ad5aaec05b13e95/challenges/quantum-readiness/results-2026-12-22-v2.json) | `2af844bc8bf3` |
| crypto-notes | [notes/svm-000001-solana-pq-authorization/README.md](https://github.com/Solizardking/crypto-notes/blob/ab05d6365095cbf2b73c7dd4328b21a41ed59f8f/notes/svm-000001-solana-pq-authorization/README.md) | `75e0706043f4` |
| crypto-notes | [notes/svm-000002-pq-solana/README.md](https://github.com/Solizardking/crypto-notes/blob/e875f3822d4cababbfe7146e015c495a0e35e15f/notes/svm-000002-pq-solana/README.md) | `2f7f71b7bcc9` |
| pqai | [evidence/records/registry-devnet.json](https://github.com/Solizardking/pqai/blob/ac49080e7093abee0281d1511be52acf9a39f56d/evidence/records/registry-devnet.json) | `d5b2157f4942` |
| solana-os-pq | [receipts/mainnet/index.json](https://github.com/Solizardking/solana-os-pq/blob/a93aed9e6e9232028c3474a5408da7dd1060c41f/receipts/mainnet/index.json) | `735761ab4eed` |
| crypto-notes | [notes/svm-000003-pq-key-vault/README.md](https://github.com/Solizardking/crypto-notes/blob/ac79674015c97e0bd99c8f47e5ab2f3f5c5dc190/notes/svm-000003-pq-key-vault/README.md) | `34210246e231` |
| crypto-notes | [notes/svm-000003-pq-key-vault/EVIDENCE.md](https://github.com/Solizardking/crypto-notes/blob/ac79674015c97e0bd99c8f47e5ab2f3f5c5dc190/notes/svm-000003-pq-key-vault/EVIDENCE.md) | `60bad8a7bcba` |
| Crust | [docs/solana-zcash-bridge-model-v2.md](https://github.com/Solizardking/Crust/blob/459bf86abbf14938e57417f63b99aa71a4ca49e7/docs/solana-zcash-bridge-model-v2.md) | `8bc848f3ac8f` |

## Independent review checklist

1. Verify the manifest links and full Git blob IDs; distinguish source identity from the artifact's claimed SHA-256.
2. Review the theorem statements, trusted assumptions, scope and toolchain versions. Recheck the historical model proofs with the hardened kernel and independent axiom audit in an isolated, resource-limited research environment. Review any submitted proof source before execution. Record each replay result individually; missing checks remain unresolved.
3. Compare published signature-vector results against the exact format, provider version and parameter set. Do not convert keys or relax verification.
4. Review source-to-artifact reproduction and the recorded slot/cluster identity independently. A matching deployed hash establishes provenance, not correctness. Keep any optional public RPC checks read-only.
5. Assess the registry/gate interface, finality/recovery assumptions and custody risks independently. Do not promote local research fixtures to production.
6. Confirm the hosted Studio revision and its wallet-free editing/checking/compile workflow, without submitting keys or deploying any program.

## Status and reproduction boundaries

The original project repositories contain their respective research documentation and local reproduction procedures. Begin with the pinned docs above; use public test fixtures only and follow source licensing. This catalog has verified file availability and source identities but has not executed the proof or cryptographic tests, independently reproduced program builds, or audited the work. Do not publish a new proof verdict based on the catalog alone.

Record independent review findings as a separate dated evidence artifact including reviewer, scope, exact revision, results, assumptions and failures. No transaction authorization, private keys, real funds, signing, deployment, or production changes are authorized by this release candidate.
