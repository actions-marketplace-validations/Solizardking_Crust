import copy
import json
import unittest
from pathlib import Path

from compiler.interp import CrustTrap

from .catalog import CATALOG, EXAMPLES, generated, native, reference_pack, run_example, validate_catalog
from .replay import report


class Lib03Tests(unittest.TestCase):
    def test_receipt(self):
        expected = Path(__file__).with_name("receipt.json").read_text(encoding="utf-8")
        self.assertEqual(report(), json.loads(expected))

    def test_catalog_shape(self):
        self.assertTrue(validate_catalog())
        self.assertEqual([e["protocol"] for e in CATALOG["entries"]],
                         ["Raydium", "Raydium", "Orca", "Meteora"])
        broken = copy.deepcopy(CATALOG)
        broken["entries"][0]["support"] = "compiled"
        with self.assertRaises(ValueError):
            validate_catalog(broken)

    def test_examples_match_reference_and_variants(self):
        backend = generated()
        for example in EXAMPLES:
            a = run_example(example, native)
            b = run_example(example, backend)
            self.assertEqual(a, b)
            self.assertEqual(a["packed"], reference_pack(
                example["venue_code"], example["fee_bps"], example["spacing"], example["decimals"]))
            self.assertEqual(a["unpacked"], [example["venue_code"], example["fee_bps"],
                                             example["spacing"], example["decimals"]])
            self.assertEqual(len(bytes.fromhex(a["packed_le_hex"])), 8)

    def test_boundaries(self):
        self.assertEqual(native("pack_record", 1, 0, 0, 0), 1)
        self.assertTrue(native("valid_record", 4, 10000, 10000, 18))
        self.assertFalse(native("valid_record", 0, 0, 0, 0))
        self.assertFalse(native("is_concentrated_venue", 1))
        self.assertTrue(native("is_concentrated_venue", 3))
        for args in [(0, 0, 0, 0), (5, 0, 0, 0), (1, 10001, 0, 0), (1, 0, 10001, 0), (1, 0, 0, 19)]:
            with self.assertRaises(CrustTrap):
                native("pack_record", *args)


if __name__ == "__main__":
    unittest.main()
