# crypto-notes

This repo contains rough notes and working ideas related to cryptography research. Unless otherwise specified, these notes are presented “as is”, without warranty of any kind. By sharing these unpolished working ideas, we hope to advance discussion of cryptography. Pull requests and issues will not be accepted.

The contents are dual-licensed under [MIT](LICENSE-MIT) or [CC0 1.0](LICENSE-CC0). Third-party material in a note, such as published test vectors, keeps its own license.

## SVM notes

The `notes/svm-*` series covers Solana and the SVM: [svm-000001: Post-quantum authorization on Solana](notes/svm-000001-solana-pq-authorization/README.md), [svm-000002: Exploring post-quantum cryptography through Solana](notes/svm-000002-pq-solana/README.md) and [svm-000003: A post-quantum key vault for Solana](notes/svm-000003-pq-key-vault/README.md). Unlike the notes above, it takes submissions: each one carries a [Crust](https://github.com/Solizardking/Crust) spec proved in Lean and an evidence ledger that separates model proofs, signature conformance and executable results. See [CONTRIBUTING-SVM.md](CONTRIBUTING-SVM.md).

## Independent fork contributions

- [Solana post-quantum readiness: from research to reproducible experiments](notes/solana-pq-readiness-clawd.md) — Solana CLAWD's Bunker Mode, Clawd Wallet provenance, and reported Quantum Readiness challenge results. Independent research contribution; not an upstream Anthropic publication or endorsement.

## Research roadmap

- [Candidate svm-000004: independent evidence and review](research/svm-000004-evidence-roadmap/README.md) — pinned claim index and research milestones; not a new verified SVM note or production release.
