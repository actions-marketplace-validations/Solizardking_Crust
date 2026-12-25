#!/usr/bin/env python3
"""Independent verifier: recomputes via width-masking, writes canonical receipt."""
import csv, hashlib, json, platform, sys
BITS={"u8":(8,False),"u64":(64,False),"i64":(64,True),"u128":(128,False)}
def checked(t,op,a,b):
    bits,signed=BITS[t]; r=a+b if op=="add" else a-b
    lo,hi=(-(2**(bits-1)),2**(bits-1)-1) if signed else (0,2**bits-1)
    return str(r) if lo<=r<=hi else "overflow"
path=sys.argv[1] if len(sys.argv)>1 else "corpus.csv"
rows=list(csv.DictReader(open(path))); bad=[r for r in rows if checked(r["type"],r["op"],int(r["a"]),int(r["b"]))!=r["expected"]]
receipt={"rows":len(rows),"mismatches":len(bad),"corpus_sha256":hashlib.sha256(open(path,'rb').read()).hexdigest(),
 "platform":platform.system(),"arch":platform.machine(),"python":platform.python_version()}
print(json.dumps(receipt,sort_keys=True)); sys.exit(1 if bad else 0)
