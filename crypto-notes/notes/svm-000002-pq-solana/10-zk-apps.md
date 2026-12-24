# 10. Pairing-based applications

Solana programs verify Groth16 proofs with the `sol_alt_bn128_group_op` syscall (BN254 addition, multiplication and pairing) and hash with `sol_poseidon` over BN254's scalar field ([syscall reference](https://solana.com/developers/docs/core/programs/syscall-reference)). A Groth16 proof is 256 bytes, or 128 compressed, and verifies in about 100,000 CU. That is the cheapest succinct proof a Solana program can check, and the reason private pools, light clients and rollup bridges on Solana use it.

## What a pairing proof costs today

The syscall prices in [agave v3.1.8](https://github.com/anza-xyz/agave/blob/v3.1.8/program-runtime/src/execution_budget.rs) set a floor: a four-pair pairing check costs `36,364 + 3 × 12,121 = 72,727` CU, plus a G1 multiplication and addition, 4,174 CU, per public input. Against Light Protocol's published end-to-end figures ([code/zk.out](code/zk.out)):

| Public inputs | Syscall floor | Light Protocol | Parsing and setup |
|-:|-:|-:|-:|
| 1 | 76,901 | 78,293 | 1,392 |
| 8 | 106,119 | 108,762 | 2,643 |

So nearly all of the work is in the syscalls, which run natively. [Dark Protocol](https://github.com/Solizardking/Dark-Protocol)'s shielded SOL pool on devnet measured 106,393 CU for its Groth16 verify, and 124,803 to 130,826 CU for whole withdrawals ([POSEIDON-COST.md](https://github.com/Solizardking/Dark-Protocol/blob/main/dark-protocol/docs/POSEIDON-COST.md)). Its rehearsal also shows the other side of the price list: software Poseidon in sBPF cost more than 23,000 CU per hash, against 786 CU for a two-input `sol_poseidon` call.

## What breaks

A quantum attacker who can take discrete logarithms in BN254 can find the trapdoor of a Groth16 setup from its public parameters, and then prove anything. For a shielded pool, that means withdrawing funds it never deposited. Pairings also break any BLS signature check a program does with these syscalls.

Poseidon over BN254 is a hash, and survives with Grover-sized margins. So do the pool's note commitments and nullifiers, if they are Poseidon hashes. What fails is the proof.

## The replacement is larger, and has no syscall

Hash-based proofs (STARKs, FRI- or WHIR-based systems) are the post-quantum candidate. Lattice-based proofs are the other. Neither has a verifier priced by a Solana syscall, and this note has no measured compute figure for either in sBPF.

What we can count is bytes ([code/zk.out](code/zk.out)):

| Proof | Bytes | v1 writes | 8 KB writes |
|-|-:|-:|-:|
| Groth16, uncompressed | 256 | 1 | 1 |
| 000012's hash-based final proof | 60,000 | 16 | 8 |
| 000012's proof for merging | 81,000 | 21 | 11 |
| Anza's seed-knowledge STARK | ~400,000 | 103 | 51 |

A hash-based verifier mostly hashes, and Solana prices hashing well: about 100 CU per call to `sol_sha256` or `sol_blake3`, and 130 CU per Keccak-p permutation once SIMD-0579 is live. A verifier that makes 5,000 hash calls would spend about 500,000 CU on them. The open question is the rest: field arithmetic, which today runs in sBPF with no syscall for the small fields that these systems prefer, and the staging of tens of kilobytes ([Chapter 6](06-staging.md)).

## A note on recursion

000012's main lesson about proofs is that merging them recursively, with hashes, forces an assumption that the recursion is sound. A Solana program that verifies one proof per transaction does not merge proofs and so does not need that assumption. If it ever verifies a proof that itself verifies others, as a rollup bridge does, the assumption returns.

---

[Contents](README.md#contents) · Next: [Four ledgers](11-designs.md)
