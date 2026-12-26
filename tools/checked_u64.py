#!/usr/bin/env python3
"""Regenerate and check the checked-u64 example, examples/checked-u64.

    python3 -B tools/checked_u64.py            # check Margin.lean (needs Lean 4.36.0)
    python3 -B tools/checked_u64.py --write    # regenerate its generated part, then check

Margin.lean is the output of compiler/codegen_lean.py for margin.crust followed by
hand-written proofs. The check regenerates that output from the Crust source, puts the
proofs after it, and gives the result to prover/lean_audit.py: Lean, a kernel replay,
and the axioms of every theorem. So the proofs are always about freshly generated text.
Lean is $CRUST_LEAN, else the elan one, else `lean` on PATH.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from compiler.codegen_lean import generate_checked_module  # noqa: E402
from compiler.interp import load_module  # noqa: E402
from prover.engine import find_lean, lean_version  # noqa: E402
from prover.lean_audit import audit  # noqa: E402

SOURCE = ROOT / "examples" / "checked-u64" / "margin.crust"
LEAN = SOURCE.with_name("Margin.lean")
NAMESPACE = "Crust.CheckedMargin"
END = f"\nend {NAMESPACE}\n"


def generated():
    return generate_checked_module(load_module(SOURCE.read_text(encoding="utf-8")), NAMESPACE)


def proofs():
    """Everything after the generated namespace closes for the first time."""
    return LEAN.read_text(encoding="utf-8").split(END, 1)[1]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--write", action="store_true", help="rewrite the generated part")
    args = parser.parse_args(argv)
    text = generated() + proofs()
    if args.write:
        LEAN.write_text(text, encoding="utf-8", newline="\n")
    elif text != LEAN.read_text(encoding="utf-8"):
        print("FAIL: Margin.lean is not what margin.crust generates; run with --write")
        return 1
    lean = find_lean()
    if not lean:
        print("FAIL: Lean not found: set CRUST_LEAN")
        return 1
    print(lean_version(lean))
    result = audit(lean, text)
    print(result.log, end="")  # what the `#print axioms` lines of the file say
    if not result.accepted:
        print(f"FAIL: {result.reason}")
        return 1
    print(f"PASS: {len(result.theorems)} theorems about the regenerated module; "
          "kernel replay and standard axioms only")
    return 0


if __name__ == "__main__":
    sys.exit(main())
