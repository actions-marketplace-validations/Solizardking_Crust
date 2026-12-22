# SVM cryptography research profile (v1)

This independent Crust profile brings the research-note method to Solana Virtual Machine (SVM) development: define a narrow question, record sources and assumptions, use public standards and synthetic fixtures, distinguish kinds of evidence, and reproduce results before making a claim.

## Relation to Anthropic and Zcash

[Anthropic crypto-notes](https://github.com/anthropics/crypto-notes/tree/a9d52cd52f439085d5bcb306a8c318cd258878e9) is a pinned research reference, not a dependency or endorsement. Its README identifies preliminary material under MIT/CC0 with third-party exceptions. Individual upstream notes and tools have not been validated for compatibility here. Do not run upstream executables or adapt offensive research workflows. The independent [Solana CLAWD note](https://github.com/Solizardking/crypto-notes/pull/1) records Solana-specific progress and limitations.

Crust already has a [Zcash model](../chains/examples/zcash_spend.crust) with abstract value conservation and nullifier discipline. Those model claims do not establish Sapling security. SVM differs in its account ownership, program-controlled authority, instruction layout and execution resource constraints; it needs an explicit Solana specification, not a port of a shielded-pool algorithm.

## Existing defensive building blocks

| Layer | Existing Crust entry point | Evidence scope |
| --- | --- | --- |
| Specifications | [Language](language.md), [chain models](crust-toolchain.md) | Parsed and type-checked source; Lean obligations are model statements |
| Standard signature conformance | [PQ Crust](pq-crust.md), [publisher attestations](pq-artifact.md) | Detached offline ML-DSA-44 checks through a pinned provider, not network authorization |
| Registry policy | [Registry intent fixtures](pq-crust.md#clawd-pq-key-registry-intents) | Shared synthetic conformance; unsupported algorithms must remain unsupported |
| Artifact correspondence | [Verifier](verify-artifact.md) | Exact artifact and declared ABI; symbolic proof only where supported |
| Cost evidence | [Benchmarks](crust-bench.md), [CU report](cu-report.md) | Local measured compute versus static estimates; report separately |
| Wallet and custody assumptions | [Bunker V2](https://github.com/Solizardking/bunker-mode/blob/323067a54389c5009a6b0805c9bc0228d0184648/docs/BUNKER-V2.md), [Clawd Wallet WASM provenance](https://github.com/Solizardking/clawd-wallet/blob/93031f6e50e7473cdc16cd881fd11e846ef4b286/public/bunker/PROVENANCE.md) | Experimental external references; not an integration into custody |

## Privacy research: Dark Protocol

[Dark Protocol, pinned README](https://github.com/Solizardking/Dark-Protocol/blob/3538189308429e3d39e19aa1378d7d8a6eeba004/README.md) describes an alpha Solana note-pool, wallet SDK and TEE-agent workspace. It reports a devnet rehearsal and a source-level deposit-binding proof under explicit callee and target-semantics assumptions. The broader verification and production release gates are not satisfied. These are repository-reported results, not a fresh independent replay.

Use it as a reference for abstract conservation, note-binding, consent and evidence scope in the SVM research profile. Privacy, integrity, proof-system assumptions and post-quantum authorization are distinct; a shielded balance or classical zero-knowledge proof does not establish PQ protection. Do not copy or execute custody, shielding or transaction workflows. The profile does not change the protocol, deploy anything or claim mainnet readiness.

## A common evidence record

New records use [`solana-evidence/v1`](../evidence/README.md), one format shared with PQai. It records the question, source commit, evidence kind, exact signature format, file hashes and limits. `authorization` is always `false`. A valid record isn't a verdict, and a missing test isn't a pass.

The older [svm-crypto-research-v1.schema.json](svm-crypto-research-v1.schema.json) stays only so its existing [example](svm-crypto-conformance.example.json) can still be read.

## Parameter-set conformance matrix

The [conformance record](../evidence/records/pq-signature-conformance.json) records coverage without turning test metadata into an authorization decision. Compare only like-for-like algorithm variants and encodings.

| Parameter set | Crust's current scope | Separate reference evidence |
| --- | --- | --- |
| ML-DSA-44 (FIPS 204) | Offline detached and artifact signature checks using the pinned provider | PQai NIST ACVP key-generation fixtures and signature replay |
| ML-DSA-65/87 (FIPS 204) | No new Crust verifier support | PQai reference key-generation fixtures |
| SLH-DSA-SHA2-128s / SHAKE-128s (FIPS 205) | Unsupported in the Crust registry verifier | PQai reference key-generation fixtures and signature vectors |
| `falcon-round3` and `fn-dsa-draft-0.4.0` | Two schemes, both unsupported in the Crust registry verifier; each has its own [conformance track](pq-conformance.md) and refuses the other's keys | PQai round-3 key-pair KAT evidence; distinct draft-path fixtures |

Reference source: [PQai pinned compatibility documentation](https://github.com/Solizardking/pqai/blob/7bf752ec4063e3aa2681c25663952c3875b7fac2/docs/PQ-REGISTRY-V1-COMPAT.md). Public NIST vectors are identified in the reference project. These are reported upstream results, not new independent reruns; key-generation coverage does not establish verification conformance.

## Initial research queue

1. Use standard published signature conformance vectors and the existing local tests to document supported parameter sets.
2. Specify independently checkable abstract authorization and asset accounting invariants over synthetic data. Clearly label each model and all assumptions.
3. Compare local replay evidence with matching artifact digests only when the compiler and verifier support that exact program shape.
4. Review cryptographic agility, user consent, recovery, isolation, and release provenance. Maintain distinct evidence for confidentiality, integrity, authorization and finality.

No production private keys, real funds, live target security tests, deployment, exploitation workflows or agent-controlled signing are part of this profile. Public MCP remains a compiler/inspection interface; it is not expanded to execute this research.

## Reproduction of existing checks

From an authorized local Crust checkout, use the commands documented in [PQ Crust](pq-crust.md#local-reproduction), [offline artifact attestations](pq-artifact.md), and the [verification workflow](verification-workflow.md). Only run trusted pinned dependencies. Report individual results, toolchain versions, hashes and unsupported cases. These commands are references to existing checks, not newly run results.

## Review gate

A maintainer must review provenance, licensing, standards, evidence, scope and limitations independently before any proposed executable integration. Retain original third-party licensing. No upstream or wallet code is imported by this profile.
