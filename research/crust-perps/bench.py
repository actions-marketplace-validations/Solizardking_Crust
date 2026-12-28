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

import replay  # noqa: E402

WORKLOAD_PATH = ROOT / "fixtures" / "synthetic_tape.json"


def ns() -> int:
    return time.perf_counter_ns()


# The book is pinned by test_positive_replay. Check it outside the timers.
PINNED_BOOK = {"long_cash": 4996, "short_cash": 5001, "fee_pot": 3}
PINNED_EVENTS = 3
PINNED_TAPE_SHA256 = "9247deb09c22a5ad4754079f363d3f6cd6f55fe725b55bb848167faa02074b49"


def arithmetic_pass(parsed: dict, engine: replay.Engine) -> dict:
    """Time stateful Crust and integer-reference accounting on each event."""
    book = dict(parsed["initial"])
    for event in parsed["events"]:
        if event["kind"] == "fee_accrue":
            code, book = engine.apply_fee(event, book)
        elif event["kind"] == "funding_settle":
            code, book = engine.apply_funding(event, book)
        else:
            raise ValueError("unknown event kind")
        if code:
            raise ValueError(f"accounting rejected event {event['seq']} with code {code}")
    return book


def measure(raw: bytes, iters: int) -> dict:
    if iters <= 0:
        raise ValueError("iterations must be positive")
    if len(raw) > replay.MAX_INPUT_BYTES:
        raise ValueError("input exceeds bounded size")

    start = ns()
    engine = replay.Engine()
    compile_ns = ns() - start

    parse_ns = arith_ns = replay_ns = ser_ns = 0
    ok = True
    for _ in range(iters):
        start = ns()
        parsed = replay.parse_tape(json.loads(raw.decode("utf-8")))
        parse_ns += ns() - start

        start = ns()
        book = arithmetic_pass(parsed, engine)
        arith_ns += ns() - start

        start = ns()
        last = replay.replay_tape(parsed, engine)
        replay_ns += ns() - start

        start = ns()
        blob = replay.canonical(last)
        ser_ns += ns() - start

        # Verify every iteration outside all four timers. Distinct tapes may
        # produce identical balances after integer rounding.
        tape_hash = replay.sha256_bytes(replay.canonical(parsed))
        expected = json.dumps(
            last, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")
        valid = (
            last["ok"] is True
            and not last["failures"]
            and last["events_applied"] == len(parsed["events"]) == PINNED_EVENTS
            and last["artifact"]["tape_sha256"] == tape_hash == PINNED_TAPE_SHA256
            and last["final"] == book == PINNED_BOOK
            and blob == expected
        )
        ok = ok and valid

    return {
        "schema": "crust-perps-bench/v1",
        "label": "synthetic-offline",
        "workload": "fixtures/synthetic_tape.json",
        "workload_sha256": replay.sha256_bytes(raw),
        "canonical_tape_sha256": tape_hash,
        "receipt_sha256": replay.sha256_bytes(blob),
        "source": last["source"],
        "toolchain": {
            "python": sys.version,
            "implementation": sys.implementation.name,
            "platform": sys.platform,
            "interp_sha256": replay.sha256_bytes((REPO / "compiler" / "interp.py").read_bytes()),
        },
        "iters": iters,
        "events_per_iteration": len(parsed["events"]),
        "compile_ns": compile_ns,
        "parse_ns": parse_ns,
        "arithmetic_ns": arith_ns,
        "replay_ns": replay_ns,
        "serialize_ns": ser_ns,
        "serialized_bytes": len(blob),
        "final": last["final"],
        "replay_ok": ok,
        "network": False,
        "public_trading_endpoint": False,
        "note": (
            "Offline host observations only. No ranking, Solana CU or live-router inference. "
            "Compile measures one interpreter engine load after imports. Other times are "
            "totals across iterations, including timer overhead. "
            "Arithmetic includes integer-reference parity checks. "
            "Replay also validates the tape and builds a receipt, including source hashing. "
            "Overlapping timings must not be added."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="tiny iteration counts")
    parser.add_argument("--iters", type=int)
    args = parser.parse_args()
    iters = args.iters if args.iters is not None else (20 if args.smoke else 200)
    if iters < 1:
        parser.error("--iters must be positive")
    report = measure(WORKLOAD_PATH.read_bytes(), iters)
    json.dump(report, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")
    return 0 if report["replay_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
