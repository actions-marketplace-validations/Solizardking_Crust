# Contribute an SVM crypto note

Crust is a proof-oriented language and toolchain. The independent SVM research series in [Solizardking/crypto-notes](https://github.com/Solizardking/crypto-notes) welcomes evidence-based Solana research. It is inspired by Anthropic's crypto-notes format, not an official Anthropic submission process or endorsement.

The canonical [contribution guide](https://github.com/Solizardking/crypto-notes/blob/366282d873142195e0a968872a1540cfb7052a14/CONTRIBUTING-SVM.md) and [current guide](https://github.com/Solizardking/crypto-notes/blob/main/CONTRIBUTING-SVM.md) are maintained in that repository. This page is a Crust-oriented companion, not a replacement.

Crust also has its own notes folder, [`svm-notes/`](../svm-notes/README.md), numbered `SVMN-NNNN`. The checklist below is for the independent series.

## Contribution checklist

- Choose the next available `svm-NNNNNN` note identifier and describe one precise research question.
- State claims, assumptions, scope and the trusted base. Separate model proofs, signature conformance, executable evidence and author-reported observations.
- Include a Crust specification and its Lean-checked receipt for each spec, as required by the source repository's current submission rules. Crust's newer Z3 program prover is distinct: it does not replace that requirement.
- Provide a reproducible evidence ledger, exact reference versions, artifact digests and review instructions. Missing checks are not passes.
- Identify signature scheme versions precisely; do not conflate Falcon round-3 with pre-standard FN-DSA.
- Keep all examples synthetic and test-only. No private keys, credentials, live authority changes or real-fund custody. Do not reproduce security findings against live programs; use the private reporting route.
- Submit your note to the independent SVM series for review. The original upstream crypto-notes repository has a different contribution policy.

Crust's language and tools are now Apache 2.0; see [LICENSING.md](../LICENSING.md) for the exact split. Third-party research and vectors retain their original terms.

## SVM research collection

Canonical snapshot: [crypto-notes revision 366282d](https://github.com/Solizardking/crypto-notes/tree/366282d873142195e0a968872a1540cfb7052a14).

| Work | Source and evidence | Scope |
| --- | --- | --- |
| svm-000001 | [Note](https://github.com/Solizardking/crypto-notes/blob/366282d873142195e0a968872a1540cfb7052a14/notes/svm-000001-solana-pq-authorization/README.md), [evidence](https://github.com/Solizardking/crypto-notes/blob/366282d873142195e0a968872a1540cfb7052a14/notes/svm-000001-solana-pq-authorization/EVIDENCE.md) | Authorization policy and migration constraints; model proof is not signature enforcement. |
| svm-000002 | [Note](https://github.com/Solizardking/crypto-notes/blob/366282d873142195e0a968872a1540cfb7052a14/notes/svm-000002-pq-solana/README.md), [evidence](https://github.com/Solizardking/crypto-notes/blob/366282d873142195e0a968872a1540cfb7052a14/notes/svm-000002-pq-solana/EVIDENCE.md) | Survey of Solana cryptography and four experimental ledger models. Not a protocol proposal or quantum-readiness claim. |
| svm-000003 | [Note](https://github.com/Solizardking/crypto-notes/blob/366282d873142195e0a968872a1540cfb7052a14/notes/svm-000003-pq-key-vault/README.md), [evidence](https://github.com/Solizardking/crypto-notes/blob/366282d873142195e0a968872a1540cfb7052a14/notes/svm-000003-pq-key-vault/EVIDENCE.md) | Unaudited, undeployed PQ vault research; model obligations and local tests have different scopes. |
| CLAWD readiness research | [Note](https://github.com/Solizardking/crypto-notes/blob/366282d873142195e0a968872a1540cfb7052a14/notes/solana-pq-readiness-clawd.md) | Bunker Mode, wallet provenance, Dark Protocol and reported test-network challenge experiments. |
| Candidate svm-000004 | [Roadmap](https://github.com/Solizardking/crypto-notes/blob/366282d873142195e0a968872a1540cfb7052a14/research/svm-000004-evidence-roadmap/README.md), [evidence index](https://github.com/Solizardking/crypto-notes/blob/366282d873142195e0a968872a1540cfb7052a14/research/svm-000004-evidence-roadmap/evidence-index.json) | Independent review roadmap, not a completed note or new proof. |

The links pin the entire referenced note trees and their evidence, keeping the canonical source authoritative. No third-party code, proof scripts, keys or artifacts are copied or executed here. This catalog does not independently verify any reported result.

## Crust research tools

- [Research note format](crypto-notes.md): the evidence profile and receipt labels.
- [Research Lab](../research/lab/README.md): published replay scope and independent reproduction guide.
- [SVM research profile](svm-crypto-research.md) and [PQ conformance](pq-conformance.md): scope and provenance.
- [Program language](write-a-program.md) and [program proofs](program-proofs.md): the distinct Z3-backed developer preview.

The existing note gate is still Lean-based. A separate secure local review is required before executing any contributed proof or code. Tests are not an audit.
