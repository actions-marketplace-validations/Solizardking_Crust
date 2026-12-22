#!/usr/bin/env python3
"""Compare the DLMM quotes with Meteora's own published client.

usage: python3 -m native.meteora_compare --package DIR [--cases N] [--write-vectors]

DIR is a folder where `npm install --ignore-scripts @meteora-ag/dlmm@1.9.17 bn.js@5` was run. The
client's `swapExactInQuoteAtBin` answers every case, without a connection, wallet or pool.
"""
import argparse
import json
from pathlib import Path
import subprocess

from native.swap_route import CAP, Q64, REFERENCE, ROOT, cases, check

VERSION = "1.9.17"
VECTORS = ROOT / "native/receipts/meteora-dlmm-vectors.json"
SIDES = {"x": "dlmm_sell_x", "y": "dlmm_sell_y"}


def questions(count, seed=2026):
    """(side, gross, rate, price, bin_out): the replay's cases, with the minimum left out."""
    seen = {}
    for side, name in SIDES.items():
        for w in cases(name, count, seed):
            price = w[2] * Q64 + w[3] if side == "x" else w[2]
            if price and w[1] <= CAP:                       # a bin has a price, and a pool's rate is capped
                seen[side, w[0], w[1], price, w[-2]] = None
    return list(seen)


def crust_words(q):
    side, gross, rate, price, bin_out = q
    return [gross, rate, *(divmod(price, Q64) if side == "x" else (price,)), bin_out, 0]


def ask(package, asked):
    text = "".join(" ".join(map(str, q)) + "\n" for q in asked)
    done = subprocess.run(["node", str(ROOT / "native/meteora_reference.js"), str(package)], input=text, text=True,
                          capture_output=True, check=True)
    answers = [tuple(map(int, line.split())) for line in done.stdout.splitlines()]
    check(len(answers) == len(asked), "the client skipped a case")
    return answers


def verdict(q, crust, answer):
    """How a quote relates to Meteora's answer, or None when they disagree."""
    (_, gross, _, _, bin_out), (used, out) = q, answer
    if crust is not None:
        return None if crust != out else "same output" if used == gross else "same output, Meteora leaves some input"
    if out == 0:
        return "refused: zero output"
    if out == bin_out:                                      # the bin is emptied
        return "refused: more than the bin holds" if used < gross else "refused: empties the bin exactly"
    return None


def compare(asked, answers, quote):
    tally = {}
    for q, answer in zip(asked, answers):
        got = quote(SIDES[q[0]], crust_words(q))
        kind = verdict(q, got, answer)
        check(kind, f"{q}: Meteora {answer}, Crust {got}")
        tally[kind] = tally.get(kind, 0) + 1
    return dict(sorted(tally.items()))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--package", type=Path, required=True)
    p.add_argument("--cases", type=int, default=3000)
    p.add_argument("--write-vectors", action="store_true", help="refresh the committed answers")
    a = p.parse_args()
    found = json.loads((a.package / "node_modules/@meteora-ag/dlmm/package.json").read_text(encoding="utf-8"))
    check(found["version"] == VERSION, f"expected @meteora-ag/dlmm {VERSION}, found {found['version']}")
    from compiler.sbpf_wide_expr import compile_wide_expr
    from native.swap_route_lean import source
    from native.wide_expr_bench import VM
    vm = VM()
    pids = {n: vm.deploy(compile_wide_expr(source(n))) for n in SIDES.values()}

    def quote(name, words):
        got = vm.run(pids[name], words)[0]
        check(got == REFERENCE[name](*words), f"{name}{words}: the program and the reference differ")
        return got
    asked = questions(a.cases)
    tally = compare(asked, ask(a.package, asked), quote)
    print(json.dumps({"cases": len(asked), **tally}, indent=2))
    if a.write_vectors:
        few = questions(40, 5)
        few = few[::max(1, len(few) // 1200)]
        rows = [" ".join(map(str, [*q, *r])) for q, r in zip(few, ask(a.package, few))]
        VECTORS.write_text(json.dumps({
            "client": {"package": "@meteora-ag/dlmm", "version": VERSION, "license": "ISC",
                       "called": "swapExactInQuoteAtBin, fee on input, no limit orders"},
            "full_run": {"cases": len(asked), **tally},
            "fields": ["side", "gross", "rate", "price", "bin_out", "amount_in", "amount_out"], "cases": rows},
            indent=0) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
