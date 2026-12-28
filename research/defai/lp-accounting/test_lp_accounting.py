"""Tests for DEFAI-04 LP accounting, including negative controls."""

import copy
import json
import pathlib
import sys
import unittest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from model import accrue_epoch, check_conservation, run_fixture  # noqa: E402
from reference import reference_fixture  # noqa: E402

FIXTURES = json.loads((HERE / "fixtures.json").read_text())["fixtures"]


class TestFixtures(unittest.TestCase):
    def test_model_matches_reference_all_fixtures(self):
        for fixture in FIXTURES:
            self.assertEqual(run_fixture(fixture),
                             reference_fixture(fixture), fixture["name"])

    def test_conservation_every_epoch(self):
        for fixture in FIXTURES:
            for receipt in run_fixture(fixture)["epochs"]:
                self.assertTrue(check_conservation(receipt))

    def test_staggered_entry_first_epoch_alice_only(self):
        r = run_fixture(FIXTURES[0])["epochs"][0]
        self.assertEqual(r["fee_paid"], {"alice": 1000, "bob": 0})
        self.assertEqual(r["reward_paid"], {"alice": 500, "bob": 0})
        self.assertEqual(r["fee_dust_to_reserve"], 0)

    def test_mid_epoch_withdrawal_half_weight(self):
        # Epoch 1: alice 300 shares at half epoch = 150000 weight,
        # bob 100 full = 100000. Fee 1000 splits 600 / 400 exactly.
        r = run_fixture(FIXTURES[1])["epochs"][1]
        self.assertEqual(r["weights"], {"alice": 150000, "bob": 100000})
        self.assertEqual(r["fee_paid"], {"alice": 600, "bob": 400})
        # Reward 999: floor(999*0.6)=599, floor(999*0.4)=399, dust 1.
        self.assertEqual(r["reward_paid"], {"alice": 599, "bob": 399})
        self.assertEqual(r["reward_dust_to_reserve"], 1)

    def test_after_withdrawal_alice_gets_nothing(self):
        r = run_fixture(FIXTURES[1])["epochs"][2]
        self.assertEqual(r["fee_paid"], {"alice": 0, "bob": 250})

    def test_zero_liquidity_epoch_all_to_reserve(self):
        r = run_fixture(FIXTURES[2])["epochs"][0]
        self.assertEqual(r["total_weight"], 0)
        self.assertEqual(r["fee_paid"], {"alice": 0, "bob": 0})
        self.assertEqual(r["fee_undistributed_to_reserve"], 777)
        self.assertEqual(r["reward_undistributed_to_reserve"], 111)
        self.assertEqual(r["fee_dust_to_reserve"], 0)

    def test_dust_goes_to_reserve_not_positions(self):
        # Shares 1 vs 2, fee pool 1: floors are 0 and 0, dust is 1.
        r = run_fixture(FIXTURES[3])["epochs"][0]
        self.assertEqual(r["fee_paid"], {"alice": 0, "bob": 0})
        self.assertEqual(r["fee_dust_to_reserve"], 1)
        # Reward pool 2: floors 0 and 1, dust 1.
        self.assertEqual(r["reward_paid"], {"alice": 0, "bob": 1})
        self.assertEqual(r["reward_dust_to_reserve"], 1)

    def test_dust_bounded_by_position_count(self):
        for fixture in FIXTURES:
            n = len(fixture["positions"])
            for r in run_fixture(fixture)["epochs"]:
                if r["total_weight"]:
                    self.assertLess(r["fee_dust_to_reserve"], n)
                    self.assertLess(r["reward_dust_to_reserve"], n)


class TestNegativeControls(unittest.TestCase):
    def setUp(self):
        self.receipt = run_fixture(FIXTURES[1])["epochs"][1]

    def test_tampered_payout_fails_conservation(self):
        bad = copy.deepcopy(self.receipt)
        bad["fee_paid"]["alice"] += 1
        with self.assertRaises(ValueError):
            check_conservation(bad)

    def test_tampered_dust_fails_conservation(self):
        bad = copy.deepcopy(self.receipt)
        bad["reward_dust_to_reserve"] += 1
        with self.assertRaises(ValueError):
            check_conservation(bad)

    def test_tampered_pool_fails_conservation(self):
        bad = copy.deepcopy(self.receipt)
        bad["fee_pool"] -= 1
        with self.assertRaises(ValueError):
            check_conservation(bad)

    def test_negative_pool_rejected(self):
        with self.assertRaises(ValueError):
            accrue_epoch({"epoch": 0, "fee_pool": -1, "reward_pool": 0},
                         [{"id": "a", "shares": 1, "active_permille": 1000}])

    def test_bad_permille_rejected(self):
        with self.assertRaises(ValueError):
            accrue_epoch({"epoch": 0, "fee_pool": 1, "reward_pool": 0},
                         [{"id": "a", "shares": 1, "active_permille": 1001}])


if __name__ == "__main__":
    unittest.main()
