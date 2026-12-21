"""Pair the six-op candidate with the unmodified Rootbit full baseline."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import statistics

OPS = {9:"Vesting", 10:"Vault Coverage", 11:"Rent Transition", 12:"Compute Budget", 13:"Priority Cost", 14:"Block Fit"}
BASELINE = "a3f6d6fb04983ab88253ec1c2a7359cb64a1fc14ae21d6c890c40980aa96f832"


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def rows(p, subset=False):
    out = {}
    with p.open() as f:
        for r in csv.DictReader(f):
            op,n = int(r["operation"]),int(r["case"])
            if op not in OPS:
                if subset:
                    raise ValueError("unexpected candidate opcode")
                continue
            key = op,n
            if key in out:
                raise ValueError("duplicate case")
            out[key] = int(r["cu"])
    return out


def stats(values):
    xs=sorted(values)
    return dict(mean=statistics.mean(xs), min=xs[0], p95=xs[(95*len(xs)+99)//100-1], max=xs[-1])


def main():
    parser=argparse.ArgumentParser()
    for name in ("baseline","candidate","corpus","elf"):
        parser.add_argument(name,type=Path)
    a=parser.parse_args()
    if digest(a.baseline)!=BASELINE:
        raise SystemExit("baseline differs from the pinned Rootbit Rust CSV")
    base,native=rows(a.baseline),rows(a.candidate,subset=True)
    with a.corpus.open() as f:
        keys=[(int(r[1]),int(r[0])) for r in csv.reader(f)]
    if len(keys)!=60000 or len(set(keys))!=60000 or set(keys)!=base.keys() or base.keys()!=native.keys():
        raise SystemExit("paired keys or counts differ")
    info=dict(schema="crust/native-finance-subset/v1",scope="six-op native Crust vs full 14-op Rootbit; not a leaderboard result",
        harness="unmodified decisions --full rootbit; LiteSVM 0.18.1",
        rootbit_commit="e582f7d8cfd868076718add547b241a0d04b6fce",
        case_count=len(keys),elf_bytes=a.elf.stat().st_size,elf_sha256=digest(a.elf),
        filtered_corpus_sha256=digest(a.corpus),native_csv_sha256=digest(a.candidate),
        baseline_full_csv_sha256=digest(a.baseline),workloads={})
    for op,name in sorted(OPS.items()):
        pairs=[(base[k],native[k]) for k in keys if k[0]==op]
        if len(pairs)!=10000:
            raise SystemExit(f"{name}: expected 10000 paired cases")
        info["workloads"][name]=dict(opcode=op,count=len(pairs),rootbit=stats(x for x,y in pairs),
            crust=stats(y for x,y in pairs),wins=sum(y<x for x,y in pairs),
            ties=sum(y==x for x,y in pairs),losses=sum(y>x for x,y in pairs))
    print(json.dumps(info,indent=2))

if __name__=="__main__":
    main()
