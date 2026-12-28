#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Local tests for the Crust Perps synthetic research lane."""
from __future__ import annotations

import contextlib
import io
import json
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
import sys

sys.path.insert(0, str(ROOT.parent.parent))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "reference"))

import bench  # noqa: E402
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


class BenchTests(unittest.TestCase):
    def setUp(self):
        self.raw = bench.WORKLOAD_PATH.read_bytes()

    def test_change_one_input_changes_timed_calls_and_fails_pin(self):
        tape = json.loads(self.raw)
        tape["events"][0]["ticks"] = 100
        calls = []
        original = bench.arithmetic_pass

        def trace(parsed, engine):
            with patch.object(engine, "apply_fee", wraps=engine.apply_fee) as spy:
                result = original(parsed, engine)
                calls.append([call.args[0]["ticks"] for call in spy.call_args_list])
                return result

        with patch.object(bench, "arithmetic_pass", side_effect=trace):
            good = bench.measure(self.raw, 2)
            changed = bench.measure(json.dumps(tape).encode(), 2)
        self.assertEqual(calls, [[50, 40], [50, 40], [100, 40], [100, 40]])
        self.assertTrue(good["replay_ok"])
        self.assertTrue(replay.replay_tape(tape)["ok"])
        self.assertNotEqual(changed["final"], good["final"])
        self.assertNotEqual(changed["canonical_tape_sha256"], good["canonical_tape_sha256"])
        self.assertFalse(changed["replay_ok"])

    def test_replay_success_flag_does_not_hide_a_wrong_book(self):
        rec = replay.replay_tape(json.loads(self.raw))
        self.assertTrue(rec["ok"])
        rec["final"]["fee_pot"] += 1
        with patch.object(replay, "replay_tape", return_value=rec):
            self.assertFalse(bench.measure(self.raw, 1)["replay_ok"])

    def test_rounding_can_hide_a_tape_change(self):
        tape = json.loads(self.raw)
        tape["events"][2]["fee_bps"] = 25
        changed = bench.measure(json.dumps(tape).encode(), 1)
        self.assertEqual(changed["final"], bench.PINNED_BOOK)
        self.assertNotEqual(changed["canonical_tape_sha256"], bench.PINNED_TAPE_SHA256)
        self.assertFalse(changed["replay_ok"])

    def test_cli_fails_on_changed_funding_and_accepts_reformatted_input(self):
        tape = json.loads(self.raw)
        for rate, expected_status in ((2000, 0), (3000, 1)):
            tape["events"][1]["funding_ppm"] = rate
            raw = json.dumps(tape).encode()
            output = io.StringIO()
            with patch.object(bench, "WORKLOAD_PATH") as fixture, \
                    patch.object(sys, "argv", ["bench.py", "--smoke", "--iters", "2"]), \
                    contextlib.redirect_stdout(output):
                fixture.read_bytes.return_value = raw
                self.assertEqual(bench.main(), expected_status)
            report = json.loads(output.getvalue())
            self.assertEqual(report["iters"], 2)
            self.assertEqual(report["replay_ok"], expected_status == 0)
            self.assertEqual(report["workload_sha256"], replay.sha256_bytes(raw))

    def test_last_iteration_cannot_mask_failure(self):
        rec = replay.replay_tape(json.loads(self.raw))
        for field, value in (("ok", False), ("events_applied", 2), ("failures", ["error"])):
            with self.subTest(field=field), patch.object(
                replay, "replay_tape", side_effect=[{**rec, field: value}, rec]
            ):
                self.assertFalse(bench.measure(self.raw, 2)["replay_ok"])

    def test_equivalent_noncanonical_receipt_bytes_fail(self):
        canonical = replay.canonical

        def extra_space(obj):
            return canonical(obj) + (b" " if "final" in obj else b"")

        with patch.object(replay, "canonical", side_effect=extra_space):
            self.assertFalse(bench.measure(self.raw, 1)["replay_ok"])

    def test_receipt_hash_single_load_and_offline(self):
        with patch("socket.socket", side_effect=AssertionError("network access")), \
                patch.object(replay, "Engine", wraps=replay.Engine) as load:
            report = bench.measure(self.raw, 3)
            load.assert_called_once_with()
        rec = replay.replay_tape(json.loads(self.raw))
        expected = json.dumps(rec, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        self.assertEqual(report["receipt_sha256"], replay.sha256_bytes(expected.encode()))
        self.assertTrue(report["replay_ok"])
        self.assertEqual(report["canonical_tape_sha256"], bench.PINNED_TAPE_SHA256)
        self.assertEqual(report["workload_sha256"], replay.sha256_bytes(self.raw))
        self.assertEqual(report["final"], {"long_cash": 4996, "short_cash": 5001, "fee_pot": 3})
        self.assertEqual(report["iters"], 3)
        self.assertFalse(report["network"])
        self.assertFalse(report["public_trading_endpoint"])
        for k in ("compile", "parse", "arithmetic", "replay", "serialize"):
            self.assertGreaterEqual(report[k + "_ns"], 0)

    def test_invalid_iteration_counts(self):
        for n in (0, -1):
            with self.assertRaises(ValueError):
                bench.measure(self.raw, n)
            with patch.object(sys, "argv", ["bench.py", "--iters", str(n)]), \
                    contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ex:
                bench.main()
            self.assertEqual(ex.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
