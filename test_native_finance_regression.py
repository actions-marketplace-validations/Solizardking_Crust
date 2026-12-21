import copy
import json
from pathlib import Path
import unittest

from native.finance_regression import check_report


class FinanceRegression(unittest.TestCase):
    def setUp(self):
        self.receipt = json.loads(Path("native/receipts/finance-full-14-op-multiseed.json").read_text())

    def test_locked_counts_and_leads(self):
        self.assertEqual(self.receipt["total_cases"], 168000)
        self.assertEqual(self.receipt["total_paired_cases"], 164640)
        self.assertEqual([run["seed"] for run in self.receipt["runs"]], [1, 777, 20261220])
        for run in self.receipt["runs"]:
            self.assertEqual(check_report(run), (54880, []))

    def test_three_cu_floor_catches_still_winning_regression(self):
        run = copy.deepcopy(self.receipt["runs"][0])
        run["rootbit_head_to_head"]["min_margin_cu"]["Vault Coverage"]["accepted"] = 2
        self.assertIn("Vault Coverage accepted lead fell below 3 CU", check_report(run)[1])

    def test_detects_tie(self):
        run = copy.deepcopy(self.receipt["runs"][0])
        op = run["rootbit_head_to_head"]["by_operation"]["Wallet"]
        op["wins"] -= 1
        op["ties"] += 1
        self.assertIn("Wallet: tie or loss", check_report(run)[1])

    def test_known_nightly_loss_is_bounded(self):
        run = copy.deepcopy(self.receipt["runs"][0])
        h = run["rootbit_head_to_head"]
        op = h["by_operation"]["Add Liquidity"]
        op["reject_wins"] -= 1
        op["reject_losses"] += 1
        h["min_margin_cu"]["Add Liquidity"]["rejected"] = -1
        self.assertTrue(check_report(run)[1])
        self.assertEqual(check_report(run, known_nightly_loss=True)[1], [])
        h["min_margin_cu"]["Add Liquidity"]["rejected"] = -2
        self.assertTrue(check_report(run, known_nightly_loss=True)[1])
