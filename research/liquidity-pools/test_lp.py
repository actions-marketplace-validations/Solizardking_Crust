"""Tests for the fictional Crust LP pool model, reference and fixtures.

Run from the repository root:
    python3 -m unittest research/liquidity-pools/test_lp.py
or
    python3 research/liquidity-pools/test_lp.py
"""
from __future__ import annotations

import copy
import json
import math
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import reference  # noqa: E402
import run  # noqa: E402

FIXTURES = json.loads((HERE / "fixtures.json").read_text(encoding="utf-8"))
MODEL_SOURCE = run.MODEL.read_text(encoding="utf-8")
MAX = reference.MAX


def pool(ra=0, rb=0, supply=0, positions=None, fee=0, proto=0, ba=0, bb=0):
    return reference.pool_state({
        "reserve_a": ra, "reserve_b": rb, "lp_supply": supply, "positions": positions or {},
        "fee_bps": fee, "protocol_bps": proto, "protocol_bucket_a": ba, "protocol_bucket_b": bb,
    })


class FixtureReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = run.build_results()

    def test_every_case_passes(self):
        failed = [c["id"] for c in self.results["cases"] if not c["passed"]]
        self.assertEqual(failed, [])
        self.assertTrue(self.results["summary"]["all_passed"])

    def test_case_ids_unique_and_counts(self):
        ids = [c["id"] for c in FIXTURES["cases"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(self.results["summary"]["cases"], len(ids))
        self.assertGreaterEqual(len(ids), 40)

    def test_model_and_reference_agree_on_every_step(self):
        self.assertEqual(self.results["summary"]["disagreements"], 0)
        self.assertEqual(self.results["summary"]["expected_status_mismatches"], 0)

    def test_every_rejection_code_is_exercised(self):
        seen = set(self.results["summary"]["rejection_codes_seen"])
        expected = {reference.STATUS_NAMES[c] for c in range(1, 12)}
        self.assertEqual(seen, expected)

    def test_rejected_steps_leave_state_unchanged(self):
        for case in self.results["cases"]:
            for step in case["steps"]:
                self.assertTrue(step["rejected_state_unchanged"], (case["id"], step["index"]))

    def test_results_file_is_current(self):
        self.assertEqual(run.RESULTS.read_text(encoding="utf-8"), run.canonical(self.results))

    def test_deterministic_output(self):
        first = run.canonical(run.build_results())
        second = run.canonical(run.build_results())
        self.assertEqual(first, second)

    def test_results_have_no_absolute_paths_or_timestamps(self):
        text = run.RESULTS.read_text(encoding="utf-8")
        for needle in ("/workspace", "/tmp", "/home", "timestamp", "seconds"):
            self.assertNotIn(needle, text)


class Properties(unittest.TestCase):
    def test_isqrt_matches_python(self):
        model = run.CrustModel(MODEL_SOURCE)
        values = list(range(0, 2000)) + [MAX * MAX, MAX * MAX - 1, (MAX - 1) * MAX, 2**64 - 1]
        for k in range(0, 64):
            values += [max(0, 2**k - 1), 2**k, 2**k + 1]
        for v in values:
            self.assertEqual(model.c("isqrt", v), math.isqrt(v), v)

    def test_supply_conservation_after_every_accepted_step(self):
        model = run.CrustModel(MODEL_SOURCE)
        for case in FIXTURES["cases"]:
            state = run.normalize_state(case.get("state", {}))
            for step in case["steps"]:
                out = model.step(state, step)
                if out["status"]:
                    continue
                state = out["state"]
                self.assertEqual(sum(state["positions"].values()), state["lp_supply"], case["id"])

    def test_initial_deposit_shares_bounded_by_each_reserve(self):
        for a, b in ((1, 1), (7, 5), (1000, 4000), (MAX, MAX), (MAX, 1)):
            r = reference.initial_deposit(pool(), "fict-alice", a, b)
            self.assertEqual(r["status"], 0)
            self.assertLessEqual(r["outputs"]["shares"] ** 2, a * b)
            self.assertGreater((r["outputs"]["shares"] + 1) ** 2, a * b)

    def test_deposit_then_full_redeem_never_returns_more_than_deposited(self):
        start = pool(1_000_000, 4_000_000, 2_000_000, {"fict-alice": 2_000_000})
        for amount in (1, 3, 999, 12_345, 250_000):
            d = reference.deposit(start, "fict-bob", amount, MAX)
            if d["status"]:
                continue
            back = reference.redeem(d["state"], "fict-bob", d["outputs"]["shares"])
            self.assertEqual(back["status"], 0)
            self.assertLessEqual(back["outputs"]["out_a"], amount)
            self.assertLessEqual(back["outputs"]["out_b"], d["outputs"]["matched_b"])

    def test_swap_fee_split_conserves_fee(self):
        start = pool(5_000_000, 3_000_000, 3_872_983, {"fict-alice": 3_872_983}, fee=30, proto=5)
        r = reference.swap(start, "a_to_b", 123_457, 0)
        o = r["outputs"]
        self.assertEqual(o["protocol_fee"] + o["lp_fee"], o["fee"])
        self.assertEqual(o["net_in"] + o["fee"], 123_457)
        self.assertEqual(r["state"]["reserve_a"] - start["reserve_a"] + r["state"]["protocol_bucket_a"], 123_457)

    def test_swap_output_never_exceeds_exact_rational(self):
        start = pool(1000, 4000, 2000, {"fict-alice": 2000}, fee=30)
        for amount in (2, 10, 100, 999):
            r = reference.swap(start, "a_to_b", amount, 0)
            self.assertEqual(r["status"], 0)
            net = r["outputs"]["net_in"]
            self.assertLessEqual(r["outputs"]["amount_out"] * (1000 + net), 4000 * net)
            self.assertGreater((r["outputs"]["amount_out"] + 1) * (1000 + net), 4000 * net)


class NegativeControls(unittest.TestCase):
    """Deliberately wrong models must be caught by the fixture comparison."""

    def disagreements(self, source):
        try:
            model = run.CrustModel(source)
        except Exception:
            return 1
        bad = 0
        for case in FIXTURES["cases"]:
            state = run.normalize_state(case.get("state", {}))
            ref_state = copy.deepcopy(state)
            for step in case["steps"]:
                try:
                    c = model.step(state, step)
                except Exception:
                    return bad + 1  # a trap on a fixture is a caught fault
                r = reference.apply(ref_state, step)
                if (c["status"], c["outputs"]) != (r["status"], r["outputs"]):
                    bad += 1
                state, ref_state = c["state"], r["state"]
        return bad

    def test_unmodified_model_has_no_disagreements(self):
        self.assertEqual(self.disagreements(MODEL_SOURCE), 0)

    def test_ceil_share_mint_is_caught(self):
        wrong = MODEL_SOURCE.replace(
            "fn deposit_shares_raw(reserve_a: u64, lp_supply: u64, amount_a: u64) -> u64 {\n    muldiv(",
            "fn deposit_shares_raw(reserve_a: u64, lp_supply: u64, amount_a: u64) -> u64 {\n    ceildiv(")
        self.assertNotEqual(wrong, MODEL_SOURCE)
        self.assertGreater(self.disagreements(wrong), 0)

    def test_floor_matching_amount_is_caught(self):
        wrong = MODEL_SOURCE.replace(
            "ceildiv(amount_a, reserve_b, reserve_a)", "muldiv(amount_a, reserve_b, reserve_a)")
        self.assertNotEqual(wrong, MODEL_SOURCE)
        self.assertGreater(self.disagreements(wrong), 0)

    def test_floor_swap_fee_is_caught(self):
        wrong = MODEL_SOURCE.replace(
            "if fee_bps == 0 { 0 } else { ceildiv(amount_in, fee_bps, 10000) }",
            "if fee_bps == 0 { 0 } else { muldiv(amount_in, fee_bps, 10000) }")
        self.assertNotEqual(wrong, MODEL_SOURCE)
        self.assertGreater(self.disagreements(wrong), 0)

    def test_ceil_redemption_is_caught(self):
        wrong = MODEL_SOURCE.replace(
            "fn redeem_a_raw(reserve_a: u64, lp_supply: u64, shares: u64) -> u64 {\n    muldiv(",
            "fn redeem_a_raw(reserve_a: u64, lp_supply: u64, shares: u64) -> u64 {\n    ceildiv(")
        self.assertNotEqual(wrong, MODEL_SOURCE)
        self.assertGreater(self.disagreements(wrong), 0)


class InputValidation(unittest.TestCase):
    def test_non_u64_fixture_values_are_refused(self):
        model = run.CrustModel(MODEL_SOURCE)
        for bad in (-1, 2**64, 1.5, True, "5"):
            with self.assertRaises(run.FixtureError):
                model.step(pool(), {"op": "initial_deposit", "who": "fict-alice", "amount_a": bad, "amount_b": 5})

    def test_unknown_operation_is_refused(self):
        model = run.CrustModel(MODEL_SOURCE)
        with self.assertRaises(run.FixtureError):
            model.step(pool(), {"op": "transfer"})


if __name__ == "__main__":
    unittest.main()
