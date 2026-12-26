#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Local host benchmark for fictional Crust Perps parse, arithmetic and serialize.

Compile timing and replay timing are reported separately. This script never
opens a network connection and never calls a public trading endpoint.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "reference"))

from compiler.interp import call, load_module  # noqa: E402
import integer_ref  # noqa: E402
import replay  # noqa: E402

WORKLOAD_PATH = ROOT / "fixtures" / "synthetic_tape.json"


def ns() -> int:
    return time.perf_counter_ns()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="tiny iteration counts")
    parser.add_argument("--iters", type=int, default=0)
    args = parser.parse_args()
    iters = args.iters or (20 if args.smoke else 200)

    raw = WORKLOAD_PATH.read_bytes()
    compile_start = ns()
    accounting = load_module((ROOT / "models" / "accounting.crust").read_text(encoding="utf-8"))
    events = load_module((ROOT / "models" / "events.crust").read_text(encoding="utf-8"))
    compile_ns = ns() - compile_start

    parse_start = ns()
    parsed = None
    for _ in range(iters):
        parsed = replay.parse_tape(json.loads(raw.decode("utf-8")))
    parse_ns = ns() - parse_start

    arith_start = ns()
    for _ in range(iters):
        call(accounting, "fee_floor", 1_000, 25)
        call(accounting, "funding_floor", 1_000, 2000)
        integer_ref.fee_floor(1_000, 25)
        integer_ref.funding_floor(1_000, 2000)
        call(events, "admit_error", 1, 1, 1_000, 0, 0, 0)
    arith_ns = ns() - arith_start

    engine = replay.Engine()
    replay_start = ns()
    last = None
    for _ in range(iters):
        last = replay.replay_tape(parsed, engine)
    replay_ns = ns() - replay_start

    ser_start = ns()
    blob = b""
    for _ in range(iters):
        blob = replay.canonical(last)
    ser_ns = ns() - ser_start

    report = {
        "schema": "crust-perps-bench/v1",
        "label": "synthetic-offline",
        "workload": "fixtures/synthetic_tape.json",
        "iters": iters,
        "compile_ns": compile_ns,
        "parse_ns": parse_ns,
        "arithmetic_ns": arith_ns,
        "replay_ns": replay_ns,
        "serialize_ns": ser_ns,
        "serialized_bytes": len(blob),
        "replay_ok": bool(last and last["ok"]),
        "network": False,
        "public_trading_endpoint": False,
        "note": "Host timings on one machine. Not a ranking, CU claim, or live-router measurement.",
    }
    json.dump(report, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")
    return 0 if report["replay_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
