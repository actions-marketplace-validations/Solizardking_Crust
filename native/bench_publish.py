"""Turn one benchmark-loop report into the public feed for benchmarks.crust.trade.

    python -m native.bench_publish --report report.json --out DIR --run-id 1 \
        --run-number 1 --commit SHA --event push --date 2026-12-22T00:00:00Z

DIR holds latest.json, the full report of the newest run, and history.json, one
short row for each run. A failed run is published too, marked as failed. Running
this twice for one run changes nothing.
"""
import argparse
import json
import re
from pathlib import Path

SCHEMA = "crust/bench-feed/v1"
KEEP = 1500  # a year at one run every six hours
LANE = ("transactions", "accepted", "rejected", "mismatches", "cu_mean", "cu_max", "per_second")


def row(report, run):
    """The part of a report that the trend charts need."""
    return dict(run, passed=report["passed"], transactions=report["transactions"], shards=report["shards"],
                wrong_results=sum(t["mismatches"] for t in report["load"].values()),
                load={n: {k: t[k] for k in LANE} for n, t in report["load"].items()},
                fixed={n: {k: t["fixed"][k] for k in ("cu_mean", "cu_max")}
                       for n, t in report["targets"].items() if "fixed" in t},
                elf_bytes={n: t["elf_bytes"] for n, t in report["targets"].items()})


def update(history, report, run):
    """(latest or None, history): latest is None when a newer run is already there."""
    rows = {r["run_id"]: r for r in history.get("runs", [])}
    rows[run["run_id"]] = row(report, run)
    ordered = sorted(rows.values(), key=lambda r: r["run_number"])[-KEEP:]
    newest = ordered[-1]["run_id"] == run["run_id"]
    return (dict(report, schema=SCHEMA, kind="latest", run=run) if newest else None,
            {"schema": SCHEMA, "kind": "history", "runs": ordered})


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--report", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--run-id", type=int, required=True)
    p.add_argument("--run-number", type=int, required=True)
    p.add_argument("--commit", required=True)
    p.add_argument("--event", required=True, choices=("push", "schedule", "workflow_dispatch"))
    p.add_argument("--date", required=True)
    a = p.parse_args(argv)
    if not re.fullmatch(r"[0-9a-f]{40}", a.commit):
        p.error("--commit must be a full SHA")
    if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", a.date):
        p.error("--date must look like 2026-12-22T00:00:00Z")
    report = json.loads(a.report.read_text(encoding="utf-8"))
    if report.get("kind") != "report":
        p.error("--report is not a benchmark-loop report")
    a.out.mkdir(parents=True, exist_ok=True)
    path = a.out / "history.json"
    history = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    latest, history = update(history, report, {
        "run_id": a.run_id, "run_number": a.run_number, "commit": a.commit, "event": a.event, "date": a.date})
    path.write_text(json.dumps(history, separators=(",", ":")) + "\n", encoding="utf-8")
    if latest:
        (a.out / "latest.json").write_text(json.dumps(latest, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
