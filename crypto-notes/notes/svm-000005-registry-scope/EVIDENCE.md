# Evidence ledger

Labels: **model proof**, **signature conformance**, **executable**, **author-reported**. See [svm-000001's EVIDENCE.md](../svm-000001-solana-pq-authorization/EVIDENCE.md) for what each one means. This note's own receipt was generated and re-verified on 2026-12-23.

## Model proof

| Claim | Where | Checked |
|-|-|-|
| The registry model (register, replace, remove) has 25 theorems: signer and PDA required, only the owner's record changes, lamports conserved, remove refunds exactly the deposit, records stay deposit-backed | The PqRegistry Lean model, as recorded in [svm-000001](../svm-000001-solana-pq-authorization/README.md) | `lake build` on Lean 4.36.0, as reported there; not rerun for this note |
| The mutation-scope rule — the owner mutates with no PQ proof, a PQ proof alone never mutates, and the outcome does not depend on the PQ-validity input (`owner_needs_no_pq_proof`, `pq_proof_alone_never_mutates`, `pq_validity_is_irrelevant`) | [`spec/registry_scope.crust`](spec/registry_scope.crust), [`receipts/registry_scope.receipt.json`](receipts/registry_scope.receipt.json) | `crust prove` and `crust verify`, 3 of 3, Lean 4.36.0, with kernel replay; each obligation depends only on the `propext` axiom |

## Signature conformance

| Claim | Vectors (URL and SHA-256) | Implementation and version |
|-|-|-|
| None claimed by this note. The registry verifies no signature of any kind; that absence is the subject of the note | — | — |

## Executable

| Figure | Value | Where it ran | Program id or transaction |
|-|-|-|-|
| Registry stores public-key commitments; Register, Replace, Remove mutations are Ed25519-authorized | Recorded Dec 22, 2026 | Solana mainnet | `4Qsunqiug2kSojoMWPPtnfShe7U3M3KiWmnBWPBrDkig`, as recorded in [svm-000001's EVIDENCE.md](../svm-000001-solana-pq-authorization/EVIDENCE.md) and the [evidence index](../../research/svm-000004-evidence-roadmap/evidence-index.json) entry `registry` (artifact SHA-256 `b0808be9a05a93c75ba270f90b47245cacabec06a1d10edfdf101de00fe7855d`) |
| ML-DSA-65 scheme id `0x0021` present in registry source and Lean model, absent from the deployed program | Source/model only; no deployment | — | [solana-os-pq PR #37](https://github.com/Solizardking/solana-os-pq/pull/37); the mainnet upgrade is a separate Squads-approved step that has not happened |

## Author-reported (receipt pending)

| Claim | Why no receipt yet |
|-|-|
| None | Every claim this note makes itself carries a receipt above; the rest cite records in svm-000001 and the evidence index |
