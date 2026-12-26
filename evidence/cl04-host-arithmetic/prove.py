"""CL-04: check the Lean proofs about the port, for every u64 input.

    python3 -B evidence/cl04-host-arithmetic/prove.py            # needs Lean 4.36.0
    python3 -B evidence/cl04-host-arithmetic/prove.py --write    # regenerate the generated part first

CommissionSplit.lean is what compiler/codegen_lean.py generates from commission_split.crust, followed
by hand-written proofs. The same method as tools/checked_u64.py: the generated part is made again from
the Crust source, and prover/lean_audit.py runs Lean, a kernel replay and an axiom check.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from compiler.codegen_lean import generate_checked_module  # noqa: E402
from compiler.interp import load_module  # noqa: E402
from prover.engine import find_lean, lean_version  # noqa: E402
from prover.lean_audit import audit  # noqa: E402

NAMESPACE = "Crust.CommissionSplit"
LEAN = HERE / "CommissionSplit.lean"
END = f"\nend {NAMESPACE}\n"


def main():
    source = (HERE / "commission_split.crust").read_text(encoding="utf-8")
    old = LEAN.read_text(encoding="utf-8")
    text = generate_checked_module(load_module(source), NAMESPACE) + old.split(END, 1)[1]
    if "--write" in sys.argv[1:]:
        LEAN.write_text(text, encoding="utf-8", newline="\n")
    elif text != old:
        print("FAIL: CommissionSplit.lean is not what commission_split.crust generates; run with --write")
        return 1
    lean = find_lean()
    if not lean:
        print("FAIL: Lean not found: set CRUST_LEAN")
        return 1
    print(lean_version(lean))
    result = audit(lean, text)
    print(result.log, end="")
    print(f"PASS: {len(result.theorems)} theorems" if result.accepted else f"FAIL: {result.reason}")
    return 0 if result.accepted else 1


if __name__ == "__main__":
    raise SystemExit(main())
