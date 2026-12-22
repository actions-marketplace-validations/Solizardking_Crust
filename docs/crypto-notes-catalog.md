# Solana CLAWD crypto-notes research catalog

This catalog integrates the four independent research branches in Solizardking/crypto-notes into Crust's research navigation. It records their pinned source revisions and how each research topic relates to existing Crust capabilities. It is not a copy of the upstream Anthropic repository or its executable tools. No change to wallet, chain, signer, or custody behavior is made.

## Branch inventory (2026-12-22)

| Fork branch | Pinned source | Crust integration | Scope |
|---|---|---|---|
| clawd/solana-pq-research-note | [a3aca8b](https://github.com/Solizardking/crypto-notes/tree/a3aca8b995c61dc431abd360ba5c3e9b0e8fba6e) ([PR 1](https://github.com/Solizardking/crypto-notes/pull/1)) | [SVM research profile](svm-crypto-research.md), [PQ conformance](pq-conformance.md), PQai evidence | Reported research and devnet receipts; no custody certification |
| clawd/dark-protocol-research-reference | [d3d424b](https://github.com/Solizardking/crypto-notes/tree/d3d424b94acfc424114f1287a6215bfe115d70d7) ([PR 2](https://github.com/Solizardking/crypto-notes/pull/2)) | [SVM privacy research](svm-crypto-research.md#privacy-research-dark-protocol) | Abstract commitments, accounting and proof boundaries, not live shielding |
| svm-notes | [4d43b13](https://github.com/Solizardking/crypto-notes/tree/4d43b13bb1338ffbd820b20a3808b505461c51ef) ([PR 3](https://github.com/Solizardking/crypto-notes/pull/3)) | [Crust note tooling](crypto-notes.md), [hybrid authorization research](../examples/crypto-notes/svm-hybrid-pq-authorization/README.md), [PR 176](https://github.com/Solizardking/Crust/pull/176) | Source/model and scoped executable correspondence; not a deployed verifier |
| svm-000002-pq-solana | [b1a6091](https://github.com/Solizardking/crypto-notes/tree/b1a60912b6aabaf3415281659319c42f20f03d27) ([PR 4](https://github.com/Solizardking/crypto-notes/pull/4)) | [13-chapter research note](https://github.com/Solizardking/crypto-notes/tree/b1a60912b6aabaf3415281659319c42f20f03d27/notes/svm-000002-pq-solana), [Crust SVM research profile](svm-crypto-research.md) | Reported model proofs and cost models; integration of executable research remains a separate review |

The fork main revision [5c2cfc1](https://github.com/Solizardking/crypto-notes/tree/5c2cfc1a981292b143621d52bbeaed450d6b591b) contains the first two notes. The latter two branches are stacked research proposals at the time of this catalog; their inclusion here does not merge those proposals or independently validate their results.

## Research tracks

### PQ authorization

Research question: can a versioned authorization policy retain its intended properties during crypto-agility? Track source/model obligations, cryptographic conformance results, and measured executable behavior independently. Crust's gate evaluates policy evidence; it is not itself a PQ signature verifier.

### Standards conformance

Use pinned published vectors for ML-DSA and SLH-DSA. Treat Falcon round-3 and pre-standard FN-DSA as separate formats. Unsupported, skipped and unrun cases are not passes. See [PQ conformance](pq-conformance.md) and [shared evidence](../evidence/README.md).

### Solana runtime and research constraints

The second SVM note covers addresses, transaction signatures, program verification, network authentication, consensus, confidentiality and proof-system assumptions. Its four model designs and seven cost-model experiments are research artifacts. The source reports 20 Lean obligations; the catalog does not independently replay them or claim native implementation. Verify all numerical claims against the cited chain version and workload.

### Privacy and interoperability

Keep accounting, confidentiality, authorization and finality distinct. Dark Protocol and Zcash references do not imply a production or post-quantum bridge. Crust's [Solana–Zcash research scope](solana-zcash-research.md) defines separate model, conformance and implementation evidence milestones.

### Devnet readiness

[PQai results v2](https://github.com/Solizardking/pqai/pull/28) reports 10/10 official challenges passed and seven successful public devnet receipts. These are a dated snapshot from a dedicated test identity, not proof of mainnet readiness. Link exact receipt provenance rather than repeating an unsupported general security claim.

## Review and future integration

- Maintain one source of truth per note and pin its revision; avoid importing duplicate fork history, third-party code, workflows or keys.
- Preserve the original license and attribution; upstream references are independent of Crust's licensing and imply no endorsement.
- Use `solana-evidence/v1` for new shared records; retain separate classes for model proofs, signature checks and executable behavior. Evidence records cannot authorize transactions.
- Add only scoped defensive research fixtures after provenance review and ordinary local tests using public test inputs. Keep unsupported claims explicit; record toolchain, source revision and artifact digest.
- Close the model-to-execution gap with independent checking in isolated local fixtures, before considering any deployment. No deployment, transfers, live bridge, or signer changes are part of this catalog.
