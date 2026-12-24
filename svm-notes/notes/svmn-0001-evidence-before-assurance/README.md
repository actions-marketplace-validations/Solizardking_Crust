# SVMN-0001: Evidence before assurance

**Status:** evidence index, not a new proof.

Research question: how should a Solana developer distinguish what a Crust artifact demonstrates from what remains assumed?

At pinned Crust revision [f18c3b9](https://github.com/Solizardking/Crust/tree/f18c3b9d52cb24682b25b6aef60cf01b5607dce7), the repository contains:

- [Example programs](https://github.com/Solizardking/Crust/blob/f18c3b9d52cb24682b25b6aef60cf01b5607dce7/examples/programs/README.md): introductory, unaudited programs.
- [Program-proof receipt collection](https://github.com/Solizardking/Crust/blob/f18c3b9d52cb24682b25b6aef60cf01b5607dce7/verify/receipts/program-proofs.json): compiled-program checker results, under its stated sBPF model, Z3 and runtime assumptions.
- [Research snapshot provenance](https://github.com/Solizardking/Crust/blob/f18c3b9d52cb24682b25b6aef60cf01b5607dce7/SYNC_PROVENANCE.md): pinned upstream sources and selected tree identities. This establishes provenance, not proof validity.

These references were located, not independently replayed for this note. A reviewer should verify the exact revision, read the receipt limitations and reproduce a benign sample from source using the repository's documented entry point. Report the new check separately from the original receipt.

No production-security claim follows from this index. The first five proposed bounties refine this evidence discipline.
