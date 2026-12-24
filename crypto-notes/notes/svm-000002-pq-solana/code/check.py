#!/usr/bin/env python3
"""Rerun every program in this folder and compare its output with the committed .out file.

    python3 code/check.py            # compare
    python3 code/check.py --record   # rewrite the .out files"""
import pathlib, subprocess, sys
here = pathlib.Path(__file__).resolve().parent
PROGRAMS = ("tx_sizes", "wots", "slh_dsa", "staging", "network", "zk", "designs")
failed = 0
for name in PROGRAMS:
    out = subprocess.run([sys.executable, f"{name}.py"], cwd=here, capture_output=True, text=True, check=True).stdout
    path = here / f"{name}.out"
    if "--record" in sys.argv:
        path.write_text(out)
        print(f"recorded {path.name}")
    elif not path.exists() or path.read_text() != out:
        failed += 1
        print(f"DIFFERS  {name}.py against {path.name}")
    else:
        print(f"ok       {name}.py")
sys.exit(1 if failed else 0)
