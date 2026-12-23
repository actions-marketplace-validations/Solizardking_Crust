"""Batched differential benchmark for the SDK sandbox evaluator.

Follows the pattern of monty-batch-comparison.py (PR #215): the identical
fixed 49-pair corpus, warmed alternating rounds, every outcome validated
against independently computed expectations on every round. Engines:

- crust_interp:   the reference interpreter (compiler.interp), batched.
- crust_sandbox:  the SDK sandbox evaluator over the pre-compiled typed IR
                  of the same source, batched (compile once, 98 calls).
- monty:          pydantic_monty, ONLY when importable on the host. It is
                  not installed on every host and is never installed by
                  this script; when absent the receipt records
                  "not run -- pydantic_monty not installed on this host".

A separate, smaller measurement reports the full SDK per-run path
(sandbox.run: compile + validate + evaluate + receipt) as a median
per-run cost over the same 98 calls.

Timing lives only in this benchmark receipt, never in per-run receipts.
Scope: fixed synthetic arithmetic; engines have different isolation
architectures; no general security or speed claim.
"""
import hashlib
import json
import platform
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
from compiler import interp

from sandbox.compile import compile_source
from sandbox.errors import SandboxError
from sandbox.evaluator import Evaluator
from sandbox.sdk import run as sdk_run

MAX = 2**64 - 1
VALUES = (0, 1, 2, 9999, 10000, MAX - 1, MAX)
ROUNDS = 31
PER_RUN_ROUNDS = 5
MONTY_SOURCE = "[(a+b if a+b<=18446744073709551615 else None, a-b if a>=b else None) for a,b in pairs]"


def checked(value):
    return value if 0 <= value <= MAX else None


def load_cases(raw):
    pairs, expected = [], []
    remaining = {(a, b) for a in VALUES for b in VALUES}
    for row in json.loads(raw)["cases"]:
        pair = int(row["a"]), int(row["b"])
        if pair not in remaining:
            raise ValueError("unexpected or duplicate pair")
        remaining.remove(pair)
        a, b = pair
        want = checked(a + b), checked(a - b)
        if tuple(row[k] for k in ("sum", "difference")) != tuple(
            str(v) if v is not None else None for v in want
        ):
            raise ValueError("fixture mismatch")
        pairs.append(pair)
        expected.append(want)
    if remaining or len(pairs) != 49:
        raise ValueError("incomplete corpus")
    return pairs, expected


def validate(result, expected):
    if type(result) is not list or len(result) != len(expected):
        raise AssertionError("wrong batch shape")
    for actual, want in zip(result, expected):
        if type(actual) is not tuple or len(actual) != 2:
            raise AssertionError("wrong result shape")
        if any(type(a) is not type(b) or a != b
               for a, b in zip(actual, want)):
            raise AssertionError("wrong arithmetic result")


def run():
    raw = (HERE / "arithmetic-cases.json").read_bytes()
    source = (HERE / "arithmetic.crust").read_bytes()
    source_text = source.decode()
    pairs, expected = load_cases(raw)
    module = interp.load_module(source_text)
    ir, _ir_text = compile_source(source_text)
    evaluator = Evaluator(ir)

    def safe_interp(fn, a, b):
        try:
            return interp.call(module, fn, a, b)
        except interp.CrustTrap:
            return None

    def safe_sandbox(fn, a, b):
        try:
            return evaluator.call(fn, [a, b])
        except SandboxError:
            return None

    def batch_interp():
        return [(safe_interp("checked_credit", a, b),
                 safe_interp("checked_debit", a, b)) for a, b in pairs]

    def batch_sandbox():
        return [(safe_sandbox("checked_credit", a, b),
                 safe_sandbox("checked_debit", a, b)) for a, b in pairs]

    engines = {"crust_interp": batch_interp, "crust_sandbox": batch_sandbox}
    samples = {name: [] for name in engines}

    monty_status = "not run -- pydantic_monty not installed on this host"
    monty_version = None
    monty_ctx = None
    try:
        import importlib.metadata
        from pydantic_monty import Monty
        monty_version = importlib.metadata.version("pydantic-monty")
        monty_ctx = Monty()
        pool = monty_ctx.__enter__()
        session = pool.checkout().__enter__()

        def batch_monty():
            return session.feed_run(MONTY_SOURCE, inputs={"pairs": pairs})

        engines["monty"] = batch_monty
        samples["monty"] = []
        monty_status = "run"
    except ImportError:
        pass

    try:
        for fn in engines.values():
            validate(fn(), expected)
        names = list(engines)
        for i in range(ROUNDS):
            order = names if i % 2 == 0 else list(reversed(names))
            for name in order:
                start = time.perf_counter_ns()
                actual = engines[name]()
                samples[name].append(time.perf_counter_ns() - start)
                validate(actual, expected)
    finally:
        if monty_ctx is not None:
            monty_ctx.__exit__(None, None, None)

    # Full per-run SDK path: compile + validate + evaluate + receipt.
    per_run_samples = []
    for _ in range(PER_RUN_ROUNDS):
        start = time.perf_counter_ns()
        results = []
        for a, b in pairs:
            for fn in ("checked_credit", "checked_debit"):
                r = sdk_run(source_text, fn, [a, b])
                results.append(r.value if r.ok else None)
        per_run_samples.append(time.perf_counter_ns() - start)
        flat = [(results[i], results[i + 1]) for i in range(0, 98, 2)]
        validate(flat, expected)

    digest = lambda data: hashlib.sha256(data).hexdigest()
    return {"schema": "crust/sdk-sandbox-benchmark/v1",
            "scope": "fixed synthetic arithmetic; batched warmed rounds; "
                     "different isolation architectures; no general "
                     "security or speed claim",
            "platform": platform.platform(),
            "python": platform.python_version(),
            "monty": monty_status,
            "monty_version": monty_version,
            "source_sha256": digest(source), "corpus_sha256": digest(raw),
            "outcome_sha256": digest(
                json.dumps(expected, separators=(",", ":")).encode()),
            "pairs": 49, "outcomes_per_batch": 98, "rounds": ROUNDS,
            "all_matched": True,
            "warm_batch_ns": samples,
            "median_ns": {k: statistics.median(v)
                          for k, v in samples.items()},
            "min_ns": {k: min(v) for k, v in samples.items()},
            "max_ns": {k: max(v) for k, v in samples.items()},
            "sdk_per_run": {
                "rounds": PER_RUN_ROUNDS,
                "runs_per_round": 98,
                "median_total_ns": statistics.median(per_run_samples),
                "median_per_run_ns": statistics.median(per_run_samples) / 98,
            }}


if __name__ == "__main__":
    if len(sys.argv) != 1:
        raise SystemExit("no arguments accepted")
    print(json.dumps(run(), sort_keys=True, indent=2))
