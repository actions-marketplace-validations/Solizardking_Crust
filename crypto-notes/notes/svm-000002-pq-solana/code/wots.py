#!/usr/bin/env python3
"""A plain Winternitz one-time signature, run on the host to count hash calls.

This is a model of the hash work a Solana vault program would do, not a vault.
Chains use SHA-256 truncated to n bytes as a stand-in for the truncated Keccak-256
that Blueshift's vault uses; on Solana sol_sha256 and sol_keccak256 are priced
alike, so the compute estimate does not depend on the choice. Keys come from a
fixed test seed. Nothing here is a secure implementation."""
import hashlib, math, random, sys
sys.dont_write_bytecode = True
from params import hash_syscall_cu, keccak_p_cu, LIMITS

def params(n, w):
    lw = int(math.log2(w))
    len1 = math.ceil(8 * n / lw)
    len2 = math.floor(math.log2(len1 * (w - 1)) / lw) + 1
    return len1, len2

def H(x, n):
    return hashlib.sha256(x).digest()[:n]

def digits(msg_hash, n, w):
    lw = int(math.log2(w))
    len1, len2 = params(n, w)
    bits = int.from_bytes(msg_hash, "big")
    total = 8 * len(msg_hash)
    d = [(bits >> (total - lw * (i + 1))) & (w - 1) for i in range(len1)]
    c = sum(w - 1 - x for x in d)
    cd = [(c >> (lw * (len2 - 1 - i))) & (w - 1) for i in range(len2)]
    return d + cd

def chain(x, steps, n):
    for _ in range(steps):
        x = H(x, n)
    return x

def keygen(seed, n, w):
    L = sum(params(n, w))
    sk = [H(seed + i.to_bytes(2, "big"), n) for i in range(L)]
    pk = [chain(s, w - 1, n) for s in sk]
    return sk, H(b"".join(pk), 32)

def sign(sk, msg, n, w):
    return [chain(s, d, n) for s, d in zip(sk, digits(H(msg, n), n, w))]

def verify(sig, msg, pk_hash, n, w):
    calls = 1  # message hash
    ends = []
    for s, d in zip(sig, digits(H(msg, n), n, w)):
        ends.append(chain(s, w - 1 - d, n))
        calls += w - 1 - d
    calls += 1  # compress the chain ends to the 32-byte key hash
    return H(b"".join(ends), 32) == pk_hash, calls

rng = random.Random(20261222)
print("Winternitz one-time signatures: size, and hash calls to verify over 1,000 random messages")
print(f"  {'n':>3}{'w':>5}{'chains':>8}{'sig bytes':>11}{'mean calls':>12}{'max calls':>11}{'CU, mean':>10}{'CU, max':>9}   fits")
for n, w in ((28, 16), (28, 256), (32, 16), (16, 16)):
    sk, pkh = keygen(b"svm-000002 test seed", n, w)
    L = sum(params(n, w))
    calls = []
    for _ in range(1_000):
        msg = rng.randbytes(72)  # vault id, amount, two recipient addresses
        ok, c = verify(sign(sk, msg, n, w), msg, pkh, n, w)
        assert ok
        bad, _ = verify(sign(sk, msg, n, w), msg + b"x", pkh, n, w)
        assert not bad
        calls.append(c)
    chain_cu = hash_syscall_cu(n)
    # Per verify: message hash (72-byte input), chain steps, one hash over all ends.
    def cu(c):
        return hash_syscall_cu(72) + (c - 2) * chain_cu + hash_syscall_cu(L * n)
    mean = sum(calls) / len(calls)
    sig = L * n
    fits = ", ".join(name for name, lim in LIMITS if sig + 300 <= lim)
    print(f"  {n:>3}{w:>5}{L:>8}{sig:>11,}{mean:>12.0f}{max(calls):>11,}{cu(mean):>10,.0f}{cu(max(calls)):>9,}   {fits}")
print("  CU counts sol_sha256/sol_keccak256 syscall charges only (85 + max(10, len/2) per call); program overhead is not counted.")
print("  'fits' leaves 300 bytes for signature, keys and the rest of the transaction (assumption).")
print(f"\nOne chain step: hash syscall on {28} bytes = {hash_syscall_cu(28)} CU; one Keccak-p1600 permutation under SIMD-0579's draft price = {keccak_p_cu()} CU.")
print("  So for short chain steps the existing hash syscall is already cheaper; SIMD-0579 matters for sponge-heavy verifiers (Falcon, ML-DSA, SLH-DSA).")
