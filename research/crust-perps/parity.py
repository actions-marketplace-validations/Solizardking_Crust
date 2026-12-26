#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare Crust fictional accounting with the independent integer reference."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent.parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(ROOT / "reference"))

from compiler.interp import call, load_module  # noqa: E402
import integer_ref  # noqa: E402

ACCOUNTING = load_module((ROOT / "models" / "accounting.crust").read_text(encoding="utf-8"))
CASES = json.loads((ROOT / "fixtures" / "accounting_cases.json").read_text(encoding="utf-8"))


def main() -> int:
    mismatches = []
    checked = 0
    for case in CASES["cases"]:
        lots, ticks = case["lots"], case["ticks"]
        fee_bps, funding_ppm = case["fee_bps"], case["funding_ppm"]
        crust_err = call(ACCOUNTING, "price_error", lots, ticks, fee_bps, funding_ppm)
        ref_err = integer_ref.price_error(lots, ticks, fee_bps, funding_ppm)
        checked += 1
        if crust_err != ref_err:
            mismatches.append({"id": case["id"], "field": "price_error", "crust": crust_err, "ref": ref_err})
            continue
        if call(ACCOUNTING, "fee_price_error", lots, ticks, fee_bps) != integer_ref.fee_price_error(
            lots, ticks, fee_bps
        ):
            mismatches.append({"id": case["id"], "field": "fee_price_error"})
            continue
        if call(ACCOUNTING, "funding_price_error", lots, ticks, funding_ppm) != integer_ref.funding_price_error(
            lots, ticks, funding_ppm
        ):
            mismatches.append({"id": case["id"], "field": "funding_price_error"})
            continue
        if "expect_price_error" in case:
            if crust_err != case["expect_price_error"]:
                mismatches.append({"id": case["id"], "field": "expect_price_error", "got": crust_err})
            continue
        notional = call(ACCOUNTING, "notional", lots, ticks)
        if notional != lots * ticks:
            mismatches.append({"id": case["id"], "field": "notional"})
        fee = call(ACCOUNTING, "fee_floor", notional, fee_bps)
        rem = call(ACCOUNTING, "fee_remainder_num", notional, fee_bps)
        if fee != integer_ref.fee_floor(notional, fee_bps) or rem != integer_ref.fee_remainder_num(notional, fee_bps):
            mismatches.append({"id": case["id"], "field": "fee"})
        if "expect_fee" in case and (fee != case["expect_fee"] or rem != case["expect_fee_remainder_num"]):
            mismatches.append({"id": case["id"], "field": "expect_fee", "fee": fee, "rem": rem})
        funding = call(ACCOUNTING, "funding_floor", notional, funding_ppm)
        frem = call(ACCOUNTING, "funding_remainder_num", notional, funding_ppm)
        if funding != integer_ref.funding_floor(notional, funding_ppm) or frem != integer_ref.funding_remainder_num(
            notional, funding_ppm
        ):
            mismatches.append({"id": case["id"], "field": "funding"})
        if "expect_funding" in case and (
            funding != case["expect_funding"] or frem != case["expect_funding_remainder_num"]
        ):
            mismatches.append({"id": case["id"], "field": "expect_funding"})
        if "long_cash" in case:
            args = (
                lots,
                ticks,
                fee_bps,
                funding_ppm,
                case["funding_dir"],
                case["long_cash"],
                case["short_cash"],
                case["fee_pot"],
            )
            if "expect_fee" in case:
                code = call(ACCOUNTING, "fee_apply_error", *args)
                ref = integer_ref.fee_apply(*args)
                if code != 0 or not ref["ok"]:
                    mismatches.append({"id": case["id"], "field": "fee_apply", "code": code, "ref": ref})
            if "expect_funding" in case:
                code = call(ACCOUNTING, "funding_apply_error", *args)
                ref = integer_ref.funding_apply(*args)
                if code != 0 or not ref["ok"]:
                    mismatches.append({"id": case["id"], "field": "funding_apply", "code": code, "ref": ref})
        checked += 1

    # Tiny exhaustive sweep over a bounded fictional lattice.
    sweep = 0
    for lots in range(1, 6):
        for ticks in range(1, 6):
            for fee_bps in (0, 1, 25, 30, 10_000):
                for funding_ppm in (0, 1, 500, 2000, 1_000_000):
                    crust_err = call(ACCOUNTING, "price_error", lots, ticks, fee_bps, funding_ppm)
                    ref_err = integer_ref.price_error(lots, ticks, fee_bps, funding_ppm)
                    sweep += 1
                    if crust_err != ref_err:
                        mismatches.append(
                            {
                                "id": f"sweep-{lots}-{ticks}-{fee_bps}-{funding_ppm}",
                                "field": "price_error",
                                "crust": crust_err,
                                "ref": ref_err,
                            }
                        )
                        continue
                    notional = lots * ticks
                    if call(ACCOUNTING, "fee_floor", notional, fee_bps) != integer_ref.fee_floor(notional, fee_bps):
                        mismatches.append({"id": f"sweep-fee-{lots}-{ticks}-{fee_bps}", "field": "fee_floor"})
                    if call(ACCOUNTING, "funding_floor", notional, funding_ppm) != integer_ref.funding_floor(
                        notional, funding_ppm
                    ):
                        mismatches.append({"id": f"sweep-fund-{lots}-{ticks}-{funding_ppm}", "field": "funding_floor"})

    report = {
        "schema": "crust-perps-parity/v1",
        "label": "synthetic-offline",
        "named_cases": len(CASES["cases"]),
        "sweep_cases": sweep,
        "checked": checked + sweep,
        "mismatches": mismatches,
        "ok": not mismatches,
        "deployed_code_proof": False,
    }
    json.dump(report, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
