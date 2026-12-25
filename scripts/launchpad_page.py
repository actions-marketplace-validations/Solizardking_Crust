#!/usr/bin/env python3
"""Check that every number on site/launchpad.html comes from the committed receipts..

The page marks a number with ``data-cu="program.operation"`` or keeps it in a fixed phrase, see ``phrases``.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE, RESULTS = ROOT / "site/launchpad.html", ROOT / "examples/launchpad/results"


def receipts():
    return {n: json.loads((RESULTS / f"{n}.json").read_text(encoding="utf-8")) for n in ("proof", "replay", "walk", "live")} | {
        n: json.loads((ROOT / f"examples/launchpad/entries/{e}/my-result.json").read_text(encoding="utf-8"))
        for n, e in (("entry", "0sumTX"), ("hand", "0sumTX-round2"))}


def units(r):
    pick = lambda v: v["median"] if isinstance(v, dict) else v
    programs = {**r["replay"]["compute_units"], **{n: r[n]["compute_units"]["rust"] for n in ("entry", "hand")}}
    return {f"{p}.{op}": pick(v) for p, ops in programs.items() for op, v in ops.items()}


def phrases(r):
    """Text the page has to contain, one entry per number."""
    cu, pq = r["replay"]["compute_units"], next(s for s in r["walk"]["steps"] if "ML-DSA-44" in s["step"])
    return [f"{sum(x['status'] == 'proved' for x in r['proof']['rules'])} rules proved",
            f"{r['replay']['parity']['cases']:,} trades, {r['replay']['parity']['disagreements']} differences",
            f"Median of {cu['crust']['buy']['trades']:,} accepted buys", f"Median of {cu['crust']['sell']['trades']:,} accepted sells",
            f"It costs up to {pq['compute_units']:,} compute units", f"in {r['live']['transactions']} real transactions", f"refused all {r['live']['refused']} attacks"]


def check(text, r):
    """Problems with the page, as a list of sentences."""
    shown, want = dict(re.findall(r'data-cu="([\w.]+)">([\d,]+)<', text)), units(r)
    bad = [f"{k}: page {shown.get(k)}, receipt {v:,}" for k, v in want.items() if shown.get(k) != f"{v:,}"]
    for k, width in re.findall(r'data-cu="([\w.]+)">[^%]*?width:([\d.]+)%', text):
        top = max(v for n, v in want.items() if n.split(".")[1] == k.split(".")[1])
        if abs(float(width) - 100 * want[k] / top) > 0.06:
            bad.append(f"{k}: the bar is not to scale")
    return bad + [f"missing: {p}" for p in phrases(r) if p not in text]


if __name__ == "__main__":
    problems = check(PAGE.read_text(encoding="utf-8"), receipts())
    print("\n".join(problems) or "every number on the launchpad page matches its receipt")
    sys.exit(bool(problems))
