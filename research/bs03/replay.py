"""Deterministic BS-03 receipt: exact outcomes, no timing values.

Timing lives in benchmark.py because raw timings are machine-specific;
this receipt must reproduce byte-for-byte on any machine.
"""
import hashlib
import json

from .summary import (
    GENERATED_PYTHON,
    HAND_CASES,
    SIZES,
    SOURCE,
    crust_trace,
    fictional_weights,
    generated,
    limit_for,
    native,
    reference_trace,
    verify_trace,
)

BASE_COMMIT = "5a99c93c536e4a7b5333028e1fdb71519f84ecb5"


def _trace_hash(trace):
    canonical = json.dumps([s.as_list() for s in trace], separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _check_all_variants(weights, limit):
    expected = reference_trace(weights, limit)
    for run in (native, generated()):
        actual = crust_trace(weights, limit, run)
        if actual != expected:
            raise ValueError("variant trace mismatch")
    return expected


def _negative_controls():
    # 1. Swapped input order: same final state, different per-step trace.
    #    A final-only check would accept this; verify_trace must not.
    weights_a, limit = HAND_CASES["order_a"]
    weights_b, _ = HAND_CASES["order_b"]
    trace_a = reference_trace(weights_a, limit)
    trace_b = reference_trace(weights_b, limit)
    assert trace_a[-1] == trace_b[-1] and trace_a != trace_b
    swapped_rejected = False
    try:
        verify_trace(weights_a, limit, trace_b)
    except ValueError:
        swapped_rejected = True

    # 2. Uncapped total: a broken variant that never saturates.
    weights, limit = HAND_CASES["saturating"]
    uncapped, total = [], 0
    for i, weight in enumerate(weights, 1):
        total += weight
        uncapped.append([total, i, max(weights[:i]), 0])
    from .summary import State

    uncapped_rejected = False
    try:
        verify_trace(weights, limit, [State(*row) for row in uncapped])
    except ValueError:
        uncapped_rejected = True

    # 3. Double replay: running the same inputs twice must not verify
    #    as a single run.
    double_rejected = False
    try:
        verify_trace(weights_a, limit, trace_a + trace_a)
    except ValueError:
        double_rejected = True

    if not (swapped_rejected and uncapped_rejected and double_rejected):
        raise ValueError("a negative control was not rejected")
    return {
        "swapped_order_rejected": swapped_rejected,
        "uncapped_total_rejected": uncapped_rejected,
        "double_replay_rejected": double_rejected,
    }


def report():
    hand = {}
    for name, (weights, limit) in HAND_CASES.items():
        trace = _check_all_variants(weights, limit)
        hand[name] = {
            "weights": weights,
            "limit": limit,
            "final": trace[-1].as_list() if trace else None,
            "trace_sha256": _trace_hash(trace),
            "all_variants_match": True,
        }

    sizes = {}
    for size in SIZES:
        weights = fictional_weights(size)
        limit = limit_for(size)
        trace = _check_all_variants(weights, limit)
        sizes[str(size)] = {
            "limit": limit,
            "final": trace[-1].as_list() if trace else None,
            "trace_sha256": _trace_hash(trace),
            "all_variants_match": True,
        }

    return {
        "slot": "BS-03",
        "issue": 951,
        "base_commit": BASE_COMMIT,
        "crust_source_sha256_lf": hashlib.sha256(SOURCE.encode()).hexdigest(),
        "crust_source_bytes": len(SOURCE.encode()),
        "generated_python_sha256": hashlib.sha256(
            GENERATED_PYTHON.encode()
        ).hexdigest(),
        "generated_python_bytes": len(GENERATED_PYTHON.encode()),
        "elf_binary_bytes": None,
        "local_cu": "not-run: this function-module benchmark uses Python backends only; no ELF/sBPF build, Solana toolchain, or deployment was used for it",
        "hand_cases": hand,
        "sizes": sizes,
        "negative_controls": _negative_controls(),
    }


if __name__ == "__main__":
    print(json.dumps(report(), sort_keys=True, indent=2))
