#!/usr/bin/env python3
"""table.py cells.csv...: the detection limits in cycles as a Markdown table, operations by processors."""
import csv, math, sys

rows = [r for f in sys.argv[1:] for r in csv.DictReader(open(f)) if r["lib"] != "control"]
column = lambda r: r["processor"] + ("" if r["switch"] == "none" else " +" + r["switch"])
short = lambda v: "–" if not math.isfinite(v) else f"{v:.2g}" if v < 10 else f"{v:.0f}"
MARK = {"differs": " ●", "open": " ○", "pass, shift only": "\\*", "pass, shared only": "s", "pass, no late limit": "†"}
cells = {}
for r in rows:
    text = "–" if r["verdict"] in ("noisy", "no classes") else short(float(r["limit_shift"])) + MARK.get(r["verdict"].removesuffix(", no finer test"), "")
    cells.setdefault(((r["lib"], r["set"], r["op"]), column(r)), []).append(text)
columns = list(dict.fromkeys(map(column, rows)))
print("| operation | cycles | " + " | ".join(columns) + " |\n|---|--:" + "|--:" * len(columns) + "|")
for op in dict.fromkeys((r["lib"], r["set"], r["op"]) for r in rows):
    cycles = sorted(float(r["cycles"]) for r in rows if (r["lib"], r["set"], r["op"]) == op)
    print(f"| {' '.join(op)} | {cycles[len(cycles) // 2]:,.0f} | " + " | ".join(" / ".join(cells.get((op, c), ())) for c in columns) + " |")
print("\n● a difference that recurs in fresh processes; ○ flagged, not settled; \\* single inputs not compared; † no limit for late calls; s measured beside an active sibling thread; – nothing claimed.")
