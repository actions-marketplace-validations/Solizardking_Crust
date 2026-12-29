#!/usr/bin/env python3
"""Run the BUILD-11 reservation fixtures through the Crust model and the independent reference.

Usage, from the repository root:
    python3 research/native-build/build-11/run_reservations.py           # print the results
    python3 research/native-build/build-11/run_reservations.py --pin     # pin the expectations
    python3 research/native-build/build-11/run_reservations.py --check   # fail unless both agree

Every value on the model side is computed by the Crust functions in reservation_model.crust,
run in the repository's own source interpreter. The reference side runs
reference_reservations.py, written from NOTES.md and sharing no code with the model. A case the
two sides disagree on is a failure. Output is deterministic: sorted keys, no timestamps.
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

import reference_reservations as ref  # noqa: E402
from compiler.interp import call, load_module  # noqa: E402

STATUS_FNS = {"request_status", "reserve_status", "return_status", "held_status"}

MODEL = HERE / "reservation_model.crust"
FIXTURES = HERE / "fixtures_reservations.json"
RESULTS = HERE / "results_reservations.json"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical(obj) -> str:
    return json.dumps(obj, indent=2, sort_keys=True) + "\n"


def build(module) -> dict:
    fixtures = json.loads(FIXTURES.read_text())
    rows = []
    problems = []
    for case in fixtures["cases"]:
        model_value = int(call(module, case["fn"], *case["args"]))
        ref_value = ref.evaluate(case["fn"], case["args"])
        row = {
            "id": case["id"],
            "fn": case["fn"],
            "args": case["args"],
            "statement": case.get("statement", ""),
            "model": model_value,
            "reference": ref_value,
            "agree": model_value == ref_value,
        }
        if not row["agree"]:
            problems.append(f"{case['id']}: model {model_value} != reference {ref_value}")
        rows.append(row)
    status_rows = [r for r in rows if r["fn"] in STATUS_FNS]
    value_rows = [r for r in rows if r["fn"] not in STATUS_FNS]
    accepted = sum(1 for r in status_rows if r["model"] == 0)
    return {
        "schema": "native-build/build-11-results/v2",
        "model_sha256": sha256(MODEL),
        "reference_sha256": sha256(HERE / "reference_reservations.py"),
        "fixtures_sha256": sha256(FIXTURES),
        "cases": len(rows),
        "status_cases": len(status_rows),
        "accepted": accepted,
        "refused": len(status_rows) - accepted,
        "value_cases": len(value_rows),
        "value_functions": sorted({r["fn"] for r in value_rows}),
        "rows": rows,
        "problems": problems,
        "ok": not problems,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pin", action="store_true", help="write results_reservations.json")
    parser.add_argument("--check", action="store_true", help="fail unless the pinned results are current")
    args = parser.parse_args()

    results = build(load_module(MODEL.read_text()))
    text = canonical(results)

    if args.pin:
        RESULTS.write_text(text)
        print(f"pinned {results['cases']} cases: {results['status_cases']} status cases "
              f"({results['accepted']} accepted, {results['refused']} refused) and "
              f"{results['value_cases']} value comparisons")
        return 0 if results["ok"] else 1

    if args.check:
        if not RESULTS.exists():
            print("results_reservations.json is missing; run --pin first", file=sys.stderr)
            return 1
        if RESULTS.read_text() != text or not results["ok"]:
            for line in results["problems"]:
                print("PROBLEM:", line, file=sys.stderr)
            if RESULTS.read_text() != text:
                print("results_reservations.json is stale or the model changed", file=sys.stderr)
            return 1
        print(f"check OK: {results['cases']} cases, {results['status_cases']} status cases "
              f"({results['accepted']} accepted, {results['refused']} refused), "
              f"{results['value_cases']} value comparisons, model and reference agree")
        return 0

    print(text, end="")
    return 0 if results["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
