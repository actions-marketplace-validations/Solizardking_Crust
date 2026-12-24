#!/usr/bin/env python3
"""Shared constants, in bytes and compute units, with their sources.

Every other program in code/ imports this file. Each constant names where it
comes from; the labels follow ../EVIDENCE.md. Nothing here is measured by this
note; the programs only do arithmetic on these numbers."""

# Transaction size limits.
LEGACY_TX = 1_232        # legacy and v0; solana.com/upgrades/larger-transaction-sizes
V1_TX = 4_096            # v1, live on mainnet since epoch 1035 (2026-09-15); same page
V1_8K = 8_192            # SIMD-0742, targeted for January 2027 (proposal)
V1_12K = 12_288          # "12 KB", targeted for February 2027 (roadmap; we read 12 KB as 12,288)
LIMITS = (("legacy/v0", LEGACY_TX), ("v1 today", V1_TX), ("8 KB, SIMD-0742", V1_8K), ("12 KB, roadmap", V1_12K))

# Compute and memory limits (agave v3.1.8 program-runtime/src/execution_budget.rs).
MAX_CU_PER_TX = 1_400_000
STACK_FRAME = 4_096
MAX_HEAP = 256 * 1024

# Hash syscalls (sol_sha256, sol_keccak256, sol_blake3): base 85, then per slice
# max(mem_op_base_cost = 10, byte_cost(1) * len / 2). agave v3.1.8 syscalls/src/lib.rs.
HASH_BASE, MEM_OP_BASE = 85, 10

def hash_syscall_cu(*slice_lengths):
    return HASH_BASE + sum(max(MEM_OP_BASE, n // 2) for n in slice_lengths)

# SIMD-0579 Keccak-p1600 syscall, as charged by the draft agave implementation
# (anza-xyz/agave#17382, comment on SIMD-0579): 10 + 5 * rounds. Not active anywhere.
def keccak_p_cu(rounds=24):
    return 10 + 5 * rounds

# Signature schemes: (public key, signature) in bytes. FIPS 204/205 tables; FN-DSA
# padded format 666 (round-3 compressed max 752, pq-key-registry PROTOCOL.md).
SCHEMES = {
    "Ed25519": (32, 64),
    "FN-DSA-512": (897, 666),
    "ML-DSA-44": (1_312, 2_420),
    "ML-DSA-65": (1_952, 3_309),
    "ML-DSA-87": (2_592, 4_627),
    "SLH-DSA-128s": (32, 7_856),
    "SLH-DSA-128f": (32, 17_088),
}

# SIMD-0759 typed signer (merged 2026-12-17; solana.com/upgrades/post-quantum-transaction-signing):
# scheme byte + bump + key + signature.
TYPED_ED25519 = 1 + 64
TYPED_MLDSA44 = 1 + 1 + 1_312 + 2_420  # 3,734

# A v1 transaction's fixed bytes besides signatures, account keys and instruction
# data. Model: calibrated so that the pq-key-registry Update with the default key
# set comes to the 4,056 bytes that its PROTOCOL.md states (see tx_sizes.py).
V1_FIXED = 56

# Measured or published compute costs. Labels as in EVIDENCE.md.
CU = {
    "FN-DSA-512 certified sBPF verifier, 152-byte message (lean-svm PR #37)": 532_841,
    "FN-DSA-512, max over 30,000 fuzz cases (lean-svm PR #37)": 634_990,
    "Falcon-512 certified sBPF verifier, reference KAT (lean-svm PR #37)": 502_337,
    "bunker-mode SubmitApproved with FN-DSA CPI (LiteSVM)": 565_757,
    "ML-DSA-44 in-program verify, pq-key-registry Update (Mollusk, author-reported)": 1_338_000,
    "Falcon-512, Blueshift solana-falcon512, SHAKE256 (author-reported)": 175_000,
    "Falcon-512, Blueshift solana-falcon512, TurboSHAKE256 (author-reported)": 133_000,
    "Groth16 verify, Dark Protocol withdraw path (devnet)": 106_393,
    "Dark Protocol withdraw, max of four (devnet)": 130_826,
}

# alt_bn128 and Poseidon syscall prices (agave v3.1.8 execution_budget.rs).
BN_PAIR_FIRST, BN_PAIR_OTHER, BN_G1_MUL, BN_G1_ADD = 36_364, 12_121, 3_840, 334

def poseidon_cu(n_inputs):
    return 61 * n_inputs * n_inputs + 542
