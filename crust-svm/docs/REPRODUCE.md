# Reproducing the results

`scripts/check.sh` runs everything below and exits non-zero on any failure. No wallet, RPC endpoint,
key or deployment is involved.

| Step | Evidence it gives | Covers |
|---|---|---|
| `lake build` | The theorems hold, with the audited axioms | all programs, all admissible inputs |
| `lake test` | The frontend rejects bad programs; the checker rejects every one-bit change to an ELF; the prover rejects `sorry`, axioms and swapped programs | listed cases |
| `crust-svm verify f.crust f.so` | The specification is proved and the file is byte for byte what this compiler emits | one program, all admissible inputs |
| `crust-svm test f.crust` | No counterexample among the generated inputs | sampled inputs, source semantics |
| `harness replay` | The ELF and the source semantics agree in LiteSVM | sampled inputs, real runtime code |
| `harness increment` | `fixtures/increment.json` holds for the compiled counter | 12 cases |

Keep these apart when quoting results. A replay is not a proof, and a proof says nothing about
compute units or about what is deployed at an address. To compare with a deployed program, dump it,
strip any trailing zero padding, and pass it to `verify`.

The vector file records the SHA-256 of the ELF it was written for, and the harness refuses any other.
Vectors that leave an account below the rent-exempt minimum are reported as excluded, not passed.

Toolchain: Lean from `lean-toolchain`, Rust from `harness/rust-toolchain.toml`, dependencies from
`lake-manifest.json` and `harness/Cargo.lock`. Output is deterministic for a given compiler version.

No comparison with Lean-SVM, Crust or rustc has been run, so none is claimed.
