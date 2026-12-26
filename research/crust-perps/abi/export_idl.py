#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Write the research perps-accounting ABI manifest and Anchor/Codama IDL.

This is a research mapping of the shared fixed-point kernels. It is not a
deployed program and not a live trading ABI.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from compiler.abi_manifest import SCHEMA, validate_manifest  # noqa: E402
from compiler.anchor_idl import (  # noqa: E402
    account_discriminator,
    instruction_discriminator,
)
from compiler.idl_export import dumps, export_idl  # noqa: E402

PROGRAM = "crust_perps_accounting"


def disc(raw: bytes) -> dict:
    return {
        "bytes": list(raw),
        "hex": raw.hex(),
        "u64": int.from_bytes(raw, "little"),
    }


def ix(name: str, args: list[tuple[str, str]], docs: str) -> dict:
    raw = instruction_discriminator(name)
    encoded = []
    offset = 8
    for arg_name, arg_type in args:
        encoded.append(
            {
                "name": arg_name,
                "type": arg_type,
                "offset": offset,
                "bytes": 8,
                "variable": False,
            }
        )
        offset += 8
    return {
        "name": name,
        "rustName": name,
        "preimage": f"global:{name}",
        "discriminator": disc(raw),
        "bytes": offset,
        "accounts": [
            {"name": "out", "isSigner": False, "isWritable": True},
        ],
        "args": encoded,
        "docs": [docs],
    }


def manifest() -> dict:
    account_raw = account_discriminator("AccountingOut")
    return {
        "schema": SCHEMA,
        "program": PROGRAM,
        "version": "0.1.0",
        "address": "11111111111111111111111111111111",
        "idlSpec": "0.1.0",
        "byteOrder": "little",
        "discriminator": {
            "bytes": 8,
            "instructionPrefix": "global:",
            "accountPrefix": "account:",
            "eventPrefix": "event:",
        },
        "customErrorOffset": 6000,
        "instructions": [
            ix(
                "fee_floor_lots",
                [("lots", "u64"), ("ticks", "u64"), ("fee_bps", "u64")],
                "floor(lots * ticks * fee_bps / fee_denom_bps). PERPS lots/ticks units.",
            ),
            ix(
                "funding_floor_lots",
                [("lots", "u64"), ("ticks", "u64"), ("funding_ppm", "u64")],
                "floor(lots * ticks * funding_ppm / funding_denom_ppm). PERPS funding_ppm units.",
            ),
            ix(
                "fee_micro",
                [("notional_micro", "u64"), ("fee_bps", "u64"), ("scale", "u64")],
                "floor(notional_micro * fee_bps / scale). Imperial wide_fee units.",
            ),
            ix(
                "funding_micro",
                [
                    ("notional_micro", "u64"),
                    ("rate_e9", "u64"),
                    ("seconds", "u64"),
                ],
                "Two-step floor funding: hour = floor(notional_micro * rate_e9 / 1e9); pay = floor(hour * seconds / 3600).",
            ),
            ix(
                "admit_error",
                [
                    ("kind", "u64"),
                    ("seq", "u64"),
                    ("ts_ms", "u64"),
                    ("prev_seq", "u64"),
                    ("prev_ts_ms", "u64"),
                    ("event_count", "u64"),
                ],
                "Event admission code. prev_seq == u64_max returns 2 and does not overflow.",
            ),
        ],
        "accounts": [
            {
                "name": "AccountingOut",
                "discriminator": disc(account_raw),
                "fields": [{"name": "value", "type": "u64"}],
            }
        ],
        "errors": [
            {"name": "LotsBound", "code": 6000, "msg": "lots is zero or above the bound"},
            {"name": "TicksBound", "code": 6001, "msg": "ticks is zero or above the bound"},
            {"name": "FeeBpsBound", "code": 6002, "msg": "fee_bps is above the bound"},
            {"name": "FundingPpmBound", "code": 6003, "msg": "funding_ppm is above the bound"},
            {"name": "SeqGap", "code": 6004, "msg": "sequence is not previous plus one"},
        ],
        "docs": [
            "Research ABI for the shared Crust perps-accounting record.",
            "Not a deployed program, live router, or venue encoding.",
        ],
    }


def write() -> None:
    data = validate_manifest(manifest())
    abi_path = HERE / "perps-accounting.abi.json"
    abi_path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (HERE / "perps-accounting.anchor.json").write_text(
        dumps(export_idl(data, "anchor")), encoding="utf-8"
    )
    (HERE / "perps-accounting.codama.json").write_text(
        dumps(export_idl(data, "codama")), encoding="utf-8"
    )
    print(f"wrote {abi_path}")


if __name__ == "__main__":
    write()
