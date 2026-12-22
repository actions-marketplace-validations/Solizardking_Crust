---
id: four-stage-separation
category: verification
scope: all-crust-runs
verified_at: 2026-12-21
evidence: crust-onboarding-pin@41ac10e docs/language.md ("none of the emitted ELFs is a bytecode-level proof or a network deployment"); crust-onboarding-notes/pipeline.sh (checks receipt lean_proof.evidence.elf_sha256 against the ELF digest)
saves: prevents reporting a build or replay as a proof and the rework of re-running the right stage
---

# Separate build, runtime replay, scoped Lean proof, and deployment

Every Crust report gives four stages their own explicit status (`passed`, `failed`, or `not-run`):

1. **Build**: the compiler produced the artifact (record size and SHA-256).
2. **Runtime replay**: LiteSVM and/or Agave executed the fixtures, including rejection cases.
3. **Scoped Lean 4.36.0 exact-ELF proof**: the Lean kernel checked a certificate bound to these exact ELF bytes.
4. **Deployment**: whether anything was deployed (normally not run, and never without dev's OK).

Rules:

- A recognized hash (for example an ELF digest matching a baseline) is not a proof; it only shows the bytes are the expected bytes.
- A passing runtime receipt is not a proof; it shows the tested fixtures behaved as expected on that runner.
- A stage that did not run is reported as `not-run`, never implied to have passed.
