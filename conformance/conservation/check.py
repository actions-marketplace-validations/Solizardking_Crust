"""Exhaustively check a bounded abstract conservation relation; no real accounts."""
import hashlib
import json
from pathlib import Path
from compiler.interp import call, load_module

source = Path(__file__).with_name("conservation.crust").read_text()
module = load_module(source)
count = 0
for before in range(17):
    for paid in range(17):
        for after in range(17):
            got = call(module, "conserved", before, paid, after)
            want = before == paid + after
            if got != want:
                raise AssertionError("abstract conservation mismatch")
            count += 1
print(json.dumps({"schema":"crust/synthetic-conservation/v1","cases":count,
    "mismatches":0,"source_sha256":hashlib.sha256(source.encode()).hexdigest(),
    "scope":"bounded natural-number conservation relation, interpreter only",
    "proof_checked":False,"protocol_execution":False,"deployment":False},indent=2))
