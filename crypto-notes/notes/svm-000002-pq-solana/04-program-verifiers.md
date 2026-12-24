# 4. Signature checks inside programs

Until a scheme is native, a program must verify it in sBPF. The limits are hard: 1,400,000 CU per transaction, 4,096-byte stack frames, a heap of at most 256 KiB, and a call depth of 64 ([agave v3.1.8 `execution_budget.rs`](https://github.com/anza-xyz/agave/blob/v3.1.8/program-runtime/src/execution_budget.rs)).

The curve verifiers that programs use today are free by comparison. The Ed25519, secp256k1 and secp256r1 [precompiles](https://solana.com/docs/core/programs/precompiles) run as native code, and a program reads their verdict from the instructions sysvar.

## What fits, measured

| Verifier | Compute | Label |
|-|-|-|
| FN-DSA-512, Lean-specified, certified sBPF ([lean-svm PR #37](https://github.com/aeyakovenko/lean-svm/pull/37)) | 532,841 CU, 152-byte message; 634,990 max over 30,000 fuzz cases | executable |
| Falcon-512, same PR | 502,337 CU on a reference KAT; 589,637 max | executable |
| Falcon-512, Blueshift [`solana-falcon512`](https://github.com/blueshift-gg/solana-falcon512), prepared key | ~175,000 CU (SHAKE256), ~133,000 (TurboSHAKE256) | author-reported |
| ML-DSA-44, `solana-ml-dsa` crate, in the registry's `Update` | ~1,338,000 CU | author-reported |
| RustCrypto `ml-dsa` 0.1.2, `slh-dsa` 0.2.0, `fn-dsa-vrfy` 0.4.0, unmodified | all fail in LiteSVM at 1.4M CU and 256 KiB heap | executable ([bunker-mode](https://github.com/Solizardking/bunker-mode/blob/main/MEASUREMENTS.md)) |

The unmodified crates fail on the stack before the compute. `cargo-build-sbf` estimated a 156,608-byte frame for `ml-dsa` verify, 16,064 for `slh-dsa` and 6,464 for `fn-dsa-vrfy`, against a limit of 4,096. A verifier for Solana has to be written for it: no large arrays on the stack, keys decoded in place, the NTT in fixed buffers. The certified FN-DSA program in PR #37 is 10,872 bytes and runs with no heap.

The two FN-DSA rows differ by a factor of three to four. Part is the hash: the certified program carries its own unrolled Keccak-f[1600] in sBPF, and Blueshift reports a quarter less with TurboSHAKE. Part may be the price of a verifier written for proof rather than speed; we have not measured where the difference goes.

## A verifier for ML-DSA leaves no room

ML-DSA-44 at about 1,338,000 CU uses 96% of a transaction's budget. The registry's own note: "the verification leaves little room for other instructions". ML-DSA-65 and -87 have larger matrices and would not fit at all, though we have no measurement. So for ML-DSA, a program-level check is practical only when the runtime does it (SIMD-0759) or when the work is split across transactions ([Chapter 6](06-staging.md)).

## Hash-based verification is cheap in compute

A hash syscall costs 85 CU plus, per input slice, the larger of 10 and half its length in bytes ([agave v3.1.8 `syscalls/src/lib.rs`](https://github.com/anza-xyz/agave/blob/v3.1.8/syscalls/src/lib.rs)). That is about 100 CU for one hash of a 28-byte chain value, and `sol_sha256`, `sol_keccak256` and `sol_blake3` are priced alike.

So we counted the hash calls that FIPS 205 verification makes, drawing digits as FIPS 205 does, and priced each as one `sol_sha256` call with three slices ([code/slh_dsa.py](code/slh_dsa.py)):

| | Signature | Hash calls, mean | Syscall CU, mean | Max | Share of 1.4M at the max |
|-|-:|-:|-:|-:|-:|
| SLH-DSA-SHA2-128s | 7,856 | 2,123 | 296,291 | 334,435 | 24% |
| SLH-DSA-SHA2-128f | 17,088 | 6,203 | 863,790 | 923,541 | 66% |

This is a model. It counts only the syscalls, not the program around them, and no such verifier has been measured here. The author reports 377,146 CU for an SLH-DSA simulation in a readiness challenge, with no receipt yet ([EVIDENCE.md](EVIDENCE.md#author-reported)). Even so, the conclusion is robust to a factor of two: for SLH-DSA-128s on Solana, the bytes are the constraint, not the compute.

## The Keccak-p syscall

[SIMD-0579](https://github.com/solana-foundation/solana-improvement-documents/pull/579), merged on 27 November 2026, adds a syscall for the Keccak-p[1600] permutation. A draft Agave implementation ([anza-xyz/agave#17382](https://github.com/anza-xyz/agave/pull/17382)) charges `10 + 5 × rounds`, which is 130 CU for the full 24 rounds. It has no feature gate yet.

Where does it help? Not for Winternitz chains of short values: one call of `sol_keccak256` on 28 bytes costs 99 CU, less than a raw permutation ([code/wots.out](code/wots.out)). It helps where a verifier runs a sponge over many blocks: SHAKE for Falcon's hash-to-point, SHAKE128 and SHAKE256 for ML-DSA's matrix expansion and challenge, SHAKE for SLH-DSA's SHAKE parameter sets. Programs that today compute Keccak-f in sBPF, as both measured FN-DSA verifiers and the ML-DSA crate do, are the ones it could speed up. How much is open until someone measures a verifier rebuilt on it.

## What breaks

- **Precompile-style composition.** The curve precompiles verify a signature in one instruction and let any program read the verdict. In-program PQ verifiers are reached by CPI instead, at 1,000 CU per invocation plus the verifier, and CPI instruction data is capped separately from the transaction; PR #37's FN-DSA instruction is 1,564 bytes plus context and message, which fits CPI but not a legacy transaction.
- **Composability within one transaction.** A 532,841-CU check leaves about 867,000 CU, so one transaction can do two FN-DSA checks, not three.
- **Upgrade authorities.** A verifier program is only as strong as whoever can upgrade it. Blueshift's Winternitz README warns of exactly this.

---

[Contents](README.md#contents) · Next: [One-time hash vaults](05-one-time-vaults.md)
