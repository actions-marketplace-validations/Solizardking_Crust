#!/usr/bin/env python3
"""Run the IMP-07 pairs fixtures through the Crust model and the independent reference.

Usage, from the repository root:
    python3 research/imperial-crust/pairs/run_pairs.py           # print the normalized results
    python3 research/imperial-crust/pairs/run_pairs.py --pin     # pin expect into fixtures/results
    python3 research/imperial-crust/pairs/run_pairs.py --check   # fail unless both sides reproduce

Every value on the model side is computed by the Crust functions in pairs_model.crust, run in
the repository's own source interpreter. The reference side runs reference_pairs.py, which was
written from NOTES.md and shares no code with the model. A case the two sides disagree on is a
failure. Output is deterministic: sorted keys, no timestamps.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import reference_pairs as ref  # noqa: E402
from compiler.interp import call, load_module  # noqa: E402

MODEL = HERE / "pairs_model.crust"
FIXTURES = HERE / "fixtures_pairs.json"
RESULTS = HERE / "results_pairs.json"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical(obj) -> str:
    return json.dumps(obj, indent=2, sort_keys=True) + "\n"


def evaluate(module, name: str, args: list[int]) -> int:
    return call(module, name, *args)


def build(module) -> dict:
    fixtures = json.loads(FIXTURES.read_text())
    rows = []
    problems = []
    for case in fixtures["cases"]:
        model_value = evaluate(module, case["fn"], case["args"])
        ref_value = ref.evaluate(case["fn"], case["args"])
        row = {
            "id": case["id"],
            "fn": case["fn"],
            "args": case["args"],
            "model": model_value,
            "reference": ref_value,
            "agree": model_value == ref_value,
        }
        if not row["agree"]:
            problems.append(f"{case['id']}: model {model_value} != reference {ref_value}")
        rows.append(row)
    accepted = sum(1 for r in rows if r["model"] == 0)
    results = {
        "schema": "imperial-crust/pairs-results/v1",
        "model_sha256": sha256(MODEL),
        "reference_sha256": sha256(HERE / "reference_pairs.py"),
        "fixtures_sha256": sha256(FIXTURES),
        "cases": len(rows),
        "accepted": accepted,
        "refused": len(rows) - accepted,
        "rows": rows,
        "problems": problems,
        "ok": not problems,
    }
    return results


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pin", action="store_true", help="write results_pairs.json from this run")
    parser.add_argument("--check", action="store_true", help="fail unless results_pairs.json is current")
    args = parser.parse_args()

    module = load_module(MODEL.read_text())
    results = build(module)
    text = canonical(results)

    if args.pin:
        RESULTS.write_text(text)
        print(f"pinned {results['cases']} cases: {results['accepted']} accepted, {results['refused']} refused")
        return 0 if results["ok"] else 1

    if args.check:
        if not RESULTS.exists():
            print("results_pairs.json is missing; run --pin first", file=sys.stderr)
            return 1
        pinned = RESULTS.read_text()
        if pinned != text:
            print("results_pairs.json is stale or the model changed", file=sys.stderr)
            for line in results["problems"]:
                print("PROBLEM:", line, file=sys.stderr)
            return 1
        if not results["ok"]:
            for line in results["problems"]:
                print("PROBLEM:", line, file=sys.stderr)
            return 1
        print(f"check OK: {results['cases']} cases, {results['accepted']} accepted, "
              f"{results['refused']} refused, model and reference agree")
        return 0

    print(text, end="")
    return 0 if results["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
