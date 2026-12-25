#!/usr/bin/env python3
"""SVMN-B03 corpus generator + big-integer oracle. Deterministic, seed fixed."""
import csv, hashlib, random, sys
SEED=20261224
TYPES={"u8":(0,255),"u64":(0,2**64-1),"i64":(-2**63,2**63-1),"u128":(0,2**128-1)}
def expected(lo,hi,op,a,b):
    r=a+b if op=="add" else a-b
    return str(r) if lo<=r<=hi else "overflow"
rows=[]
# exhaustive u8
lo,hi=TYPES["u8"]
for op in ("add","sub"):
    for a in range(256):
        for b in range(256):
            rows.append(("u8",op,a,b,expected(lo,hi,op,a,b)))
# boundary pairs wider types
for t,(lo,hi) in TYPES.items():
    if t=="u8": continue
    vals=sorted({lo,lo+1,-1,0,1,2,hi-1,hi,(lo+hi)//2} | {s*(2**k+d) for k in (7,8,15,16,31,32,63,64,127) for d in (-1,0,1) for s in (1,-1)})
    vals=[v for v in vals if lo<=v<=hi]
    for op in ("add","sub"):
        for a in vals:
            for b in vals:
                rows.append((t,op,a,b,expected(lo,hi,op,a,b)))
# fixed-seed sample
rng=random.Random(SEED)
for t,(lo,hi) in TYPES.items():
    for _ in range(2000):
        op=rng.choice(("add","sub")); a=rng.randint(lo,hi); b=rng.randint(lo,hi)
        rows.append((t,op,a,b,expected(lo,hi,op,a,b)))
out=sys.argv[1] if len(sys.argv)>1 else "corpus.csv"
with open(out,"w",newline="") as f:
    w=csv.writer(f,lineterminator="\n"); w.writerow(["type","op","a","b","expected"]); w.writerows(rows)
print(f"rows={len(rows)} sha256={hashlib.sha256(open(out,'rb').read()).hexdigest()}")
