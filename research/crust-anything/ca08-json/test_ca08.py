#!/usr/bin/env python3
"""CA-08 tests: generated .crust parses, type-checks, and executes in
Crust's real parser/typechecker/interpreter (compiler.interp), matching
the pinned serde_json source facts recorded in receipt.json."""
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]  # repo root when placed at research/crust-anything/ca08-json
sys.path.insert(0, str(ROOT))

from compiler.interp import call, load_module  # noqa: E402
from compiler.parser import parse_source  # noqa: E402
from compiler.typecheck import check_module  # noqa: E402

SOURCE = (HERE / "generated" / "json_core.crust").read_text()
RECEIPT = json.loads((HERE / "receipt.json").read_text())


class Ca08Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_module(SOURCE)

    def test_typechecks(self):
        check_module(parse_source(SOURCE))

    def test_predicates(self):
        tags = {"is_null": 0, "is_boolean": 1, "is_number": 2,
                "is_string": 3, "is_array": 4, "is_object": 5}
        for name, tag in tags.items():
            for kind in range(8):
                self.assertEqual(call(self.module, name, kind), kind == tag,
                                 f"{name}({kind})")

    def test_escape_byte(self):
        # Spot values from ESCAPE[256] in src/ser.rs (full table in receipt run)
        expected = {0: 117, 8: 98, 9: 116, 10: 110, 12: 102, 13: 114,
                    31: 117, 32: 0, 34: 34, 65: 0, 92: 92, 255: 0}
        for b, want in expected.items():
            self.assertEqual(call(self.module, "escape_byte", b), want, b)
        nonzero = sum(1 for b in range(256)
                      if call(self.module, "escape_byte", b) != 0)
        self.assertEqual(nonzero, RECEIPT["escape_nonzero_entries"])

    def test_error_message(self):
        self.assertEqual(call(self.module, "error_message", 0), "")   # Message payload
        self.assertEqual(call(self.module, "error_message", 1), "")   # Io payload
        self.assertEqual(call(self.module, "error_message", 2),
                         "EOF while parsing a list")
        n = len(RECEIPT["error_variants"])
        nonempty = sum(1 for t in range(n)
                       if call(self.module, "error_message", t))
        self.assertEqual(nonempty, RECEIPT["error_messages_generated"])
        self.assertEqual(call(self.module, "error_message", n + 5), "")

    def test_negative_control(self):
        # A mutated tag must change the result: proves tests are not vacuous.
        mutated = load_module(SOURCE.replace("kind == 0", "kind == 7", 1))
        self.assertFalse(call(mutated, "is_null", 0))
        self.assertTrue(call(mutated, "is_null", 7))


if __name__ == "__main__":
    unittest.main(verbosity=2)
