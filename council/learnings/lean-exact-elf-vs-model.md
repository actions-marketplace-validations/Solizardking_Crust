---
id: lean-exact-elf-vs-model
category: verification
scope: lean-proof
verified_at: 2026-12-21
evidence: crust-onboarding-pin@41ac10e DEVELOPER-PREVIEW.md ("An abstract Lean theorem does not establish compiler correctness or deployed behavior."); lean-toolchain pins leanprover/lean4:v4.36.0; crust-onboarding-notes/pipeline.sh requires lean_proof.kernel_checked and lean_proof.evidence.elf_sha256 == ELF digest
saves: prevents overclaiming a model theorem as a proof about the shipped bytes
---

# A Lean model theorem is not an exact-ELF proof

- A theorem about an abstract model (for example token or transition semantics) says nothing by itself about the bytes of a compiled ELF.
- Call something a scoped exact-ELF proof only when Lean 4.36.0 kernel-checked a certificate and that certificate's recorded ELF digest equals the SHA-256 of the exact artifact in the report.
- If the refinement from the model to the exact ELF was not checked, report the model result as a model theorem and the exact-ELF stage as `not-run`.
- Even an exact-ELF proof is scoped to what the certificate states; it is not a deployment or a network result.
