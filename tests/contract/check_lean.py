"""Generate the Lean model of a contract, append hand-written obligations, check in the sandbox.

    python -B tests/contract/check_lean.py tests/contract/escrow_n1.crust tests/contract/obligations_n1.lean
Uses Lean 4.36.0 from $CRUST_LEAN or `lean` on PATH. Fails on any error, sorry or extra axiom.
"""
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from compiler.codegen_lean_contract import generate_lean  # noqa: E402
from compiler.contract import load_contract  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
src, obl = map(pathlib.Path, sys.argv[1:3])
proofs = obl.read_text(encoding="utf-8")
if re.search(r"\b(sorry|admit|axiom)\b", proofs):
    sys.exit("obligations contain sorry/admit/axiom")
text = generate_lean(load_contract(src.read_text(encoding="utf-8"))) + "\n" + proofs
lean = os.environ.get("CRUST_LEAN") or shutil.which("lean") or sys.exit("Lean not found: set CRUST_LEAN")
with tempfile.TemporaryDirectory() as tmp:
    path = pathlib.Path(tmp) / "Check.lean"
    path.write_text(text, encoding="utf-8")
    p = subprocess.run([lean, str(path)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
log = p.stdout.decode(errors="replace")
print(log)
allowed = {"propext", "Classical.choice", "Quot.sound"}
used = set(re.findall(r"[\w.]+", " ".join(re.findall(r"axioms: \[([^\]]*)\]", log))))
if p.returncode or "error" in log or "sorryAx" in log or used - allowed:
    sys.exit("Lean check FAILED")
print("PASS: all obligations checked")
