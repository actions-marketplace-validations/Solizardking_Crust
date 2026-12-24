#!/usr/bin/env python3
"""Which signatures fit in which Solana transaction, in bytes.

Model: a v1 transaction is V1_FIXED + 64 per Ed25519 signature + 32 per account
key + instruction data. Run to print the tables that chapters 3, 6 and 11 use."""
import sys
sys.dont_write_bytecode = True
from params import *

def v1_size(ed_sigs, accounts, ix_data, typed=()):
    return V1_FIXED + 64 * ed_sigs + 32 * accounts + ix_data + sum(typed)

# Calibration against pq-key-registry PROTOCOL.md (default key set, 3 schemes).
AUTH = 1_312 + 2_420 + 4          # pk, signature, lifetime: 3,736
KEYSET = 1 + 2 * 3                 # 7
PROOF = 2 * 32                     # compact proof of leaf 0 for 3 keys
update = v1_size(1, 3, 1 + 32 + AUTH + KEYSET + PROOF)
close_self = v1_size(1, 3, 1 + AUTH + KEYSET + PROOF)
close_other = v1_size(1, 4, 1 + AUTH + KEYSET + PROOF)
print("Calibration against pq-key-registry PROTOCOL.md (stated: Update 4,056; Close 4,025; Close elsewhere 4,057)")
print(f"  model: Update {update:,}; Close {close_self:,}; Close elsewhere {close_other:,}")

print("\nOne signature with its public key, against each limit (bytes; '-' = does not fit)")
print(f"  {'scheme':14}{'pk+sig':>8}" + "".join(f"{n:>18}" for n, _ in LIMITS))
for name, (pk, sig) in SCHEMES.items():
    need = pk + sig
    cells = "".join(f"{(str(lim - need) + ' left') if need <= lim else '-':>18}" for _, lim in LIMITS)
    print(f"  {name:14}{need:>8,}{cells}")

print("\nSIMD-0759 v2 transaction with one ML-DSA-44 typed signer as fee payer")
for n, lim in LIMITS[1:]:
    print(f"  {n:16} message room {lim - TYPED_MLDSA44:,} bytes")
print(f"  typed ML-DSA-44 signer: {TYPED_MLDSA44:,} bytes, {TYPED_MLDSA44 / 64:.1f} times an Ed25519 signature")

print("\nRegistry spend after Q-day (PROTOCOL.md: key_set + 2 + 160 + pk + sig), default key set")
for name in ("FN-DSA-512", "ML-DSA-44", "SLH-DSA-128s"):
    pk, sig = SCHEMES[name]
    if name == "FN-DSA-512":
        sig = 752  # round-3 compressed maximum, as the registry commits round-3 Falcon
    need = KEYSET + 2 + 160 + pk + sig
    fits = ", ".join(n for n, lim in LIMITS if need <= lim)
    print(f"  {name:13} {need:>6,} bytes; fits: {fits or 'none'}")
