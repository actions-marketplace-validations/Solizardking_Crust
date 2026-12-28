"""BS-03 matched offline weight-summary workload.

Three variants run the *same* fictional inputs under the *same* step
semantics, and the full per-step trace must match exactly:

- ``reference``: an independent plain-Python implementation.
- ``crust-interp``: the native ``weight_summary.crust`` module through the
  repository interpreter.
- ``crust-generated-python``: the same Crust module through the
  repository Python code generator.

State after each weight is ``(capped_total, count, max_weight, over)``
where ``capped_total`` saturates at ``limit`` and ``over`` counts the
steps whose weight would have taken the uncapped total past ``limit``.
Checking every step, not only the final state, is the point: two input
orders can reach the same final state through different traces, and a
final-only check would not notice the swap.

No live accounts, epochs, RPC, signing, or deployment are involved.
"""
from dataclasses import dataclass
from pathlib import Path

from compiler.codegen_py import generate_python
from compiler.interp import call, load_module

SOURCE = Path(__file__).with_name("weight_summary.crust").read_text(encoding="utf-8")
MODULE = load_module(SOURCE)
GENERATED_PYTHON = generate_python(MODULE, {})


def native(name, *args):
    return call(MODULE, name, *args)


def generated():
    # Only the checked, repository-local module above is compiled, the
    # same pattern research/bs01 uses for its generated backend.
    namespace = {}
    exec(GENERATED_PYTHON, namespace)
    return lambda name, *args: namespace[name](*args)


@dataclass(frozen=True)
class State:
    capped_total: int
    count: int
    max_weight: int
    over: int

    def as_list(self):
        return [self.capped_total, self.count, self.max_weight, self.over]


def _validate(weights, limit):
    if not isinstance(limit, int) or limit < 0:
        raise ValueError("limit must be a non-negative int")
    for weight in weights:
        if not isinstance(weight, int) or not 0 <= weight <= limit:
            raise ValueError("each weight must satisfy 0 <= weight <= limit")


def reference_trace(weights, limit):
    """Independent reference: plain Python, no Crust code involved."""
    _validate(weights, limit)
    total = count = max_weight = over = 0
    trace = []
    for weight in weights:
        if total + weight > limit:
            over += 1
        total = min(limit, total + weight)
        count += 1
        max_weight = max(max_weight, weight)
        trace.append(State(total, count, max_weight, over))
    return trace


def crust_trace(weights, limit, run=native):
    """Drive the Crust module one checked step at a time."""
    _validate(weights, limit)
    total = count = max_weight = over = 0
    trace = []
    for weight in weights:
        over = run("next_over", over, total, weight, limit)
        total = run("next_total", total, weight, limit)
        count = run("next_count", count)
        max_weight = run("next_max", max_weight, weight)
        trace.append(State(total, count, max_weight, over))
    return trace


def verify_trace(weights, limit, claimed):
    """Reject a claimed trace that differs at any step."""
    expected = reference_trace(weights, limit)
    if list(claimed) != expected:
        raise ValueError("trace mismatch")
    return True


def fictional_weights(size, seed=951):
    """Deterministic original fictional inputs (a small LCG, weights 0..999)."""
    state = seed
    weights = []
    for _ in range(size):
        state = (1103515245 * state + 12345) % (1 << 31)
        weights.append(state % 1000)
    return weights


def limit_for(size):
    # Mean fictional weight is about 500, so a limit of 250 per step
    # saturates part-way through the larger workloads on purpose: the
    # capped and over-limit paths are exercised, not just the easy path.
    return max(20, 250 * size)


SIZES = (0, 1, 10, 100, 1000, 10000)

HAND_CASES = {
    "empty": ([], 20),
    "zero": ([0], 20),
    "order_a": ([2, 5, 13], 20),
    "order_b": ([13, 5, 2], 20),
    "exact_limit": ([20], 20),
    "saturating": ([7, 7, 7], 20),
    "zero_limit": ([0, 0], 0),
}
