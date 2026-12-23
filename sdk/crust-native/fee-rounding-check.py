"""Fixed synthetic finance replay; no user-supplied source or execution.
Monty is an optional, separately installed comparison dependency.
"""
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from compiler import interp

MAX = 2**64 - 1
GROSS = (0,1,2,9999,10000,MAX)
SPLITS = ((0,0),(1,1),(30,70),(3333,3333),(5000,5000),(9999,1),(10000,0))
FIELDS = ("first","second","rounding_remainder","net")


def oracle(gross, a, b):
    x, y, total = gross*a//10000, gross*b//10000, gross*(a+b)//10000
    return x, y, total-x-y, gross-total


def run(compare_monty=False):
    raw = (HERE/"rounding-cases.json").read_bytes()
    source = (HERE/"fee-rounding.crust").read_bytes()
    module = interp.load_module(source.decode())
    rows = json.loads(raw)["cases"]
    pending = {(g,a,b) for g in GROSS for a,b in SPLITS}
    args, expectations, outcomes = [], [], []
    for row in rows:
        g,a,b = (int(row[k]) for k in ("gross","first_bps","second_bps"))
        if (g,a,b) not in pending:
            raise ValueError("unexpected or repeated fixture")
        pending.remove((g,a,b))
        want = oracle(g,a,b)
        if tuple(row[f] for f in FIELDS) != tuple(map(str,want)):
            raise ValueError("fixture differs from independent integer oracle")
        got = (interp.call(module,"portion",g,a),interp.call(module,"portion",g,b),
               interp.call(module,"fee_dust",g,a,b),interp.call(module,"net_amount",g,a,b))
        if got != want or any(type(x) is not int for x in got):
            raise AssertionError("Crust result differs")
        if sum(got)!=g or not 0<=got[2]<=1:
            raise AssertionError("conservation or dust bound")
        args.append((g,a,b)); expectations.append(want); outcomes.append(got)
    if pending or len(outcomes)!=42:
        raise AssertionError("incomplete corpus")
    controls = 0
    for a,b in [(10001,0),(10000,1),(0,10001),(MAX,1)]:
        for fn in ("fee_dust","net_amount"):
            try:
                interp.call(module,fn,MAX,a,b)
            except interp.CrustTrap:
                controls += 1
            else:
                raise AssertionError("invalid fee allocation accepted")
    result = {"schema":"crust/fee-rounding-replay/v1","scope":"fixed synthetic math; not a payment, proof or sandbox",
              "source_sha256":hashlib.sha256(source).hexdigest(),"corpus_sha256":hashlib.sha256(raw).hexdigest(),
              "outcome_sha256":hashlib.sha256(json.dumps(outcomes,separators=(",",":")).encode()).hexdigest(),
              "crust_cases":42,"crust_components_matched":168,"invalid_crust_calls_refused":controls}
    if compare_monty:
        import importlib.metadata
        from pydantic_monty import Monty
        fixed = "[(g*a//10000,g*b//10000,g*(a+b)//10000-g*a//10000-g*b//10000,g-g*(a+b)//10000) for g,a,b in cases]"
        with Monty() as pool:
            with pool.checkout() as session:
                got = session.feed_run(fixed,inputs={"cases":args})
        if got != expectations or any(type(x) is not int for row in got for x in row):
            raise AssertionError("Monty replay differs")
        result.update(monty_version=importlib.metadata.version("pydantic-monty"),monty_cases=42,monty_components_matched=168)
    return result


if __name__ == "__main__":
    # Only a fixed optional comparison mode; no paths or code parameters.
    if sys.argv[1:] not in ([],["--monty"]):
        raise SystemExit("usage: fee-rounding-check.py [--monty]")
    print(json.dumps(run(sys.argv[1:]==["--monty"]),indent=2,sort_keys=True))
