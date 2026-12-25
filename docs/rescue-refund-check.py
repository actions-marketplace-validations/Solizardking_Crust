#!/usr/bin/env python3
"""Scoped verification for the MB-01 native Crust refund model (#418).

Runs `crust program` on the good program and on each broken variant:

- examples/programs/rescue_refund.crust must prove every rule
  (exit 0, "PROVED"): refund only at or after the deadline, exact
  collateral, only to the owner's recorded escrow, at most once.
- Each examples/rescue-refund/broken_*.crust keeps the same stated
  rules but breaks one of those four mechanisms; the prover must
  refuse it (exit 1, at least one BROKEN rule). A broken variant
  that proves is a failure of this check, not a pass.

This is offline and synthetic: made-up accounts and values, no real
wallets, keys, funds, markets or deployment. Needs z3-solver (see
docs/write-a-program.md):

    python3 -m pip install z3-solver==5.5.0
    python3 docs/rescue-refund-check.py

Each proof takes roughly 40 seconds, so the whole check takes about
three minutes.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GOOD = ROOT / "examples/programs/rescue_refund.crust"
BROKEN = sorted((ROOT / "examples/rescue-refund").glob("broken_*.crust"))


def prove(path, out_dir):
    run = subprocess.run(
        [sys.executable, str(ROOT / "crust"), "program", str(path),
         "--out-dir", out_dir],
        capture_output=True, text=True, cwd=ROOT)
    return run.returncode, run.stdout + run.stderr


def main():
    failures = []
    with tempfile.TemporaryDirectory() as tmp:
        code, out = prove(GOOD, tmp)
        proved = [line for line in out.splitlines() if ": PROVED." in line]
        if code == 0 and proved and "BROKEN" not in out:
            print(f"good {GOOD.relative_to(ROOT)}: {proved[0].strip()}")
        else:
            failures.append(GOOD.name)
            print(f"FAIL good {GOOD.relative_to(ROOT)}: exit {code}")
            print(out)
        for path in BROKEN:
            code, out = prove(path, tmp)
            broken = [line.split("BROKEN", 1)[1].strip()
                      for line in out.splitlines() if line.startswith("BROKEN")]
            if code != 0 and broken:
                print(f"broken {path.name}: refused, "
                      f"{len(broken)} rule(s) broken, first: {broken[0]}")
            else:
                failures.append(path.name)
                print(f"FAIL broken {path.name}: exit {code}, "
                      f"expected refusal with a BROKEN rule")
                print(out)
    if failures:
        print("FAILED:", ", ".join(failures))
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
