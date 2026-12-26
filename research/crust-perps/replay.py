#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Deterministic offline replay of fictional Crust Perps events.

No network, no quotes, no orders, no keys. Failures are structured.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(ROOT / "reference"))

from compiler.interp import call, load_module  # noqa: E402
import integer_ref  # noqa: E402

ACCOUNTING = (ROOT / "models" / "accounting.crust").read_text(encoding="utf-8")
EVENTS = (ROOT / "models" / "events.crust").read_text(encoding="utf-8")
KIND_MAP = {"fee_accrue": 1, "funding_settle": 2}
ADMIT_CODES = {
    1: "unknown_kind",
    2: "seq_gap",
    3: "timestamp_order",
    4: "timestamp_bound",
    5: "event_bound",
    6: "seq_zero",
}
APPLY_CODES = {
    1: "price_rejected",
    2: "price_rejected",
    3: "price_rejected",
    4: "price_rejected",
    5: "price_rejected",
    6: "price_rejected",
    7: "price_rejected",
    8: "unknown_direction",
    9: "insufficient_cash",
    10: "fee_pot_overflow",
    11: "conservation_failed",
    12: "receiver_overflow",
}
EVENT_FIELDS = (
    "schema",
    "seq",
    "ts_ms",
    "kind",
    "lots",
    "ticks",
    "fee_bps",
    "funding_ppm",
    "funding_dir",
)
MAX_INPUT_BYTES = 65536


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(obj: object) -> bytes:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")


def fail(code: str, index: int | None, detail: str) -> dict:
    return {"code": code, "index": index, "detail": detail}


def load_json_bounded(path: Path) -> object:
    data = path.read_bytes()
    if len(data) > MAX_INPUT_BYTES:
        raise ValueError("input exceeds bounded size")
    return json.loads(data.decode("utf-8"))


def require_int(name: str, value: object) -> int:
    if type(value) is not int or isinstance(value, bool):
        raise ValueError(f"{name} must be an integer")
    return value


def parse_tape(raw: object) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("tape must be an object")
    extra = set(raw) - {"schema", "market_id", "label", "initial", "events"}
    if extra:
        raise ValueError(f"unknown tape fields: {sorted(extra)}")
    if raw.get("schema") != "crust-perps-replay/v1":
        raise ValueError("unsupported tape schema")
    if raw.get("label") != "synthetic-offline":
        raise ValueError("tape must be labeled synthetic-offline")
    market_id = raw.get("market_id")
    if not isinstance(market_id, str) or not market_id.startswith("FICT:"):
        raise ValueError("market_id must be a FICT: label")
    initial = raw.get("initial")
    if not isinstance(initial, dict) or set(initial) != {"long_cash", "short_cash", "fee_pot"}:
        raise ValueError("initial book is incomplete")
    events = raw.get("events")
    if not isinstance(events, list):
        raise ValueError("events must be a list")
    if len(events) > integer_ref.MAX_EVENTS:
        raise ValueError("event_bound")
    parsed_events = []
    for i, event in enumerate(events):
        if not isinstance(event, dict):
            raise ValueError(f"event {i} must be an object")
        extra_e = set(event) - set(EVENT_FIELDS)
        if extra_e:
            raise ValueError(f"unknown event fields: {sorted(extra_e)}")
        missing = [f for f in EVENT_FIELDS if f not in event]
        if missing:
            raise ValueError(f"event {i} missing {missing}")
        if event["schema"] != "crust-perps-event/v1":
            raise ValueError("unsupported event schema")
        parsed_events.append(
            {
                "schema": event["schema"],
                "seq": require_int("seq", event["seq"]),
                "ts_ms": require_int("ts_ms", event["ts_ms"]),
                "kind": event["kind"],
                "lots": require_int("lots", event["lots"]),
                "ticks": require_int("ticks", event["ticks"]),
                "fee_bps": require_int("fee_bps", event["fee_bps"]),
                "funding_ppm": require_int("funding_ppm", event["funding_ppm"]),
                "funding_dir": require_int("funding_dir", event["funding_dir"]),
            }
        )
    return {
        "schema": raw["schema"],
        "market_id": market_id,
        "label": raw["label"],
        "initial": {
            "long_cash": require_int("long_cash", initial["long_cash"]),
            "short_cash": require_int("short_cash", initial["short_cash"]),
            "fee_pot": require_int("fee_pot", initial["fee_pot"]),
        },
        "events": parsed_events,
    }


