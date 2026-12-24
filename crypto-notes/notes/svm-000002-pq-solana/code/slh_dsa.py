#!/usr/bin/env python3
"""Hash calls to verify SLH-DSA-SHA2 (FIPS 205), and what they cost as Solana hash syscalls.

Counts follow FIPS 205's verification algorithm: one H_msg, for each of k FORS
trees one F on the leaf and a hash per auth-path level, one T_k on the FORS
roots, then for each of d layers the WOTS+ chain completions (one F per step),
one T_len, and h' tree hashes. WOTS digits are drawn as FIPS 205 draws them,
from random message bytes, with the checksum. Prices: each F/H/T call as one
sol_sha256 with slices (PK.seed padded to 64 bytes, compressed ADRS 22 bytes,
message). Program overhead is not counted."""
import math, random, sys
sys.dont_write_bytecode = True
from params import hash_syscall_cu, SCHEMES, MAX_CU_PER_TX

SETS = {  # n, h, d, h', a, k
    "SLH-DSA-128s": (16, 63, 7, 9, 12, 14),
    "SLH-DSA-128f": (16, 66, 22, 3, 6, 33),
}

def wots_steps(rng, n):
    len1, len2 = 2 * n, 3
    d = [rng.randrange(16) for _ in range(len1)]
    c = sum(15 - x for x in d) << 4  # FIPS 205 shifts csum left by 4 for lg_w = 4
    cd = [(c >> s) & 15 for s in (12, 8, 4)]  # base_2b of the 2-byte checksum, first len2 digits
    return sum(15 - x for x in d + cd), len1 + len2

rng = random.Random(205)
print("SLH-DSA-SHA2 verification: hash calls and hash-syscall compute, 2,000 random signatures")
for name, (n, h, d, hp, a, k) in SETS.items():
    F = hash_syscall_cu(64, 22, n)
    Hc = hash_syscall_cu(64, 22, 2 * n)
    totals, cus = [], []
    for _ in range(2_000):
        calls = 1
        cu = hash_syscall_cu(2 * n, 64)  # H_msg over R, PK and a short message digest
        calls += k * (1 + a) + 1
        cu += k * (F + a * Hc) + hash_syscall_cu(64, 22, k * n)
        for _ in range(d):
            steps, L = wots_steps(rng, n)
            calls += steps + 1 + hp
            cu += steps * F + hash_syscall_cu(64, 22, L * n) + hp * Hc
        totals.append(calls)
        cus.append(cu)
    mean_c, mean_cu = sum(totals) / len(totals), sum(cus) / len(cus)
    print(f"  {name}: signature {SCHEMES[name][1]:,} bytes; calls mean {mean_c:,.0f}, max {max(totals):,};"
          f" CU mean {mean_cu:,.0f}, max {max(cus):,}; {max(cus) / MAX_CU_PER_TX:.0%} of 1.4M at the max")
print(f"  per-call prices: F {hash_syscall_cu(64, 22, 16)} CU, H {hash_syscall_cu(64, 22, 32)} CU")
