# Fictional exit-accounting assurance exercise

This is original, stand-alone, fictional unit bookkeeping. It is not reBase source, protocol behavior, deployed-byte correspondence, a review of reBase authorities, or a proof of live/financial exit liveness. No real SOL, wallet, signing, network, CPI, or deployment is modeled or executed. It demonstrates how independently scoped proof receipts can express assumptions and conservation.

Observed local run, Dec 26 2026 ET:
- Crust 0.1.0, compiler hash `f9ef37227143f10508c03384b0e5c53a73ae6c1fc527ba34dd3841debbf8c57e`, Z3 5.5.0: 13/13 written rules and source/compiled-byte correspondence proved over 53 paths and 826 queries. 1,096-byte ELF SHA-256 `88dbcb6599b8134f906656b40c7faeec4940836fc7e8f693f6db5621df50367a`; repeat receipt verification matched.
- Lean 4.36.0: 5 theorems accepted; separately kernel-replayed with leanchecker exit 0. `returned_conservation` uses propext; `return_delta` uses propext and Quot.sound; other three are axiom-free. Lean is an abstract natural-number model; no Lean refinement proof of the ELF.

Model assumptions: single initialized record, no real value; the return operation's accounting preconditions are the model's invariant and authorization. Its success says nothing about network access, availability, external resources, governance, actual protocol custody or safety.

Reproduce using the listed Crust and Lean toolchains:

    crust program exit_bookkeeping.crust --out-dir build
    crust program exit_bookkeeping.crust --receipt build/exit_bookkeeping.proof.json
    lean -o ExitBookkeeping.olean ExitBookkeeping.lean
    LEAN_PATH=. leanchecker ExitBookkeeping

Do not use this exercise as deployment advice or a safety certificate. The independent documentary review of reBase's published claims remains pending in issue #820.

The ELF is not committed here; regenerate it with the compiler, then compare against the recorded hash. Other committed file hashes are in SHA256SUMS.
