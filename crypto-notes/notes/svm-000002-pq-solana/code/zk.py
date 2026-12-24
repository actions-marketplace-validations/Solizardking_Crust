#!/usr/bin/env python3
"""What BN254 proofs cost on Solana today, and how much larger the hash-based ones are.

Groth16 verification = one 4-pair pairing check plus one G1 multiplication and
addition per public input (syscall prices from agave v3.1.8). Published figures
for comparison: Light Protocol groth16-solana README (78,293 CU for 1 input,
108,762 for 8), Dark Protocol POSEIDON-COST.md (106,393 CU, devnet)."""
import math, sys
sys.dont_write_bytecode = True
from params import BN_PAIR_FIRST, BN_PAIR_OTHER, BN_G1_MUL, BN_G1_ADD, poseidon_cu, V1_TX, V1_8K

pairing = BN_PAIR_FIRST + 3 * BN_PAIR_OTHER
print(f"Groth16 syscall floor: pairing check {pairing:,} CU + {BN_G1_MUL + BN_G1_ADD:,} CU per public input")
for k, published in ((1, 78_293), (2, 82_704), (4, 91_448), (8, 108_762)):
    floor = pairing + k * (BN_G1_MUL + BN_G1_ADD)
    print(f"  {k} inputs: floor {floor:,}; Light Protocol end to end {published:,}; parsing and setup {published - floor:,}")
print(f"Poseidon syscall, 2 inputs: {poseidon_cu(2):,} CU; 12 inputs: {poseidon_cu(12):,} CU")
print("\nProof bytes on chain")
for name, size in (("Groth16, uncompressed G1+G2+G1", 64 + 128 + 64), ("Groth16, compressed", 32 + 64 + 32),
                   ("000012 hash-based final proof", 60_000), ("000012 hash-based proof for merging", 81_000),
                   ("Anza seed-knowledge STARK", 400_000)):
    print(f"  {name:38}{size:>9,} bytes; v1 writes to stage: {math.ceil(size / (V1_TX - 209)):>4}; 8 KB writes: {math.ceil(size / (V1_8K - 209)):>3}")
print("  This note has no measured Solana compute figure for a hash-based or lattice proof verifier.")
