#!/usr/bin/env python3
"""Fill the numbers on site/competition.html from the committed receipts.

    python3 scripts/competition_page.py           # write them
    python3 scripts/competition_page.py --check   # only look

The page marks a number with ``data-cu="program.operation"``, a bar with ``data-bar`` and a column with ``data-tall``.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE, LAUNCHPAD = ROOT / "site/competition.html", ROOT / "examples/launchpad"
# name on the page: (receipt, name in the receipt). An entry's receipt also has the Crust it raced against.
PROGRAMS = {
    "r1.crust": ("entries/0sumTX/my-result.json", "crust"),
    "r1.entry": ("entries/0sumTX/my-result.json", "rust"),
    "r2.crust": ("entries/0sumTX-round2/my-result.json", "crust"),
    "r2.entry": ("entries/0sumTX-round2/my-result.json", "rust"),
    "r3.crust": ("results/round-3.json", "crust"),
    "rust_tuned": ("results/replay.json", "rust_tuned"),
    "rust": ("results/replay.json", "rust"),
    "mainnet": ("results/replay.json", "mainnet"),
}


def receipt(path):
    return json.loads((LAUNCHPAD / path).read_text(encoding="utf-8"))


def numbers():
    out = {}
    for name, (path, key) in PROGRAMS.items():
        r = receipt(path)
        cu, claim = r["compute_units"][key], r["compute_units"][key]["claim_fees"]
        for op in ("buy", "sell"):
            out[f"{name}.{op}"], out[f"{name}.{op}.worst"] = cu[op]["median"], cu[op]["worst"]
        out |= {f"{name}.claim_fees": claim, f"{name}.total": cu["buy"]["median"] + cu["sell"]["median"] + claim,
                f"{name}.per_million": 10 ** 6 // cu["buy"]["median"], f"{name}.bytes": r["programs"][key]["elf_bytes"]}
    for op in ("buy", "sell", "claim_fees"):
        out[f"lead.{op}"] = out[f"r2.entry.{op}"] - out[f"r3.crust.{op}"]
    for name, key in (("r3.crust", "crust"), ("r2.entry", "rust")):
        more = receipt("results/round-3.json")["more_compute_units"][key]
        out |= {f"{name}.ordinary": more["buys_from_0.001_sol"]["median"], f"{name}.refused_buys": more["refused_buys"]["median"]}
    replay = receipt("results/replay.json")
    proved = lambda path: sum(rule["status"] == "proved" for rule in receipt(path)["rules"])
    return out | {"facts.cases": replay["parity"]["cases"], "facts.disagreements": replay["parity"]["disagreements"],
                  "facts.bad_calls": replay["bad_calls_refused"]["crust"], "facts.rules": proved("results/proof.json"),
                  "r2.entry.rules": proved("entries/0sumTX-round2/proof.json")}


def fill(text):
    n = numbers()
    text = re.sub(r'(data-cu="([\w.]+)">)[\d,]*<', lambda m: f"{m[1]}{n[m[2]]:,}<", text)
    for kind, side in (("bar", "width"), ("tall", "height")):
        marks = rf'(data-{kind}="([\w.]+)" style="{side}:)[\d.]+%'
        top = max(n[key] for _, key in re.findall(marks, text))
        text = re.sub(marks, lambda m: f"{m[1]}{100 * n[m[2]] / top:.2f}%", text)
    return text


if __name__ == "__main__":
    old = PAGE.read_text(encoding="utf-8")
    new = fill(old)
    if "--check" not in sys.argv:
        PAGE.write_text(new, encoding="utf-8", newline="\n")
    elif new != old:
        sys.exit("site/competition.html does not match the receipts. Run scripts/competition_page.py")
    print("every number on the competition page matches its receipt")
