"""Compare ordered binary64 kernels; only local matched binaries yield speed claims."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import statistics
import struct
import subprocess

SHAPES = {(13,17,11),(32,32,32),(64,64,64),(4,3,2),(32,16,8)}


def product(a,b,m,k,n):
    out=[]
    for i in range(m):
        for j in range(n):
            v=0.
            for t in range(k):
                v=v+a[i*k+t]*b[t*n+j]
            out.append(v)
    return out


def reference(tag, shape):
    m,k,n=shape
    a=[(i%19-9)/8 for i in range(m*k)]
    y=[(i%13-6)/8 for i in range((m if tag=="TRAIN" else k)*n)]
    if tag=="SIMD":
        return product(a,y,m,k,n)
    w=[0.]*(k*n)
    b=[0.]*n
    if shape==(4,3,2):
        a=[1.,-2.,.5,.25,1.,-1.,-.5,.75,2.,1.25,-.25,.75]
        y=[1.,-1.,.5,.25,-.75,1.5,.125,-.5]
        w=[.125,-.25,.375,.5,-.125,.25]
        b=[.0625,-.125]
    at=[a[i*k+j] for j in range(k) for i in range(m)]
    for _ in range(20):
        e=[(v+b[i%n])-y[i] for i,v in enumerate(product(a,w,m,k,n))]
        dw=product(at,e,k,m,n)
        db=product([1.]*m,e,1,m,n)
        w=[v-.001*(g+g) for v,g in zip(w,dw)]
        b=[v-.001*(g+g) for v,g in zip(b,db)]
    return w+b


def bits(values):
    return struct.pack(f"<{len(values)}d", *values)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def collect(path, reverse):
    argv=[str(path.resolve())]+(["--reverse"] if reverse else [])
    lines=subprocess.check_output(argv,text=True,timeout=60).splitlines()
    results={}
    while lines:
        tag,m,k,n,calls,ns=lines.pop(0).split()
        shape=tuple(map(int,(m,k,n)))
        m,k,n=shape
        training=tag in {"TRAIN","AUTO"}
        total=(k+1)*n if training else m*n
        raw,lines=lines[:total],lines[total:]
        if tag not in {"TRAIN","SIMD"}:
            continue
        if shape not in SHAPES or len(raw)!=total or int(calls)<1 or int(ns)<50_000_000:
            raise ValueError("malformed benchmark output")
        data=bits([float.fromhex(x) if "0x" in x else float(x) for x in raw])
        if data != bits(reference(tag,shape)):
            raise ValueError(f"{tag} {shape} differs from reference")
        key=f"{tag}:{m}x{k}x{n}"
        if key in results:
            raise ValueError("duplicate lane")
        results[key]=(int(ns),int(calls),hashlib.sha256(data).hexdigest())
    if len(results)!=5:
        raise ValueError("missing benchmark lane")
    return results


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("crust",type=Path)
    p.add_argument("--boros",type=Path)
    p.add_argument("--rounds",type=int,default=18,choices=range(1,101),metavar="1–100")
    args=p.parse_args()
    bins={"crust_native_candidate":args.crust}
    if args.boros:
        bins["boros_optimized_unproved"]=args.boros
    cpu=None
    if hasattr(os,"sched_setaffinity"):
        cpu=min(os.sched_getaffinity(0))
        os.sched_setaffinity(0,{cpu})
    series={key:{} for key in bins}
    for i in range(args.rounds):
        for key in (list(bins)[::-1] if i%2 else bins):
            for label,data in collect(bins[key],bool(i%2)).items():
                series[key].setdefault(label,[]).append(data)
    try:
        model=next(line.split(":",1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                   if line.startswith("model name"))
    except (OSError,StopIteration):
        model=platform.processor()
    report={"schema":"crust/alpha-f64-kernel-benchmark/v1",
            "binary64_bitwise_reference_match":True,"proof_enabled":False,
            "scope":"preallocated Crust native C candidate; Boros kernel-only matmul plus explicit fit; no verified executable claim",
            "platform":platform.platform(),"cpu_model":model,"logical_cpu":cpu,"rounds":args.rounds,
            "binary_sha256":{key:digest(path) for key,path in bins.items()},
            "lanes":{key:{label:{"median_us":round(statistics.median(ns/calls/1000 for ns,calls,_ in v),4),
                                "output_sha256":v[0][2],"blocks_ns_calls":[[ns,calls] for ns,calls,_ in v]}
                          for label,v in lanes.items()} for key,lanes in series.items()}}
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    main()
