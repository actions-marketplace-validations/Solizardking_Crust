"""Run the synthetic record predicate in the Crust SDK sandbox."""
import itertools
from pathlib import Path
from sandbox import run

src = Path(__file__).with_name("records.crust").read_text()
cases = list(itertools.product([0,1,2,3,255], [0,1,100,2**64-1],
                              [0,1,999999,1000000,1000001,2**64-1]))
for kind, sequence, value in cases:
    expected = kind in (0,1,2) and sequence != 0 and value < 1000001
    r = run(src, "record_ok", [kind, sequence, value])
    assert r.ok and r.value == expected, (kind, sequence, value, r)
print(f"{len(cases)}/{len(cases)} synthetic predicate cases agree")
