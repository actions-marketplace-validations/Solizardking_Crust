"""Trusted fixed arithmetic corpus only; not a sandbox or general runner."""
import hashlib
import importlib.metadata
import json
import platform
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from compiler import interp
from pydantic_monty import Monty

MAX = 2**64 - 1
VALUES = (0, 1, 2, 9999, 10000, MAX - 1, MAX)
ROUNDS = 31
SOURCE = "[(a+b if a+b<=18446744073709551615 else None, a-b if a>=b else None) for a,b in pairs]"


def checked(value):
    return value if 0 <= value <= MAX else None


def load_cases(raw):
    pairs, expected = [], []
    remaining = {(a,b) for a in VALUES for b in VALUES}
    for row in json.loads(raw)["cases"]:
        pair = int(row["a"]), int(row["b"])
        if pair not in remaining:
            raise ValueError("unexpected or duplicate pair")
        remaining.remove(pair)
        a,b = pair
        want = checked(a+b), checked(a-b)
        if tuple(row[k] for k in ("sum","difference")) != tuple(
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
        if any(type(a) is not type(b) or a != b for a,b in zip(actual,want)):
            raise AssertionError("wrong arithmetic result")


def run():
    raw = (HERE / "arithmetic-cases.json").read_bytes()
    source = (HERE / "arithmetic.crust").read_bytes()
    pairs, expected = load_cases(raw)
    module = interp.load_module(source.decode())
    def safe(fn, a, b):
        try:
            return interp.call(module,fn,a,b)
        except interp.CrustTrap:
            return None
    def crust():
        return [(safe("checked_credit",a,b),safe("checked_debit",a,b)) for a,b in pairs]
    samples = {"crust": [], "monty": []}
    with Monty() as pool:
        with pool.checkout() as session:
            def monty():
                return session.feed_run(SOURCE, inputs={"pairs":pairs})
            engines = {"crust":crust,"monty":monty}
            for fn in engines.values():
                validate(fn(),expected)
            for i in range(ROUNDS):
                for name in (("crust","monty") if i % 2 == 0 else ("monty","crust")):
                    start = time.perf_counter_ns()
                    actual = engines[name]()
                    samples[name].append(time.perf_counter_ns()-start)
                    validate(actual,expected)
    digest = lambda data: hashlib.sha256(data).hexdigest()
    return {"schema":"crust/monty-batch-arithmetic/v1",
            "scope":"fixed synthetic arithmetic; one batch per sample, different isolation architectures; no general security or speed claim",
            "platform":platform.platform(),"python":platform.python_version(),
            "monty":importlib.metadata.version("pydantic-monty"),
            "source_sha256":digest(source),"corpus_sha256":digest(raw),
            "monty_expression_sha256":digest(SOURCE.encode()),
            "outcome_sha256":digest(json.dumps(expected,separators=(",",":")).encode()),
            "pairs":49,"outcomes_per_batch":98,"rounds":ROUNDS,"all_matched":True,
            "warm_batch_ns":samples,
            "median_ns":{k:statistics.median(v) for k,v in samples.items()},
            "min_ns":{k:min(v) for k,v in samples.items()},
            "max_ns":{k:max(v) for k,v in samples.items()}}


if __name__ == "__main__":
    if len(sys.argv) != 1:
        raise SystemExit("no arguments accepted")
    print(json.dumps(run(), sort_keys=True, indent=2))
