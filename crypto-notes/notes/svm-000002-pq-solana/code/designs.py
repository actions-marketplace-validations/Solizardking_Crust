#!/usr/bin/env python3
"""Per-transaction costs of the four experimental SVM ledgers of chapter 11.

Each row is one transaction: its bytes, its compute units, and where each number
comes from. M = model (computed here), X = measured by someone and reported in a
source we name (see EVIDENCE.md for which are executable and which
author-reported), A = assumed. Run wots.py and slh_dsa.py first for their figures;
this program recomputes what it needs."""
import sys
sys.dont_write_bytecode = True
from params import *

def v1(ed_sigs, accounts, data, typed=0):
    return V1_FIXED + 64 * ed_sigs + 32 * accounts + data + typed

def v2_typed(accounts, data):  # one ML-DSA-44 typed signer as fee payer, no Ed25519 signature
    return V1_FIXED + 32 * accounts + data + TYPED_MLDSA44

def fits(size):
    return next((name for name, lim in LIMITS if size <= lim), "none")

def table(title, rows):
    print(title)
    print(f"  {'transaction':48}{'bytes':>7}  {'smallest limit':16}{'CU':>12}  sources")
    for name, size, cu, src in rows:
        print(f"  {name:48}{size:>7,}  {fits(size):16}{cu:>12}  {src}")
    print()

TRANSFER = 4 + 8  # System Program Transfer: discriminant u32 + lamports u64

# Design A: committed-key accounts (registry before the cutover, PQ-only after).
KEYSET, PROOF = 7, 64
pq_part = {s: KEYSET + 2 + 160 + SCHEMES[s][0] + (752 if s == "FN-DSA-512" else SCHEMES[s][1]) for s in ("FN-DSA-512", "ML-DSA-44")}
table("Design A. Committed-key accounts: an Ed25519 wallet registers a root of PQ keys before the cutover", [
    ("register (Transfer + Create), Ed25519", v1(1, 4, (TRANSFER + 1) + (1 + 32) + 6), "2,026-4,018", "bytes M; CU X (registry, Mollusk)"),
    ("update root, Ed25519 + ML-DSA-44 in program", 4_056, "~1,338,000", "bytes X (PROTOCOL.md), M agrees; CU X"),
    ("after cutover: transfer by FN-DSA-512 key in root", v1(0, 3, TRANSFER) + pq_part["FN-DSA-512"], "runtime", "bytes M; verification A (patched runtime)"),
    ("after cutover: transfer by ML-DSA-44 key in root", v1(0, 3, TRANSFER) + pq_part["ML-DSA-44"], "runtime", "bytes M; verification A (patched runtime)"),
])

# Design B: one-time hash vaults (Winternitz, n = 28).
wots_sig = {16: 59 * 28, 256: 30 * 28}
wots_cu = {16: "45,086 mean", 256: "389,803 mean"}
table("Design B. One-time hash vaults: every spend closes the vault and reopens the rest under a fresh key", [
    ("open vault, Ed25519 fee payer", v1(1, 3, TRANSFER + 1 + 32), "~3,000", "bytes M; CU A (one PDA derivation + transfer)"),
    ("split, w = 256, Ed25519 fee payer", v1(1, 5, 1 + 8 + wots_sig[256]), wots_cu[256], "bytes M; CU M (wots.py, syscalls only)"),
    ("split, w = 16, Ed25519 fee payer", v1(1, 5, 1 + 8 + wots_sig[16]), wots_cu[16], "bytes M; CU M (wots.py, syscalls only)"),
    ("split, w = 16, ML-DSA-44 typed fee payer", v2_typed(5, 1 + 8 + wots_sig[16]), wots_cu[16], "bytes M; fee payer per SIMD-0759"),
])

# Design C: typed-signer accounts (key-hash addresses that pay their own fees).
table("Design C. Typed-signer accounts: the address is a hash of an ML-DSA-44 key, and that key pays fees", [
    ("SOL transfer, one ML-DSA-44 signer", v2_typed(3, TRANSFER + 6), "native", "bytes M; SIMD-0759 says 362 bytes of message room"),
    ("token transfer (Token-2022 TransferChecked)", v2_typed(6, 10 + 7), "native", "bytes M; account count A"),
    ("two ML-DSA-44 signers (2-of-2 multisig)", v2_typed(4, 20) + TYPED_MLDSA44, "native", "bytes M"),
    ("FN-DSA-512 by CPI inside a typed-signer tx", v2_typed(4, 1 + 897 + 666 + 1 + 64), f"{532_841:,}", "bytes M; CU X (lean-svm PR #37)"),
])

# Design D: staged verification (witness in an account, checked in a later transaction).
write = lambda lim: lim - 209
table("Design D. Staged verification: write the witness to an account, then verify and execute", [
    ("stage SLH-DSA-128s: each of 3 writes", V1_TX, "~5,000", "bytes M (staging.py); CU A"),
    ("stage SLH-DSA-128s: 1 write once 8 KB is live", 7_856 + 209, "~5,000", "bytes M; CU A"),
    ("verify SLH-DSA-128s + execute", v1(1, 4, 1 + 32 + 64), "296,291 mean", "bytes M; CU M (slh_dsa.py, syscalls only)"),
    ("verify SLH-DSA-128f + execute (after 2-5 writes)", v1(1, 4, 1 + 32 + 64), "863,790 mean", "bytes M; CU M (slh_dsa.py)"),
    ("verify SLH-DSA-128s, ML-DSA-44 typed fee payer", v2_typed(4, 1 + 32 + 64), "296,291 mean", "bytes M; CU M"),
    ("stage ML-DSA-65 (1 write) then verify", v1(1, 4, 97), "unmeasured", "ML-DSA-44 alone is ~1,338,000 X"),
])
