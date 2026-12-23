"""Tests for `crust eval` (crustcli): the client surface of the SDK
sandbox (sdk/crust-native/sandbox/). The per-run receipt (schema
crust/sdk-sandbox-receipt/v1) is the default output, and it must be
byte-identical to the receipt produced by calling sandbox.run()
directly with the same source, function, args and limits.

Run from the repository root: python3 -m unittest tests.test_crust_eval
"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "sdk" / "crust-native"))

from crustcli.main import main
from sandbox import run as sandbox_run
from sandbox.receipt import receipt_bytes

SDK_DIR = ROOT / "sdk" / "crust-native"
ARITH = SDK_DIR / "arithmetic.crust"
ARITH_SOURCE = ARITH.read_text(encoding="utf-8")

DIV_SOURCE = """
fn ratio(a: u64, b: u64) -> u64 {
    a / b
}
"""


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class EvalTests(unittest.TestCase):
    def test_eval_default_output_is_the_receipt(self):
        code, out, _ = run_cli(
            ["eval", str(ARITH), "fee_floor", "[10000, 250]"])
        self.assertEqual(code, 0)
        receipt = json.loads(out)
        self.assertEqual(receipt["schema"], "crust/sdk-sandbox-receipt/v1")
        self.assertEqual(receipt["function"], "fee_floor")
        self.assertEqual(receipt["outcome"],
                         {"status": "ok",
                          "value": {"type": "u64", "value": 250}})
        self.assertEqual(receipt["limits"],
                         {"fuel": 100000, "memory": 10000, "max_depth": 100})
        self.assertGreater(receipt["fuel_consumed"], 0)

    def test_eval_receipt_matches_direct_run_byte_for_byte(self):
        code, out, _ = run_cli(
            ["eval", str(ARITH), "fee_floor", "[10000, 250]"])
        self.assertEqual(code, 0)
        direct = sandbox_run(ARITH_SOURCE, "fee_floor", [10000, 250])
        self.assertTrue(direct.ok)
        # Same document, byte for byte, in the CLI's printed form...
        self.assertEqual(
            out, json.dumps(direct.receipt, sort_keys=True, indent=2) + "\n")
        # ...and the same canonical receipt bytes the digest is taken over.
        self.assertEqual(receipt_bytes(json.loads(out)),
                         receipt_bytes(direct.receipt))

    def test_eval_receipt_matches_direct_run_with_limits(self):
        code, out, _ = run_cli(
            ["eval", str(ARITH), "checked_credit", "[40, 2]",
             "--fuel", "500", "--memory", "64", "--max-depth", "7"])
        self.assertEqual(code, 0)
        direct = sandbox_run(ARITH_SOURCE, "checked_credit", [40, 2],
                             fuel=500, memory=64, max_depth=7)
        self.assertEqual(json.loads(out), direct.receipt)

    def test_eval_error_case_emits_receipt_with_typed_code(self):
        with tempfile.NamedTemporaryFile(
                "w", suffix=".crust", delete=False) as fh:
            fh.write(DIV_SOURCE)
            path = fh.name
        try:
            code, out, _ = run_cli(["eval", path, "ratio", "[1, 0]"])
        finally:
            Path(path).unlink()
        self.assertEqual(code, 1)
        receipt = json.loads(out)
        self.assertEqual(receipt["schema"], "crust/sdk-sandbox-receipt/v1")
        self.assertEqual(receipt["outcome"],
                         {"status": "error", "kind": "DivByZero",
                          "code": "CSB-E007"})

    def test_eval_value_only_prints_only_the_value(self):
        code, out, _ = run_cli(
            ["eval", str(ARITH), "fee_floor", "[10000, 250]",
             "--value-only"])
        self.assertEqual(code, 0)
        self.assertEqual(out, "250\n")

    def test_eval_value_only_error_is_nonzero_without_a_value(self):
        with tempfile.NamedTemporaryFile(
                "w", suffix=".crust", delete=False) as fh:
            fh.write(DIV_SOURCE)
            path = fh.name
        try:
            code, out, err = run_cli(
                ["eval", path, "ratio", "[1, 0]", "--value-only"])
        finally:
            Path(path).unlink()
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("CSB-E007", err)


if __name__ == "__main__":
    unittest.main()