def expand_bound_case(case: dict) -> dict:
    tape = json.loads(json.dumps(case["tape"]))
    if case["id"] != "too-many-events":
        return tape
    events = []
    for i in range(integer_ref.MAX_EVENTS + 1):
        events.append(
            {
                "schema": "crust-perps-event/v1",
                "seq": i + 1,
                "ts_ms": 1_000 + i,
                "kind": "fee_accrue",
                "lots": 1,
                "ticks": 1,
                "fee_bps": 0,
                "funding_ppm": 0,
                "funding_dir": 0,
            }
        )
    tape["events"] = events
    return tape


class Engine:
    def __init__(self) -> None:
        self.accounting = load_module(ACCOUNTING)
        self.events = load_module(EVENTS)

    def admit(self, kind: int, seq: int, ts_ms: int, prev_seq: int, prev_ts: int, count: int) -> int:
        crust = call(self.events, "admit_error", kind, seq, ts_ms, prev_seq, prev_ts, count)
        ref = integer_ref.admit_error(kind, seq, ts_ms, prev_seq, prev_ts, count)
        if crust != ref:
            raise AssertionError(f"admit parity mismatch: crust={crust} ref={ref}")
        return crust

    def apply_fee(self, event: dict, book: dict) -> tuple[int, dict]:
        args = (
            event["lots"],
            event["ticks"],
            event["fee_bps"],
            event["funding_ppm"],
            event["funding_dir"],
            book["long_cash"],
            book["short_cash"],
            book["fee_pot"],
        )
        code = call(self.accounting, "fee_apply_error", *args)
        ref = integer_ref.fee_apply(*args)
        if bool(code == 0) != bool(ref["ok"]) or (code != 0 and code != ref["code"]):
            raise AssertionError(f"fee parity mismatch: crust={code} ref={ref}")
        if code != 0:
            return code, book
        nxt = {
            "long_cash": call(
                self.accounting,
                "fee_next_long",
                event["lots"],
                event["ticks"],
                event["fee_bps"],
                event["funding_dir"],
                book["long_cash"],
            ),
            "short_cash": call(
                self.accounting,
                "fee_next_short",
                event["lots"],
                event["ticks"],
                event["fee_bps"],
                event["funding_dir"],
                book["short_cash"],
            ),
            "fee_pot": call(
                self.accounting,
                "fee_next_pot",
                event["lots"],
                event["ticks"],
                event["fee_bps"],
                book["fee_pot"],
            ),
        }
        if (nxt["long_cash"], nxt["short_cash"], nxt["fee_pot"]) != (
            ref["long_cash"],
            ref["short_cash"],
            ref["fee_pot"],
        ):
            raise AssertionError("fee post-state parity mismatch")
        return 0, nxt

    def apply_funding(self, event: dict, book: dict) -> tuple[int, dict]:
        args = (
            event["lots"],
            event["ticks"],
            event["fee_bps"],
            event["funding_ppm"],
            event["funding_dir"],
            book["long_cash"],
            book["short_cash"],
            book["fee_pot"],
        )
        code = call(self.accounting, "funding_apply_error", *args)
        ref = integer_ref.funding_apply(*args)
        if bool(code == 0) != bool(ref["ok"]) or (code != 0 and code != ref["code"]):
            raise AssertionError(f"funding parity mismatch: crust={code} ref={ref}")
        if code != 0:
            return code, book
        nxt = {
            "long_cash": call(
                self.accounting,
                "funding_next_long",
                event["lots"],
                event["ticks"],
                event["funding_ppm"],
                event["funding_dir"],
                book["long_cash"],
            ),
            "short_cash": call(
                self.accounting,
                "funding_next_short",
                event["lots"],
                event["ticks"],
                event["funding_ppm"],
                event["funding_dir"],
                book["short_cash"],
            ),
            "fee_pot": book["fee_pot"],
        }
        if (nxt["long_cash"], nxt["short_cash"], nxt["fee_pot"]) != (
            ref["long_cash"],
            ref["short_cash"],
            ref["fee_pot"],
        ):
            raise AssertionError("funding post-state parity mismatch")
        return 0, nxt


