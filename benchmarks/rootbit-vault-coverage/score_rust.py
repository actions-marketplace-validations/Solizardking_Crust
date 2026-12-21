"""Summarize two runs of the unmodified decisions Rust executable."""
import csv
import hashlib
import json
import statistics
import sys
from collections import Counter, defaultdict
from itertools import zip_longest
from pathlib import Path

ROOTBIT = "f30f6284959c2b461a8ddfed26ab3fc23017a3353d6d3ceda5aad2ae65c7f0fc"
HYBRID = "540d66eda06822e992c1f8c93263c07e518a0424505b34492e5034003f7fdf21"
CORPUS = "9efd6a62061d39bcda875181901b6516611bc8c7f90e9a1c9c04f7196245d0db"

def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def stats(values):
    s = sorted(values)
    return {"min":s[0],"mean":statistics.mean(s),"p95":s[(95*len(s)+99)//100-1],"max":s[-1]}

def main():
    old, new, corpus, baseline, hybrid = map(Path, sys.argv[1:])
    assert (digest(corpus),digest(baseline),digest(hybrid)) == (CORPUS,ROOTBIT,HYBRID)
    groups = defaultdict(list)
    with old.open() as f, new.open() as g, corpus.open() as h:
        for a, b, v in zip_longest(csv.DictReader(f), csv.DictReader(g), csv.reader(h)):
            assert a is not None and b is not None and v is not None, "different row counts"
            case, op = v[:2]
            assert a["case"] == b["case"] == case and a["operation"] == b["operation"] == op
            assert a["impl"] == b["impl"] == "rootbit" and a["group"] == b["group"] == "full"
            assert a["bytes"] == b["bytes"] == "10248"
            x,y = int(a["cu"]),int(b["cu"])
            assert x==y if op!="10" else (x,y)==(53,50)
            groups[int(op)].append((x,y))
    assert set(groups) == set(range(1,15)) and all(len(r)==10000 for r in groups.values())
    def report(rows):
        return dict(pairs=len(rows),rootbit=stats(x for x,y in rows),hybrid=stats(y for x,y in rows),
                    outcomes=dict(Counter("hybrid_win" if y<x else "tie" if y==x else "hybrid_loss" for x,y in rows)))
    print(json.dumps(dict(schema="crust/rootbit-rust-replay/v1",harness="unmodified rootbit-suite decisions --full rootbit",
                          litesvm="0.18.1",rootbit_commit="e582f7d8cfd868076718add547b241a0d04b6fce",
                          lean_rattle_oracle_commit="d9db05979dbe443e50ad96aaa45c0f5a1b36365a",
                          corpus_sha256=CORPUS,rootbit_elf_sha256=ROOTBIT,hybrid_elf_sha256=HYBRID,
                          elf_bytes=[baseline.stat().st_size,hybrid.stat().st_size],
                          rootbit_csv_sha256=digest(old),hybrid_csv_sha256=digest(new),
                          aggregate=report([x for op in sorted(groups) for x in groups[op]]),
                          per_operation={i:report(groups[i]) for i in sorted(groups)}),indent=2))
if __name__=="__main__":
    main()
