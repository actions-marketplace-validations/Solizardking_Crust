#!/usr/bin/env python3
"""Negative controls: each broken variant of set_scoreboard must be reported NOT PROVED.

    python3 examples/programs/set_scoreboard/check_broken.py

Runs `./crust program` on every broken_*.crust next to this file and fails if any
of them is proved, or if the unmodified program is not proved. Needs the pinned Z3.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def prove(source, out):
    run = subprocess.run([str(ROOT / "crust"), "program", str(source), "--out-dir", str(out)],
                         cwd=ROOT, capture_output=True, text=True)
    summary = [l for l in run.stdout.splitlines() if l.startswith("set_scoreboard:")]
    broken = [l.strip() for l in run.stdout.splitlines() if l.strip().startswith("BROKEN")]
    return run.returncode, (summary[-1] if summary else run.stdout.strip() or run.stderr.strip()), broken


def main():
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        code, summary, _ = prove(HERE / "set_scoreboard.crust", Path(tmp) / "ok")
        print(f"set_scoreboard.crust: {summary}")
        if code != 0 or "PROVED." not in summary or "NOT PROVED" in summary:
            failures += 1
        variants = sorted(HERE.glob("broken_*.crust"))
        for v in variants:
            code, summary, broken = prove(v, Path(tmp) / v.stem)
            print(f"{v.name}: {summary}")
            for b in broken:
                print(f"    {b}")
            if code == 0 or "NOT PROVED" not in summary:
                print(f"    UNEXPECTED: {v.name} was not refused")
                failures += 1
    if failures:
        print(f"negative controls: {failures} unexpected result(s)")
        return 1
    print(f"negative controls: {len(variants)} of {len(variants)} broken variants refused, original proved")
    return 0


if __name__ == "__main__":
    sys.exit(main())