def replay_tape(raw: object, engine: Engine | None = None) -> dict:
    engine = engine or Engine()
    failures: list[dict] = []
    try:
        tape = parse_tape(raw)
    except ValueError as exc:
        detail = str(exc)
        code = "event_bound" if detail == "event_bound" else "parse_rejected"
        failures.append(fail(code, None, detail))
        return receipt(False, None, 0, None, failures, raw)

    book = dict(tape["initial"])
    prev_seq = 0
    prev_ts = 0
    applied = 0
    for index, event in enumerate(tape["events"]):
        kind_name = event["kind"]
        kind = KIND_MAP.get(kind_name, 0)
        admit = engine.admit(kind, event["seq"], event["ts_ms"], prev_seq, prev_ts, applied)
        if admit != 0:
            failures.append(fail(ADMIT_CODES[admit], index, f"admit_error={admit}"))
            return receipt(False, tape["market_id"], applied, book, failures, tape)
        if kind_name == "fee_accrue":
            code, book = engine.apply_fee(event, book)
        else:
            code, book = engine.apply_funding(event, book)
        if code != 0:
            failures.append(fail(APPLY_CODES.get(code, "apply_rejected"), index, f"apply_error={code}"))
            return receipt(False, tape["market_id"], applied, book, failures, tape)
        prev_seq = event["seq"]
        prev_ts = event["ts_ms"]
        applied += 1
    return receipt(True, tape["market_id"], applied, book, failures, tape)


def receipt(ok: bool, market_id: str | None, applied: int, book: dict | None,
            failures: list[dict], tape: object) -> dict:
    tape_bytes = canonical(tape) if isinstance(tape, dict) else b""
    return {
        "schema": "crust-perps-receipt/v1",
        "accounting_schema": "crust-perps-accounting-record/v1",
        "label": "synthetic-offline",
        "ok": ok,
        "market_id": market_id,
        "events_applied": applied,
        "final": book,
        "failures": failures,
        "source": {
            "accounting_crust_sha256": sha256_text(ACCOUNTING),
            "events_crust_sha256": sha256_text(EVENTS),
            "integer_ref_sha256": sha256_text((ROOT / "reference" / "integer_ref.py").read_text(encoding="utf-8")),
        },
        "model": {
            "kind": "offline-fictional-accounting",
            "engine": "compiler.interp + independent integer_ref",
        },
        "artifact": {
            "tape_sha256": sha256_bytes(tape_bytes) if tape_bytes else None,
            "receipt_note": "local replay artifact, not a compiled sBPF proof",
        },
        "live_router": False,
        "quote_validity": False,
        "custody": False,
        "returns": False,
        "deployed_code_proof": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tape", nargs="?", default=str(ROOT / "fixtures" / "synthetic_tape.json"))
    parser.add_argument("--negative", action="store_true")
    args = parser.parse_args()
    engine = Engine()
    if args.negative:
        bundle = load_json_bounded(ROOT / "fixtures" / "negative_tapes.json")
        results = []
        for case in bundle["cases"]:
            rec = replay_tape(expand_bound_case(case), engine)
            got = rec["failures"][0]["code"] if rec["failures"] else None
            results.append(
                {
                    "id": case["id"],
                    "expect_code": case["expect_code"],
                    "got_code": got,
                    "ok": (not rec["ok"]) and got == case["expect_code"],
                    "receipt": rec,
                }
            )
        out = {
            "schema": "crust-perps-negative-receipt/v1",
            "label": "synthetic-offline",
            "passed": all(r["ok"] for r in results),
            "cases": results,
        }
        json.dump(out, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
        return 0 if out["passed"] else 1
    rec = replay_tape(load_json_bounded(Path(args.tape)), engine)
    json.dump(rec, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")
    return 0 if rec["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
