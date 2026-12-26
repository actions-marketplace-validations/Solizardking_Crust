#!/usr/bin/env python3
"""Independent exact-integer reference for the 48 SolanaBench-style workloads.

Clean-room implementation written from the publicly documented workload
semantics of Mycelium SolanaBench v0.1.0 (tag commit recorded in manifest.json).
No upstream source, harness, binary or data file is included or imported.

Everything here is offline arithmetic over fictional integer inputs:
no wallets, RPC, transactions, program IDs or funds.

Usage:
    python3 research/solanabench-race/reference.py            # print summary JSON
    python3 research/solanabench-race/reference.py --vectors  # also print corpus hash inputs
"""
from __future__ import annotations

import hashlib
import json
import sys

SEED = 20261221
COUNT = 10000
U64_MAX = (1 << 64) - 1

# Ten hand-picked ordinary inputs, in order, followed by deterministic inputs.
HAND_PICKED = [
    [1, 1, 1, 0],
    [10000, 10000, 10000, 10000],
    [333, 30, 1, 1],
    [334, 30, 1, 0],
    [1000, 30, 1, 0],
    [1, 10000, 10000, 1],
    [10000, 1, 1, 9999],
    [4095, 4096, 4097, 0],
    [9999, 9999, 1, 10000],
    [1, 2, 3, 4],
]

# Eight invalid numeric inputs (domain rejections).
DOMAIN_REJECTIONS = [
    [0, 1, 1, 0],
    [1, 0, 1, 0],
    [1, 1, 0, 0],
    [10001, 1, 1, 0],
    [1, 10001, 1, 0],
    [1, 1, 10001, 0],
    [1, 1, 1, 10001],
    [U64_MAX, 1, 1, 0],
]

# Six malformed account or instruction cases, each applied to HAND_PICKED[0].
MALFORMED_REJECTIONS = ["short", "missing", "readonly", "unsigned", "wrongOwner", "length"]

MASK64 = U64_MAX


