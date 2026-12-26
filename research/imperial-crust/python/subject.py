# SPDX-License-Identifier: Apache-2.0
"""Host adapter around compiled Crust functions. Independent reference stays separate."""
from __future__ import annotations

from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from compiler import interp  # noqa: E402
import reference  # noqa: E402


def load(name: str):
    source = (HERE / "crust" / name).read_text(encoding="utf-8")
    return interp.load_module(source), source


def call(module, fn: str, *args):
    return interp.call(module, fn, *args)


def split_unsigned(text: str, places: int) -> tuple[int, int]:
    whole, _, frac = text.partition(".")
    frac = (frac + ("0" * places))[:places]
    return int(whole), int(frac or "0")


def normalize_market(record: dict, module) -> dict:
    out = {
        "record_id": record["record_id"],
        "symbol": record["symbol"],
        "fields": {},
    }
    mapping = (
        ("mark_price", "usd_nano", 9, "usd_to_nano"),
        ("fill_price", "usd_nano", 9, "usd_to_nano"),
        ("verification_price", "usd_nano", 9, "usd_to_nano"),
        ("notional_usd", "usd_micro", 6, "usd_to_micro"),
    )
    for key, unit, places, fn in mapping:
        state = reference.field_state(record, key)
        code = call(module, "presence_code", state != "absent", state == "null")
        entry = {"state": state, "unit": unit, "presence_code": code}
        if state == "present":
            whole, frac = split_unsigned(record[key], places)
            entry["integer"] = call(module, fn, whole, frac)
            entry["text"] = record[key]
        out["fields"][key] = entry
    rate_state = reference.field_state(record, "funding_rate_pct_per_hour")
    rate_entry = {
        "state": rate_state,
        "unit": "rate_e9_per_hour",
        "presence_code": call(module, "presence_code", rate_state != "absent", rate_state == "null"),
    }
    if rate_state == "present":
        rate_entry["integer"] = reference.pct_per_hour_to_rate_e9(record["funding_rate_pct_per_hour"])
        rate_entry["text"] = record["funding_rate_pct_per_hour"]
    out["fields"]["funding_rate_pct_per_hour"] = rate_entry
    for key in ("halted", "book_age_ms", "served_at_ms"):
        state = reference.field_state(record, key)
        out["fields"][key] = {
            "state": state,
            "presence_code": call(module, "presence_code", state != "absent", state == "null"),
            "value": None if state != "present" else record[key],
        }
    return out


def display_cost(record: dict, module) -> dict:
    notional_state = reference.field_state(record, "notional_usd")
    fee_state = reference.field_state(record, "fee_bps")
    rate_state = reference.field_state(record, "funding_rate_pct_per_hour")
    hold_state = reference.field_state(record, "hold_seconds")
    builder_state = reference.field_state(record, "builder_fee_bps")
    result = {
        "record_id": record["record_id"],
        "side": record["side"],
        "fee": {"state": "unavailable"},
        "builder_fee": {"state": "unavailable" if builder_state != "present" else "pending"},
        "funding": {"state": "unavailable"},
        "round_trip_fee": {"state": "unavailable"},
    }
    if notional_state != "present" or fee_state != "present":
        return result
    notional = reference.usd_to_micro(record["notional_usd"])
    fee_bps = record["fee_bps"]
    fee = call(module, "trading_fee_micro", notional, fee_bps)
    cents, rem = call(module, "display_cents", fee), call(module, "display_remainder_micro", fee)
    recon = call(module, "reconcile_micro", cents, rem)
    result["fee"] = {
        "state": "present",
        "notional_micro": notional,
        "fee_bps": fee_bps,
        "fee_micro": fee,
        "display_cents": cents,
        "remainder_micro": rem,
        "reconciled_micro": recon,
    }
    rt = call(module, "round_trip_fee_micro", notional, fee_bps)
    result["round_trip_fee"] = {"state": "present", "fee_micro": rt}
    if builder_state == "present":
        bps = record["builder_fee_bps"]
        result["builder_fee"] = {
            "state": "present",
            "builder_bps": bps,
            "fee_micro": call(module, "builder_fee_micro", notional, bps),
        }
    elif builder_state == "null":
        result["builder_fee"] = {"state": "null"}
    if rate_state == "present" and hold_state == "present":
        text = record["funding_rate_pct_per_hour"]
        negative = text.startswith("-")
        mag = text[1:] if negative else text
        rate_e9 = reference.pct_per_hour_to_rate_e9(mag)
        seconds = record["hold_seconds"]
        amount = call(module, "funding_micro", notional, rate_e9, seconds)
        pays = call(module, "funding_signed_pay", record["side"] == "long", not negative)
        result["funding"] = {
            "state": "present",
            "rate_e9": rate_e9,
            "rate_negative": negative,
            "seconds": seconds,
            "amount_micro": amount,
            "position_pays": pays,
            "twostep": True,
        }
    elif rate_state == "null" or hold_state == "null":
        result["funding"] = {"state": "null"}
    return result


def dump(obj: object) -> bytes:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
