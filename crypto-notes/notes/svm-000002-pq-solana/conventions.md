# Terms and limits

## Terms

| Term | Meaning |
|-|-|
| CU | Compute units, Solana's metered unit of execution. A transaction may request at most 1,400,000. |
| sBPF | The bytecode Solana programs run as. Stack frames are 4,096 bytes; call depth 64; heap at most 256 KiB. |
| precompile | A native verifier (Ed25519, secp256k1, secp256r1) that runs outside sBPF; programs read its verdict. |
| syscall | A runtime function a program calls, priced in CU (hashes, curve operations, BN254, Poseidon). |
| PDA | Program-derived address: a hash of seeds and a program id, off the Ed25519 curve, with no secret key. |
| typed signer | A SIMD-0759 signature that starts with a scheme byte; for ML-DSA-44 it carries a bump, the key and the signature. |
| key-hash address | An address computed from a hash of a public key, rather than equal to the key. |
| registry root | The 32-byte root of a Merkle tree of PQ key hashes, bound to a wallet and its key set, stored by the PQ key registry. |
| cutover | In Design A, the slot from which Ed25519 alone no longer authorizes a wallet. No such slot is specified on Solana. |
| stage | In Design D, an account that collects a large witness over several transactions. |
| Q-day | The day a quantum computer can solve the discrete logarithm on Ed25519's curve. |
| model / measured / assumed | How a number in Chapter 11 was obtained: computed by a program in [code/](code/), reported by a run someone made, or taken as given. |

## Evidence labels

[EVIDENCE.md](EVIDENCE.md) puts every figure under one of four labels: **model proof**, **signature conformance**, **executable**, **author-reported**. "Model" in a cost table is not "model proof": a cost model is arithmetic in Python, a model proof is a Lean theorem.

## Limits used throughout

| Limit | Value | Status on 22 December 2026 | Source |
|-|-:|-|-|
| Legacy and v0 transaction | 1,232 bytes | live | [solana.com](https://solana.com/upgrades/larger-transaction-sizes) |
| v1 transaction (SIMD-0296, SIMD-0385) | 4,096 bytes | live on mainnet since epoch 1035, 2026-09-15 | same |
| SIMD-0742 | 8,192 bytes | proposal; targeted January 2027 | [roadmap](https://solana.com/news/solana-accelerates-post-quantum-roadmap-to-february-including-consensus) |
| "12 KB" | we take 12,288 bytes | roadmap line; targeted February 2027 | same |
| Compute per transaction | 1,400,000 CU | live | [agave v3.1.8](https://github.com/anza-xyz/agave/blob/v3.1.8/program-runtime/src/execution_budget.rs) |
| sBPF stack frame | 4,096 bytes | live | same |
| Hash syscall | 85 + Σ max(10, len/2) CU | live | [agave v3.1.8 syscalls](https://github.com/anza-xyz/agave/blob/v3.1.8/syscalls/src/lib.rs) |
| Keccak-p1600 syscall (SIMD-0579) | 10 + 5 × rounds CU | SIMD merged 2026-11-27; draft implementation; not active | [SIMD-0579](https://github.com/solana-foundation/solana-improvement-documents/pull/579) |
| BN254 pairing | 36,364 + 12,121 per extra pair CU | live | agave v3.1.8 |
| Poseidon | 61 n² + 542 CU | live | agave v3.1.8 |

## Sizes

| Scheme | Public key | Signature | Source |
|-|-:|-:|-|
| Ed25519 | 32 | 64 | RFC 8032 |
| FN-DSA-512 (Falcon-512) | 897 | 666 padded; 752 max compressed (round 3) | FIPS 206 draft; [registry PROTOCOL.md](https://github.com/solana-program/pq-key-registry/blob/main/docs/PROTOCOL.md) |
| ML-DSA-44 / 65 / 87 | 1,312 / 1,952 / 2,592 | 2,420 / 3,309 / 4,627 | FIPS 204 |
| SLH-DSA-128s / 128f | 32 / 32 | 7,856 / 17,088 | FIPS 205 |
| ML-KEM-512 / 768 / 1024 | 800 / 1,184 / 1,568 | ciphertext 768 / 1,088 / 1,568 | FIPS 203 |
| SIMD-0759 ML-DSA-44 typed signer | | 3,734 in all | [SIMD-0759 page](https://solana.com/upgrades/post-quantum-transaction-signing) |
| SIMD-0772 finalization vote | | 2,648 in 3 datagrams | [SIMD-0772](https://github.com/solana-foundation/solana-improvement-documents/blob/355a4619131b03f0960883db713b839f103fca63/proposals/0772-post-quantum-consensus-safety.md) |

## The v1 byte model

Our cost tables size a v1 transaction as 56 bytes, plus 64 per Ed25519 signature, 32 per account key, plus instruction data; a v2 transaction with typed signers adds each typed signature's length instead of 64. The 56 is calibrated on the registry's `Update` (4,056 bytes stated); the model then gives its `Close` as 4,024 and 4,056 bytes against 4,025 and 4,057 stated. It ignores per-instruction overhead beyond the first instruction, so it can understate multi-instruction transactions by a few bytes each.
