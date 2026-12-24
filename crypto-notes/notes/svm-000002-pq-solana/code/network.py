#!/usr/bin/env python3
"""Signatures in shreds and votes: what a post-quantum signature costs on the wire.

Shred layout from the Solana protocol specification (chapter 9): a chained data
shred is 1,203 bytes, of which 88 are headers, 32 a chained root and 20 per Merkle
proof entry (6 for a 32+32 FEC set); the leader's 64-byte Ed25519 signature over
the FEC set's Merkle root is repeated in every shred. Votes: SIMD-0772 fragments."""
import sys
sys.dont_write_bytecode = True
from params import SCHEMES

SHRED, HEADERS, CHAINED, PROOF = 1_203, 88, 32, 6 * 20
base = SHRED - HEADERS - CHAINED - PROOF  # data capacity with the 64-byte signature inside the headers
print("Ledger data per 1,203-byte data shred if the per-shred signature grows")
for name in ("Ed25519", "FN-DSA-512", "ML-DSA-44", "SLH-DSA-128s"):
    sig = SCHEMES[name][1]
    cap = base - (sig - 64)
    print(f"  {name:13} sig {sig:>6,}: " + (f"{cap:,} bytes of data, {cap / base:.0%} of today's" if cap > 0 else "does not fit"))
print("  Quantumglow drops the per-shred signature for one signed block commitment; this table is why.")

frag = [76 + 1_080, 76 + 1_080, 76 + 260]
vote = sum(frag)
print(f"\nSIMD-0772 post-quantum finalization vote: 3 datagrams of {frag} bytes = {vote:,} bytes per validator per finalized slot")
print("  Alpenglow certificate today: one 192-byte BLS aggregate plus a bitmap of 1 bit per validator.")
print("  Raw ML-DSA-44 votes a node receives per finalized slot, for an illustrative validator count N:")
for n in (500, 1_000, 1_500):
    per_slot = n * vote
    print(f"    N = {n:>5,}: {per_slot / 1e6:5.2f} MB per slot; at one slot per 400 ms, {per_slot * 8 / 0.4 / 1e6:6.1f} Mbit/s;"
          f" BLS certificate {192 + (n + 7) // 8:,} bytes")
