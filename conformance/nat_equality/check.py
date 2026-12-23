"""Experimental equality certificates for polynomials over natural numbers only."""
import argparse
import json
import re
from pathlib import Path

MAX_NODES = 128
MAX_TERMS = 128
MAX_DEGREE = 8
MAX_COEFF = 2**128 - 1

def bounded(poly):
    if len(poly) > MAX_TERMS or any(len(m) > MAX_DEGREE or c > MAX_COEFF for m, c in poly.items()):
        raise ValueError("normal form exceeds limits")
    return {m: c for m, c in poly.items() if c}

def normal(expr, fuel):
    fuel[0] -= 1
    if fuel[0] < 0:
        raise ValueError("expression too large")
    if type(expr) is int and 0 <= expr <= 2**32:
        return {(): expr} if expr else {}
    if isinstance(expr, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,15}", expr):
        return {(expr,): 1}
    if not isinstance(expr, list) or len(expr) != 3 or expr[0] not in ("+", "*"):
        raise ValueError("unsupported expression")
    a, b = normal(expr[1], fuel), normal(expr[2], fuel)
    out = {}
    if expr[0] == "+":
        for p in (a,b):
            for m,c in p.items():
                out[m] = out.get(m,0)+c
    else:
        for m,c in a.items():
            for n,d in b.items():
                k=tuple(sorted(m+n))
                out[k]=out.get(k,0)+c*d
    return bounded(out)

def check(data):
    if not isinstance(data,dict) or set(data)!={"schema","left","right"} or data["schema"]!="crust/nat-poly-equality/v1":
        raise ValueError("unsupported certificate")
    return normal(data["left"],[MAX_NODES]) == normal(data["right"],[MAX_NODES])

def main():
    p=argparse.ArgumentParser()
    p.add_argument("certificate",type=Path)
    args=p.parse_args()
    with args.certificate.open("rb") as fh:
        raw=fh.read(65537)
    if len(raw)>65536:
        raise ValueError("input too large")
    try:
        result=check(json.loads(raw))
    except (ValueError,RecursionError,TypeError) as exc:
        print(json.dumps({"verdict":"unsupported","reason":str(exc)}))
        return 2
    print(json.dumps({"verdict":"normal-forms-equal" if result else "not-established","domain":"natural-number polynomials","lean_checked":False,"checker_formally_verified":False,"executable_proved":False}))
    return 0 if result else 1

if __name__=="__main__":
    raise SystemExit(main())