def _ceil_div(a: int, b: int) -> int:
    return -(-a // b)


WORKLOADS: list[tuple[str, str]] = [
    ("Arithmetic", "sum"),
    ("Arithmetic", "multiply"),
    ("Arithmetic", "divide"),
    ("Arithmetic", "remainder"),
    ("Arithmetic", "distance"),
    ("Arithmetic", "ceil_div"),
    ("Bits", "and_mask"),
    ("Bits", "or_mask"),
    ("Bits", "toggle"),
    ("Bits", "select_bits"),
    ("Bits", "update_mask"),
    ("Bits", "low12"),
    ("Ordering", "minimum"),
    ("Ordering", "maximum"),
    ("Ordering", "cap_sum"),
    ("Ordering", "floor_sub"),
    ("Ordering", "above_limit"),
    ("Ordering", "equal"),
    ("Trading", "amm_out"),
    ("Trading", "fee_floor"),
    ("Trading", "fee_ceil"),
    ("Trading", "after_fee"),
    ("Trading", "impact_bps"),
    ("Trading", "gross_up"),
    ("Allocation", "share_floor"),
    ("Allocation", "share_ceil"),
    ("Allocation", "vesting"),
    ("Allocation", "residual"),
    ("Allocation", "credit"),
    ("Allocation", "interest"),
    ("Statistics", "mean3"),
    ("Statistics", "weighted_mean"),
    ("Statistics", "norm2"),
    ("Statistics", "moving_average"),
    ("Statistics", "midpoint"),
    ("Statistics", "squared_difference"),
    ("Risk", "utilization"),
    ("Risk", "healthy"),
    ("Risk", "shortfall"),
    ("Risk", "haircut"),
    ("Risk", "coverage_bps"),
    ("Risk", "escrow"),
    ("Runtime math", "priority_fee"),
    ("Runtime math", "cu_headroom"),
    ("Runtime math", "fits_budget"),
    ("Runtime math", "epoch_index"),
    ("Runtime math", "slot_in_epoch"),
    ("Runtime math", "padded_bytes"),
]


def oracle(name: str, x: int, y: int, z: int, v: int) -> int:
    """Exact result for a valid input. Division is floor division."""
    if name == "sum":
        return x + y
    if name == "multiply":
        return x * y
    if name == "divide":
        return x // y
    if name == "remainder":
        return x % y
    if name == "distance":
        return abs(x - y)
    if name == "ceil_div":
        return _ceil_div(x, y)
    if name == "and_mask":
        return x & y
    if name == "or_mask":
        return x | y
    if name == "toggle":
        return x ^ y
    if name == "select_bits":
        return (x & z) | (y & (~z & MASK64))
    if name == "update_mask":
        return (v & (~y & MASK64)) | (x & y)
    if name == "low12":
        return x & 4095
    if name == "minimum":
        return min(x, y)
    if name == "maximum":
        return max(x, y)
    if name == "cap_sum":
        return min(z, x + y)
    if name == "floor_sub":
        return 0 if x >= v else v - x
    if name == "above_limit":
        return 1 if z < x + y else 0
    if name == "equal":
        return 1 if x == y else 0
    if name == "amm_out":
        return x * y // (x + z)
    if name == "fee_floor":
        return x * y // 10000
    if name == "fee_ceil":
        return _ceil_div(x * y, 10000)
    if name == "after_fee":
        return x - x * y // 10000
    if name == "impact_bps":
        return 10000 * x // (y + x)
    if name == "gross_up":
        return _ceil_div(x * 10000, y)
    if name == "share_floor":
        return x * y // z
    if name == "share_ceil":
        return _ceil_div(x * y, z)
    if name == "vesting":
        return x * y // z if y < z else x
    if name == "residual":
        return x % y
    if name == "credit":
        return x + v
    if name == "interest":
        return v * (10000 + y) // 10000
    if name == "mean3":
        return (x + y + z) // 3
    if name == "weighted_mean":
        return (x * y + v * z) // (y + z)
    if name == "norm2":
        return x * x + y * y + z * z
    if name == "moving_average":
        return (x + 3 * v) // 4
    if name == "midpoint":
        return (x + y) // 2
    if name == "squared_difference":
        return (x - y) ** 2
    if name == "utilization":
        return 10000 * x // (z + y)
    if name == "healthy":
        return 1 if 10000 * z <= x * y else 0
    if name == "shortfall":
        return 0 if v >= x + y else x + y - v
    if name == "haircut":
        return x * (10000 - y) // 10000
    if name == "coverage_bps":
        return 10000 * v // x
    if name == "escrow":
        return 0 if v < x else x
    if name == "priority_fee":
        return _ceil_div(x * y, 1000000)
    if name == "cu_headroom":
        return 0 if x >= y else y - x
    if name == "fits_budget":
        return 1 if z >= x + y else 0
    if name == "epoch_index":
        return v // y
    if name == "slot_in_epoch":
        return v % y
    if name == "padded_bytes":
        return _ceil_div(x, 8) * 8
    raise KeyError(name)


def in_domain(vec: list[int]) -> bool:
    x, y, z, v = vec
    return 1 <= x <= 10000 and 1 <= y <= 10000 and 1 <= z <= 10000 and 0 <= v <= 10000


def corpus(count: int = COUNT) -> list[list[int]]:
    """Hand-picked inputs first, then sha256(seed/index) derived inputs."""
    if not 10 <= count <= COUNT:
        raise ValueError("count must be 10..10000")
    vectors = [list(v) for v in HAND_PICKED]
    while len(vectors) < count:
        digest = hashlib.sha256(f"{SEED}/{len(vectors)}".encode("ascii")).digest()
        word = lambda i: int.from_bytes(digest[4 * i : 4 * i + 4], "little")
        vectors.append([1 + word(0) % 10000, 1 + word(1) % 10000, 1 + word(2) % 10000, word(3) % 10001])
    return vectors


def vector_hash(vectors: list[list[int]]) -> str:
    """SHA-256 of the compact JSON encoding of the corpus."""
    return hashlib.sha256(json.dumps(vectors, separators=(",", ":")).encode("ascii")).hexdigest()


def rejections() -> list[dict]:
    rows = [{"kind": "domain", "input": list(v)} for v in DOMAIN_REJECTIONS]
    rows += [{"kind": k, "input": list(HAND_PICKED[0])} for k in MALFORMED_REJECTIONS]
    return rows


def expected_table(count: int = COUNT) -> dict[str, list[int]]:
    vectors = corpus(count)
    return {name: [oracle(name, *vec) for vec in vectors] for _, name in WORKLOADS}


def summary() -> dict:
    vectors = corpus()
    table = expected_table()
    digest = hashlib.sha256(json.dumps(table, sort_keys=True, separators=(",", ":")).encode("ascii")).hexdigest()
    return {
        "schema": "crust/solanabench-race/reference/v1",
        "seed": SEED,
        "count": COUNT,
        "workloads": len(WORKLOADS),
        "vectorHash": vector_hash(vectors),
        "smoke10VectorHash": vector_hash(corpus(10)),
        "expectedTableSha256": digest,
        "rejectionsPerWorkload": len(rejections()),
        "validInputsPerLane": len(WORKLOADS) * COUNT,
        "rejectionsPerLane": len(WORKLOADS) * len(rejections()),
    }


if __name__ == "__main__":
    print(json.dumps(summary(), indent=2, sort_keys=True))
