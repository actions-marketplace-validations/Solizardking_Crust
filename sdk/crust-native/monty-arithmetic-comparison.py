"""Fixed, first-party arithmetic benchmark. No user-supplied code or tools."""
import importlib.metadata
import json
import platform
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from compiler import interp
from pydantic_monty import Monty

HERE = Path(__file__).resolve().parent
MAX = (1 << 64) - 1
VALUES = (0, 1, 2, 9999, 10000, MAX - 1, MAX)
EXPRS = {
    "checked_credit": "a+b if a+b <= 18446744073709551615 else None",
    "checked_debit": "a-b if a >= b else None",
}
ROUNDS = 11


def cases():
    rows = json.loads((HERE / "arithmetic-cases.json").read_text())["cases"]
    result = []
    seen = set()
    expected_pairs = {(a, b) for a in VALUES for b in VALUES}
    for row in rows:
        a, b = int(row["a"]), int(row["b"])
        if (a, b) not in expected_pairs or (a, b) in seen:
            raise ValueError("unexpected or repeated corpus pair")
        seen.add((a, b))
        for fn, field, raw in (
            ("checked_credit", "sum", a+b), ("checked_debit", "difference", a-b)
        ):
            expected = raw if 0 <= raw <= MAX else None
            if row[field] != (str(expected) if expected is not None else None):
                raise ValueError("corpus disagrees with arithmetic oracle")
            result.append((fn, a, b, expected))
    if seen != expected_pairs or len(result) != 98:
        raise ValueError("incomplete corpus")
    return result


def run():
    corpus = cases()
    start = time.perf_counter_ns()
    module = interp.load_module((HERE / "arithmetic.crust").read_text())
    crust_setup_ns = time.perf_counter_ns() - start
    def crust(case):
        fn, a, b, _ = case
        try:
            return interp.call(module, fn, a, b)
        except interp.CrustTrap:
            return None

    samples = {"crust": [], "monty": []}
    start = time.perf_counter_ns()
    with Monty() as pool:
        with pool.checkout() as session:
            monty_setup_ns = time.perf_counter_ns() - start
            def monty(case):
                fn, a, b, _ = case
                return session.feed_run(EXPRS[fn], inputs={"a":a,"b":b})

            def validate(engine):
                for case in corpus:
                    got = engine(case)
                    want = case[-1]
                    if type(got) is not type(want) or got != want:
                        raise AssertionError("arithmetic outcome differs")

            engines = {"crust": crust, "monty": monty}
            for engine in engines.values():
                validate(engine)
            for i in range(ROUNDS):
                # Alternate order to reduce drift. Both reuse initialized state.
                for key in (("crust", "monty") if i % 2 == 0 else ("monty", "crust")):
                    start = time.perf_counter_ns()
                    validate(engines[key])
                    samples[key].append(time.perf_counter_ns() - start)
    return {
        "schema": "crust/monty-arithmetic-comparison/v1",
        "scope": "fixed trusted arithmetic; unequal isolation architectures; no security or sandbox performance equivalence",
        "platform": platform.platform(), "machine": platform.machine(),
        "python": platform.python_version(),
        "monty": importlib.metadata.version("pydantic-monty"),
        "pairs": 49, "outcomes_per_engine": 98, "rounds": ROUNDS,
        "matched_each_round": True,
        "initialization_ns": {"crust_module_load": crust_setup_ns, "monty_pool_checkout": monty_setup_ns},
        "warm_corpus_ns": samples,
        "warm_corpus_median_ns": {k: statistics.median(v) for k,v in samples.items()},
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
