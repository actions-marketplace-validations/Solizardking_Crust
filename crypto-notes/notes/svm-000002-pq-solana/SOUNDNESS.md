# Soundness

The Lean theorems of this note concern four models of authorization rules, and Lean's kernel accepts each from the three standard axioms. Nothing is proved about any program, validator, signature scheme or hash function. The cost figures are arithmetic over published constants and measurements; none is a new measurement on Solana.

- **The rules** of the four designs are proved in Lean, in the forms listed in the [proof index](lean-index.md).
- **The cryptography** under them is assumed: unforgeability of the signature schemes, and preimage and collision resistance of the hashes.
- **The match** between our functions and the systems they describe (the PQ key registry, SIMD-0759, Blueshift's vault, a staging program) rests on reading their documents. No refinement is proved.
- **No design** has a security level, classical or quantum, as a whole.

## Claims

| Word | Meaning |
|-|-|
| proved | A named obligation that Lean 4.36.0's kernel accepts, with axioms only `propext`, `Quot.sound`, `Classical.choice`, recorded in a receipt that `crust verify` re-checks. |
| computed | Output of a Python program in [code/](code/), committed and rerun by `check.sh`. |
| measured | A run someone made on LiteSVM, Mollusk or devnet, as reported in a named source. |
| assumed | A hypothesis, numbered A1 to A7 below. |
| trusted | A tool or document whose fault would void a claim, numbered T1 to T6 below. |

| Claim | Word | Rests on |
|-|-|-|
| Design A's rule: no classical-only spend after the cutover; late roots refused; Ed25519-only updates never move the root | proved | A1, A2, A4, T1, T2 |
| Design B's rule: one spend per vault along any run; checksum step for two digits | proved | A3, T1, T2 |
| Design C's rule: no Ed25519 signature for a key-hash address; no cross-address replay; fees only after authorization; lamports conserved | proved | A1, A2, T1, T2 |
| Design D's rule: only the signed digest executes, once, after all chunks, never after a later write | proved | A1, A2, A3, T1, T2 |
| The four rules describe the systems named in Chapter 11 | argued (by reading) | T5 |
| Byte counts of Chapter 11 | computed | A5, T4, T5 |
| SLH-DSA and Winternitz compute | computed, syscalls only | A6, T3, T4 |
| FN-DSA, Falcon, ML-DSA-44, Groth16 compute | measured by others | T6 |
| Solana is not called quantum-ready here | stated | |

## Assumptions

- **A1. Signatures are unforgeable.** ML-DSA-44, FN-DSA-512, SLH-DSA and Winternitz, against quantum attackers, at their stated levels. In the models, `sig_ok` / `pq_ok` / `mldsa_ok` can be true only for the key holder. FN-DSA (FIPS 206) is a draft.
- **A2. Hashes bind.** SHA-256 in key-hash addresses and Merkle roots, and the message digest in Design D, are collision resistant; in the models, equal digests mean equal messages and `key_hashes_to_addr` / `in_root` are true only for the committed key.
- **A3. One-time keys are used once by the signer's choice too.** Design B proves the vault refuses a second spend. It does not stop a wallet from signing two different messages with one key before either lands; that leaks the key and is the wallet's failure, not the rule's.
- **A4. A cutover slot exists and every validator applies it.** No such slot is specified on Solana. Design A also assumes the runtime is patched to honour roots, as the registry's documentation sketches.
- **A5. The v1 byte model.** 56 fixed bytes plus signatures, keys and data; within one byte of the registry's three stated sizes. Multi-instruction transactions may be understated by a few bytes per instruction.
- **A6. A hash-syscall verifier costs close to its syscalls.** The SLH-DSA and Winternitz compute figures count only hash syscall charges. A real program adds parsing, copying and control flow. One author-reported SLH-DSA simulation took 377,146 CU against our 296,291 mean.
- **A7. Illustrative parameters.** The validator counts in [code/network.py](code/network.py) (500, 1,000, 1,500) are illustrations, not Solana's validator count. "12 KB" is taken as 12,288 bytes.

## Trusted base

- **T1. Lean 4.36.0's kernel** and the three standard axioms.
- **T2. The Crust toolchain's translation** of each `.crust` spec to the Lean model recorded in its receipt. The model is in the receipt (`model_module`) and can be read; Crust's `u64` checked arithmetic becomes unbounded `Nat` in Lean, a gap its documentation names. Our only subtractions are guarded by hypotheses.
- **T3. Python 3's `hashlib`** for the Winternitz self-check, and our reading of FIPS 205's verification algorithm in `slh_dsa.py`, which counts calls rather than computing them.
- **T4. The constants in [code/params.py](code/params.py)**, each copied from a named source: Agave v3.1.8's `execution_budget.rs` and `syscalls/src/lib.rs`, FIPS 203–205, and the documents cited beside each value.
- **T5. The documents we model**, read on 22 December 2026: the PQ key registry's PROTOCOL.md, SIMD-0759's upgrade page, SIMD-0772 at commit `355a461`, Blueshift's vault README. They may change.
- **T6. Third-party measurements**, listed under [author-reported and executable](EVIDENCE.md). Rows marked executable were run by the cited source; this note did not rerun them.

## Running the checks

    ./check.sh

runs `python3 code/check.py` (seven programs, about a second; each output must match its committed `.out`), then for each spec `crust check`, `crust prove` and `crust verify` (about a minute in all on one core), then `scripts/check_svm_note.py`, which checks structure and scans for `sorry`, `admit`, `native_decide` and added axioms. It needs Python 3.10+, Lean 4.36.0 on `PATH`, and `crust` or `CRUST=/path/to/crust`.
