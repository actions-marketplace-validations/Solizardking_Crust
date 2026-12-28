"""LIB-04 offline tests. Independent reference: exact Fraction arithmetic
recomputed here, not imported from the module under test."""

import copy
import json
import unittest
from fractions import Fraction
from pathlib import Path

from quote_display import (
    AtomicAmount,
    QuoteDisplayError,
    bps_to_percent,
    parse_quote,
    price_impact_fraction_v1,
    price_impact_fraction_v2,
    slippage_threshold_atomic,
)

HERE = Path(__file__).parent
FIXTURES = json.loads((HERE / "fixtures.json").read_text())


def reference_threshold(amount: int, bps: int, mode: str) -> int:
    exact = Fraction(amount * (10_000 - bps), 10_000) if mode == "ExactIn" \
        else Fraction(amount * (10_000 + bps), 10_000)
    return exact.numerator // exact.denominator if mode == "ExactIn" \
        else -(-exact.numerator // exact.denominator)


class FixtureCases(unittest.TestCase):
    def test_fixtures(self):
        for case in FIXTURES["cases"]:
            with self.subTest(case=case["name"]):
                q = parse_quote(case["payload"], interface=case["interface"],
                                decimals_by_mint=FIXTURES["decimals_by_mint"])
                exp = case["expected"]
                self.assertEqual(q.input_amount.display(), exp["input_display"])
                self.assertEqual(q.output_amount.display(), exp["output_display"])
                self.assertEqual(q.other_amount_threshold.display(),
                                 exp["threshold_display"])
                self.assertEqual(q.threshold_matches(), exp["threshold_matches"])
                self.assertEqual(q.price_impact,
                                 Fraction(exp["price_impact_fraction"]))
                self.assertEqual(q.route_share_totals(),
                                 (exp["route_percent_total"], exp["route_bps_total"]))
                base = q.output_amount.atomic if q.swap_mode == "ExactIn" \
                    else q.input_amount.atomic
                self.assertEqual(q.other_amount_threshold.atomic,
                                 reference_threshold(base, q.slippage_bps,
                                                     q.swap_mode))


class Units(unittest.TestCase):
    def test_display_exact_no_float(self):
        self.assertEqual(AtomicAmount("M", 1, 9).display(), "0.000000001")
        self.assertEqual(AtomicAmount("M", 10**18 + 1, 18).display(),
                         "1.000000000000000001")
        self.assertEqual(AtomicAmount("M", 0, 6).display(), "0")

    def test_bps_percent(self):
        self.assertEqual(bps_to_percent(50), Fraction(1, 2))
        self.assertEqual(bps_to_percent(10_000), Fraction(100))

    def test_price_impact_versions_differ_by_100x(self):
        # Same displayed magnitude, different documented units: v1 ratio
        # string "0.0012" and v2 percentage-points -0.12 both mean 0.12%.
        self.assertEqual(price_impact_fraction_v1("0.0012"), Fraction(12, 10_000))
        self.assertEqual(price_impact_fraction_v2(-0.12), Fraction(-12, 10_000))
        # Negative control: feeding the v2 number through the v1 rule is
        # exactly the 100x error the separate helpers exist to prevent.
        self.assertEqual(price_impact_fraction_v1("0.12"),
                         100 * price_impact_fraction_v2(0.12))

    def test_threshold_reference_sweep(self):
        for amount in (0, 1, 41, 6_666_666, 300_000_000, 2**63):
            for bps in (0, 1, 50, 100, 9_999, 10_000):
                for mode in ("ExactIn", "ExactOut"):
                    self.assertEqual(
                        slippage_threshold_atomic(amount, bps, mode),
                        reference_threshold(amount, bps, mode))


class NegativeControls(unittest.TestCase):
    def setUp(self):
        self.case = copy.deepcopy(FIXTURES["cases"][0])
        self.decimals = dict(FIXTURES["decimals_by_mint"])

    def parse(self, payload=None, decimals=None, interface=None):
        return parse_quote(payload or self.case["payload"],
                           interface=interface or self.case["interface"],
                           decimals_by_mint=decimals or self.decimals)

    def test_missing_decimals_provenance_rejected(self):
        del self.decimals["SyntheticMintSixDecimals"]
        with self.assertRaises(QuoteDisplayError):
            self.parse()

    def test_wrong_decimals_scale_is_visible(self):
        # 6-decimal output read as 9 decimals displays 1000x smaller; the
        # type carries decimals so the mismatch is explicit, never silent.
        wrong = dict(self.decimals, SyntheticMintSixDecimals=9)
        self.assertEqual(self.parse(decimals=wrong).output_amount.display(), "0.3")
        self.assertEqual(self.parse().output_amount.display(), "300")

    def test_threshold_off_by_one_detected(self):
        self.case["payload"]["otherAmountThreshold"] = "298500001"
        self.assertFalse(self.parse().threshold_matches())

    def test_route_shares_not_totalling_detected(self):
        self.case["payload"]["routePlan"][1]["percent"] = 24
        self.case["payload"]["routePlan"][1]["bps"] = 2400
        self.assertEqual(self.parse().route_share_totals(), (99, 9900))

    def test_malformed_amounts_rejected(self):
        for bad in ("-1", "1.5", "", " 100", 100, 1.0, None):
            payload = copy.deepcopy(self.case["payload"])
            payload["inAmount"] = bad
            with self.subTest(bad=bad), self.assertRaises(QuoteDisplayError):
                self.parse(payload)

    def test_bps_out_of_range_rejected(self):
        for bad in (-1, 10_001, "50", 50.0):
            payload = copy.deepcopy(self.case["payload"])
            payload["slippageBps"] = bad
            with self.subTest(bad=bad), self.assertRaises(QuoteDisplayError):
                self.parse(payload)

    def test_v2_exact_out_rejected(self):
        self.case["payload"]["swapMode"] = "ExactOut"
        with self.assertRaises(QuoteDisplayError):
            self.parse()

    def test_empty_route_plan_rejected(self):
        self.case["payload"]["routePlan"] = []
        with self.assertRaises(QuoteDisplayError):
            self.parse()


if __name__ == "__main__":
    unittest.main()
