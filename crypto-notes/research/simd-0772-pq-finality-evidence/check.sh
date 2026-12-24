#!/usr/bin/env bash
# Rerun the SIMD 0772 research draft offline from a clean checkout.
# Needs: Python 3.10+, elan with the leanprover/lean4:v4.36.0 toolchain (the Crust prover
# selects it), and Crust at commit 78c48dfa9612232755bfd5c9d8ab7ab1c8e88c96
# (set CRUST=/path/to/Crust/crust, or have `crust` on PATH).
# Writes fresh outputs to a temporary directory; it does not modify committed receipts.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
crust="${CRUST:-crust}"
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT
cd "$here"

echo "== toolchain"
"$crust" --version
if command -v elan >/dev/null 2>&1; then elan run leanprover/lean4:v4.36.0 lean --version; else lean --version; fi
python3 --version

echo "== 1. Crust source checks"
"$crust" check model/pq_finality_evidence.crust
"$crust" check spec/pq_finality_model.crust

echo "== 2. Shared function bodies of the executable model and the proof spec agree"
python3 - <<'PY'
import re, sys
from pathlib import Path
def funcs(p):
    src = re.sub(r"//[^\n]*", "", Path(p).read_text())
    out = {}
    for m in re.finditer(r"\bfn\s+(\w+)\s*\(", src):
        i = m.end(); depth = 1
        while depth:
            depth += {"(": 1, ")": -1}.get(src[i], 0); i += 1
        params = src[m.end():i-1]
        j = src.index("{", i); k = j + 1; depth = 1
        while depth:
            depth += {"{": 1, "}": -1}.get(src[k], 0); k += 1
        norm = lambda s: re.sub(r"\s+", " ", s).strip()
        ret = norm(src[i:j]).lstrip("->").strip()
        out[m.group(1)] = (norm(params), ret, norm(src[j+1:k-1]))
    return out
model = funcs("model/pq_finality_evidence.crust")
spec = funcs("spec/pq_finality_model.crust")
bad = [n for n in spec if model.get(n) != spec[n]]
print(f"spec defines {len(spec)} helpers; model defines {len(model)}; mismatching: {bad or 'none'}")
sys.exit(1 if bad or not spec else 0)
PY

echo "== 3. Lean proof of the spec obligations (fresh), then re-verify fresh and committed receipts"
"$crust" prove spec/pq_finality_model.crust --out "$out/pq_finality_model.receipt.json"
"$crust" verify "$out/pq_finality_model.receipt.json"
"$crust" verify receipts/pq_finality_model.receipt.json
python3 - "$out/pq_finality_model.receipt.json" receipts/pq_finality_model.receipt.json <<'PY'
import json, sys
a, b = (json.load(open(p)) for p in sys.argv[1:3])
sa = [(o["name"], o["status"], sorted(o["axioms"])) for o in a["obligations"]]
sb = [(o["name"], o["status"], sorted(o["axioms"])) for o in b["obligations"]]
kv = sorted({k.get("checker_version") for k in b.get("kernel_evidence", [])})
ok = sa == sb and a["source_sha256"] == b["source_sha256"] and all(s[1] == "proved" for s in sa)
print(f"kernel versions recorded in committed receipt: {kv}")
print("fresh proof matches committed receipt (names, status, axioms, source digest)" if ok else "MISMATCH in proof results")
sys.exit(0 if ok else 1)
PY

echo "== 4. Finite examples through crust eval (fresh), compared with the committed receipt"
python3 run_fixtures.py --out "$out/fixtures" | tail -1
python3 run_fixtures.py --out "$out/fixtures-again" >/dev/null
diff -r "$out/fixtures" "$out/fixtures-again" >/dev/null && echo "two fresh runs are byte-identical"
CRUST="$crust" python3 run_fixtures.py --check | tail -1

echo "== 5. Hygiene: no forbidden Lean constructs in the spec"
if grep -nE "\b(sorry|admit|native_decide|axiom)\b" spec/*.crust; then echo "forbidden construct found"; exit 1; fi
echo "ok"

echo "== done: all checks passed (author-run; independent review still pending)"
