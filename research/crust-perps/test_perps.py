#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Local tests for the Crust Perps synthetic research lane."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
import sys

sys.path.insert(0, str(ROOT.parent.parent))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "reference"))

import integer_ref  # noqa: E402
import replay  # noqa: E402
from compiler.interp import CrustTrap, call, load_module  # noqa: E402


class PerpsResearchTests(unittest.TestCase):
    def test_integer_fee_example(self) -> None:
        self.assertEqual(integer_ref.fee_floor(1_000, 25), 2)
        self.assertEqual(integer_ref.fee_remainder_num(1_000, 25), 5000)
        self.assertEqual(integer_ref.funding_floor(1_000, 2000), 2)

    def test_positive_replay(self) -> None:
        tape = replay.load_json_bounded(ROOT / "fixtures" / "synthetic_tape.json")
        rec = replay.replay_tape(tape)
        self.assertTrue(rec["ok"])
        self.assertEqual(rec["events_applied"], 3)
        self.assertEqual(rec["final"], {"long_cash": 4996, "short_cash": 5001, "fee_pot": 3})
        self.assertFalse(rec["live_router"])
        self.assertFalse(rec["deployed_code_proof"])
        self.assertEqual(rec["label"], "synthetic-offline")

    def test_negative_tapes(self) -> None:
        bundle = replay.load_json_bounded(ROOT / "fixtures" / "negative_tapes.json")
        engine = replay.Engine()
        for case in bundle["cases"]:
            rec = replay.replay_tape(replay.expand_bound_case(case), engine)
            self.assertFalse(rec["ok"], case["id"])
            self.assertEqual(rec["failures"][0]["code"], case["expect_code"], case["id"])

    def test_receipt_flags(self) -> None:
        rec = replay.replay_tape(replay.load_json_bounded(ROOT / "fixtures" / "synthetic_tape.json"))
        for key in ("live_router", "quote_validity", "custody", "returns", "deployed_code_proof"):
            self.assertIs(rec[key], False)

    def test_funded_perps_slots_keep_terms_through_lifecycle(self) -> None:
        ledger = json.loads((ROOT.parent.parent / "bounties" / "ledger.json").read_text(encoding="utf-8"))
        slots = {s["slot_id"]: s for s in ledger["slots"]}
        for sid in ("PERPS-01", "PERPS-02", "PERPS-03", "PERPS-04", "PERPS-05"):
            slot = slots[sid]
            # Stable funding terms hold in every lifecycle state.
            self.assertEqual(slot["slot_id"], sid)
            self.assertTrue(isinstance(slot["title"], str) and slot["title"].startswith("Crust Perps: "), sid)
            self.assertEqual(slot["round"], 18)
            self.assertEqual(slot["reward_sol"], 0.25)
            self.assertEqual(slot["reward_label"], "0.25 SOL")
            self.assertIs(slot["claim_require_star_and_fork"], False)
            # Lifecycle invariants depend on status instead of freezing "open".
            status = slot["status"]
            self.assertIn(status, ("open", "active", "accepted", "paid"), sid)
            if status == "open":
                self.assertEqual(slot["stage"], "open_for_activation", sid)
                self.assertIsNone(slot["contributor"], sid)
                self.assertIsNone(slot["tx_signature"], sid)
            elif status in ("active", "accepted"):
                self.assertTrue(isinstance(slot["contributor"], str) and slot["contributor"].strip(), sid)
                self.assertIsNone(slot["tx_signature"], sid)
            else:
                self.assertTrue(isinstance(slot["tx_signature"], str) and slot["tx_signature"].strip(), sid)
            self.assertIn("https://crust.trade/claim", slot["note"])
            self.assertIn("no DMs", slot["note"])
            self.assertIn("exploit", slot["note"].lower())

    def test_seq_overflow_returns_gap(self) -> None:
        events = load_module((ROOT / "models" / "events.crust").read_text(encoding="utf-8"))
        u64_max = (1 << 64) - 1
        self.assertEqual(call(events, "admit_error", 1, 1, 1, u64_max, 0, 0), 2)
        self.assertEqual(call(events, "next_seq", u64_max), 0)
        self.assertEqual(integer_ref.admit_error(1, 1, 1, u64_max, 0, 0), 2)
        try:
            call(events, "admit_error", 1, 1, 1, u64_max, 0, 0)
        except CrustTrap as exc:
            self.fail(f"admit_error trapped on u64_max prev_seq: {exc}")

    def test_fee_and_funding_guards_are_decoupled(self) -> None:
        accounting = load_module((ROOT / "models" / "accounting.crust").read_text(encoding="utf-8"))
        self.assertEqual(call(accounting, "fee_price_error", 1, 1, 0), 0)
        self.assertEqual(call(accounting, "funding_price_error", 1, 1, 10**12), 4)
        self.assertEqual(call(accounting, "price_error", 1, 1, 0, 10**12), 4)
        self.assertEqual(
            call(accounting, "fee_apply_error", 1, 1, 0, 10**12, 0, 100, 100, 0),
            0,
        )
        self.assertEqual(
            call(accounting, "funding_apply_error", 1, 1, 10**12, 0, 0, 100, 100, 0),
            0,
        )
        self.assertEqual(integer_ref.fee_apply(1, 1, 0, 10**12, 0, 100, 100, 0)["ok"], True)
        self.assertEqual(integer_ref.funding_apply(1, 1, 10**12, 0, 0, 100, 100, 0)["ok"], True)

    def test_receipt_uses_canonical_accounting_schema(self) -> None:
        rec = replay.replay_tape(replay.load_json_bounded(ROOT / "fixtures" / "synthetic_tape.json"))
        self.assertEqual(rec["accounting_schema"], "crust-perps-accounting-record/v1")
        raw_schema = (ROOT / "schemas" / "accounting-record.schema.json").read_text(encoding="utf-8")
        schema = json.loads("\n".join(line.split("// pragma:", 1)[0].rstrip() for line in raw_schema.splitlines()))
        self.assertEqual(schema["properties"]["schema"]["const"], rec["accounting_schema"])
        self.assertEqual(schema["properties"]["scale_invariants"]["properties"]["fee_denom_bps"]["const"], 10000)  # pragma: allowlist secret
        receipt_schema = json.loads((ROOT / "schemas" / "receipt.schema.json").read_text(encoding="utf-8"))
        self.assertIn("accounting_schema", receipt_schema["required"])
        self.assertEqual(set(rec["source"]), set(receipt_schema["properties"]["source"]["required"]))


if __name__ == "__main__":
    unittest.main()
