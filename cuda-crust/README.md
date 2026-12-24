# CUDA × Crust research lane

This is the canonical home for Crust GPU research, not a native CUDA compiler release. The external [cuda-Crust fork](https://github.com/Solizardking/cuda-Crust/tree/42786cc8aaf83bbaa2dafc9eedb1a82eb366f88e) preserves NVIDIA CUDA Rust source history. Its project-level Apache 2.0 license and upstream third-party notices remain in force; no NVIDIA endorsement is implied.

## Four research tracks

- **CUDA-01: GPU integer kernel parity.** Synthetic, exact arithmetic with independent CPU oracle and explicit device-run status.
- **CUDA-02: Bounded numerical equivalence.** A small numerical kernel with declared domain, checker-backed bounds and separately reported sampling.
- **CUDA-03: PTX artifact provenance.** Pinned source, compiler, target and deterministic same-host artifact comparison.
- **CUDA-04: Crust-to-GPU research bridge.** A limited typed arithmetic model with an explicitly scoped translation correspondence.

## Evidence requirements

Each track uses the SVM Notes evidence schema where applicable. Record source and artifact identities, toolchain and device, exact reproduction instructions, proof versus runtime comparison, limitations, and independent review. CPU-only evidence must not be presented as GPU execution. No real funds, paid hardware, network execution, or autonomous trading; no new cryptographic scheme.

Pin: [upstream.json](upstream.json). The two upstream model families remain distinct: cuda-oxide SIMT and cutile-rs Tile.

The four published bounty tracks total 1 SOL in owner-approved commitments: [CUDA-01](https://github.com/Solizardking/Crust/issues/363), [CUDA-02](https://github.com/Solizardking/Crust/issues/364), [CUDA-03](https://github.com/Solizardking/Crust/issues/365), [CUDA-04](https://github.com/Solizardking/Crust/issues/366). Request maintainer activation before starting. No escrow, activation or payment is implied by this README.
