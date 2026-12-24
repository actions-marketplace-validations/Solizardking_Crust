#!/usr/bin/env python3
"""How many transactions it takes to stage a witness that is larger than one.

Model: each write transaction carries limit - 209 bytes of witness, the
overhead that bunker-mode's MEASUREMENTS.md reports (1,023 of 1,232 bytes;
3,887 of 4,096). A final transaction checks the staged witness. Every write is
paid for by an Ed25519 fee payer unless SIMD-0759 typed signers are used."""
import math, sys
sys.dont_write_bytecode = True
from params import LIMITS, SCHEMES, TYPED_MLDSA44

OVERHEAD = 209
WITNESSES = [(f"{s} signature", SCHEMES[s][1]) for s in ("ML-DSA-65", "ML-DSA-87", "SLH-DSA-128s", "SLH-DSA-128f")]
WITNESSES += [
    ("bunker-mode 3-of-3 signatures", 11_831),
    ("17 x ML-DSA-65 (000001's 17-of-25 list)", 17 * 3_309),
    ("Anza seed-knowledge proof, ~400 kB", 400_000),
    ("000012 hash-based final proof, 60 kB", 60_000),
]
print("Write transactions to stage a witness (payload per write = limit - 209 bytes)")
print(f"  {'witness':42}{'bytes':>9}" + "".join(f"{n:>17}" for n, _ in LIMITS))
for name, size in WITNESSES:
    cells = "".join(f"{math.ceil(size / (lim - OVERHEAD)):>17,}" for _, lim in LIMITS)
    print(f"  {name:42}{size:>9,}{cells}")
print("\nWith an ML-DSA-44 typed fee payer on every write (SIMD-0759), payload = limit - 209 - (3,734 - 64)")
for n, lim in LIMITS[1:]:
    room = lim - OVERHEAD - (TYPED_MLDSA44 - 64)
    print(f"  {n:16} {room:>6,} bytes per write" + ("" if room > 0 else "  (no room)"))
