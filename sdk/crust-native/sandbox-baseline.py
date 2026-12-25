"""Replay only the committed arithmetic module against a fixed corpus.

A first-party regression harness, not a sandbox for untrusted code.
No arbitrary source, external tools, network, or custom paths are accepted.
"""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from compiler import interp
from compiler.ir import dumps, lower_module
from compiler.typecheck import check_module

MAX = (1 << 64) - 1
VALUES = (0, 1, 2, 9999, 10000, MAX - 1, MAX)
HERE = Path(__file__).resolve().parent


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def expected(value):
    return str(value) if 0 <= value <= MAX else None


def replay():
    source = (HERE / "arithmetic.crust").read_bytes()
    corpus = (HERE / "arithmetic-cases.json").read_bytes()
    module = interp.load_module(source.decode("utf-8"))
    ir = dumps(lower_module(module, check_module(module))).encode()
    rows = json.loads(corpus)["cases"]
    pairs = {(a, b) for a in VALUES for b in VALUES}
    observed = set()
    count = 0
    for row in rows:
        a, b = int(row["a"]), int(row["b"])
        assert (a, b) in pairs and (a, b) not in observed, "unexpected or repeated pair"
        observed.add((a, b))
        for name, key, mathematical in (
            ("checked_credit", "sum", a + b),
            ("checked_debit", "difference", a - b),
        ):
            want = expected(mathematical)
            assert row[key] == want, "fixture differs from mathematical expectation"
            try:
                result = interp.call(module, name, a, b)
                assert type(result) is int and 0 <= result <= MAX
                got = str(result)
            except interp.CrustTrap:
                got = None
            assert got == want, (name, a, b, want, got)
            count += 1
    assert observed == pairs and count == 98
    return {"schema": "crust/sdk-arithmetic-replay/v1",
            "source_sha256": sha256(source), "ir_sha256": sha256(ir),
            "corpus_sha256": sha256(corpus), "results_matched": count,
            "pairs": len(observed), "engine": "compiler.interp",
            "scope": "committed synthetic arithmetic only; not sandbox or proof certification"}


if __name__ == "__main__":
    # Python -O removes assertion checks; refuse it even for this local harness.
    if not __debug__:
        raise SystemExit("run without -O")
    if len(sys.argv) != 1:
        raise SystemExit("no arguments accepted")
    sys.stdout.reconfigure(newline="\n")  # the same bytes on Windows as in the committed receipt
    print(json.dumps(replay(), sort_keys=True, indent=2))
