"""Offline first-party corpus regression (no optional network dependencies)."""
import importlib.util
import json
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
PATH=ROOT/"sdk/crust-native"
spec=importlib.util.spec_from_file_location("sdk_fee_rounding_check",PATH/"fee-rounding-check.py")
mod=importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class SDKFeeRoundingTests(unittest.TestCase):
    def test_fixed_corpus(self):
        expected=json.loads((PATH/"fee-rounding-receipt.json").read_text())
        actual=mod.run()
        self.assertEqual(actual,{k:v for k,v in expected.items() if not k.startswith("monty_")})


if __name__=="__main__":
    unittest.main()
