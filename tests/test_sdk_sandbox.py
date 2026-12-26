"""Tests for the Crust SDK sandbox (sdk/crust-native/sandbox/): arbitrary-
source evaluation under fuel/depth/memory limits with typed I/O and
per-run receipts, plus the regression gate that the merged fixed-corpus
baseline (PR #213) still reproduces its committed receipt byte-for-byte.

Run from the repository root: python3 -m unittest tests.test_sdk_sandbox
"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "sdk" / "crust-native"))

from sandbox import run
from sandbox.compile import compile_source
from sandbox.receipt import receipt_bytes

SDK_DIR = ROOT / "sdk" / "crust-native"
ARITH_SOURCE = (SDK_DIR / "arithmetic.crust").read_text(encoding="utf-8")
MAX = (1 << 64) - 1

GCD_SOURCE = """
fn gcd(a: u64, b: u64) -> u64 {
    if b == 0 { a } else { gcd(b, a % b) }
}
"""

SUM_SOURCE = """
fn sum_to(n: u64) -> u64 {
    if n == 0 { 0 } else { n + sum_to(n - 1) }
}
"""

SPIN_SOURCE = """
fn spin(n: u64) -> u64 { spin(n) }
"""

MISC_SOURCE = """
fn ready(x: u64) -> bool { x > 0 }

fn greet(name: str) -> str { name }

fn ratio(a: u64, b: u64) -> u64 { a / b }

fn asset(target: str) -> str {
    match target {
        "solana.edgenet" => "sol",
        _ => "unknown",
    }
}
"""


def wide_source(count=40):
    lines = [f"    let a{i} = {i + 1};" for i in range(count)]
    return "fn wide() -> u64 {\n" + "\n".join(lines) + "\n    a0\n}\n"


class BaselineRegressionTest(unittest.TestCase):
    def test_baseline_receipt_byte_identical(self):
        committed = (SDK_DIR / "sandbox-baseline-receipt.json").read_bytes()
        proc = subprocess.run(
            [sys.executable, str(SDK_DIR / "sandbox-baseline.py")],
            cwd=ROOT, capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode())
        self.assertEqual(proc.stdout, committed)

    def test_run_receipt_digests_match_baseline(self):
        baseline = json.loads(
            (SDK_DIR / "sandbox-baseline-receipt.json").read_text())
        result = run(ARITH_SOURCE, "checked_credit", [1, 2])
        self.assertTrue(result.ok)
        self.assertEqual(result.receipt["source_sha256"],
                         baseline["source_sha256"])
        self.assertEqual(result.receipt["ir_sha256"], baseline["ir_sha256"])

    def test_corpus_agreement_with_fixtures(self):
        cases = json.loads(
            (SDK_DIR / "arithmetic-cases.json").read_text())["cases"]
        self.assertEqual(len(cases), 49)
        for row in cases:
            a, b = int(row["a"]), int(row["b"])
            for fn, key, kind in (
                    ("checked_credit", "sum", "ArithmeticOverflow"),
                    ("checked_debit", "difference", "ArithmeticUnderflow")):
                result = run(ARITH_SOURCE, fn, [a, b])
                want = row[key]
                if want is None:
                    self.assertFalse(result.ok, (fn, a, b))
                    self.assertEqual(result.error.kind, kind, (fn, a, b))
                else:
                    self.assertTrue(result.ok, (fn, a, b, result.error))
                    self.assertEqual(result.value, int(want), (fn, a, b))


class ArbitrarySourceTest(unittest.TestCase):
    def test_hand_computed_values(self):
        # fee_floor(10000, 250) = 1*250 + 0 = 250
        self.assertEqual(run(ARITH_SOURCE, "fee_floor", [10000, 250]).value,
                         250)
        # fee_floor(9999, 100) = 0 + (9999*100)/10000 = 99 (floor)
        self.assertEqual(run(ARITH_SOURCE, "fee_floor", [9999, 100]).value,
                         99)
        # gcd(1071, 462) = 21; sum_to(100) = 5050
        self.assertEqual(run(GCD_SOURCE, "gcd", [1071, 462]).value, 21)
        # sum_to(100) nests 101 calls: over the default depth cap of 100,
        # so it is a DepthLimit there and 5050 with the cap raised.
        capped = run(SUM_SOURCE, "sum_to", [100])
        self.assertFalse(capped.ok)
        self.assertEqual(capped.error.kind, "DepthLimit")
        self.assertEqual(
            run(SUM_SOURCE, "sum_to", [100], max_depth=200).value, 5050)

    def test_str_bool_and_match(self):
        self.assertEqual(run(MISC_SOURCE, "greet", ["hi"]).value, "hi")
        self.assertIs(run(MISC_SOURCE, "ready", [1]).value, True)
        self.assertIs(run(MISC_SOURCE, "ready", [0]).value, False)
        self.assertEqual(
            run(MISC_SOURCE, "asset", ["solana.edgenet"]).value, "sol")
        self.assertEqual(run(MISC_SOURCE, "asset", ["nope"]).value, "unknown")

    def test_dict_args(self):
        result = run(ARITH_SOURCE, "fee_floor",
                     {"amount": 10000, "bps": 250})
        self.assertTrue(result.ok)
        self.assertEqual(result.value, 250)
        bad = run(ARITH_SOURCE, "fee_floor", {"amount": 1, "nope": 2})
        self.assertFalse(bad.ok)
        self.assertEqual(bad.error.kind, "TypeMismatch")

    def test_ir_dict_and_json_inputs(self):
        ir, ir_text = compile_source(ARITH_SOURCE)
        by_dict = run(ir, "checked_credit", [40, 2])
        by_text = run(ir_text, "checked_credit", [40, 2])
        self.assertEqual(by_dict.value, 42)
        self.assertEqual(by_text.value, 42)
        self.assertEqual(by_dict.receipt["ir_sha256"],
                         by_text.receipt["ir_sha256"])

    def test_compile_error_is_typed_not_traceback(self):
        result = run("fn broken(: u64) -> u64 { 1 }", "broken", [1])
        self.assertFalse(result.ok)
        self.assertEqual(result.error.kind, "CompileError")
        self.assertEqual(result.error.code, "CSB-E014")
        self.assertIsNotNone(result.receipt)


class LimitsTest(unittest.TestCase):
    def test_depth_limit_on_unbounded_recursion(self):
        result = run(SPIN_SOURCE, "spin", [0])
        self.assertFalse(result.ok)
        self.assertEqual(result.error.kind, "DepthLimit")
        self.assertEqual(result.error.code, "CSB-E002")

    def test_fuel_exhaustion(self):
        result = run(SPIN_SOURCE, "spin", [0], fuel=50, max_depth=100_000)
        self.assertFalse(result.ok)
        self.assertEqual(result.error.kind, "FuelExhausted")
        self.assertEqual(result.error.code, "CSB-E001")
        self.assertEqual(result.receipt["fuel_consumed"], 51)

    def test_memory_cap_breach(self):
        result = run(wide_source(), "wide", [], memory=10)
        self.assertFalse(result.ok)
        self.assertEqual(result.error.kind, "MemoryLimit")
        self.assertEqual(result.error.code, "CSB-E003")
        # The same source succeeds under the default cap.
        self.assertTrue(run(wide_source(), "wide", []).ok)

    def test_limits_are_caller_settable(self):
        result = run(SUM_SOURCE, "sum_to", [100], fuel=10)
        self.assertFalse(result.ok)
        self.assertEqual(result.error.kind, "FuelExhausted")


class TypedIoTest(unittest.TestCase):
    def test_rejections(self):
        cases = [
            # bool is not the u64 1
            (run(ARITH_SOURCE, "checked_credit", [True, 1]), "TypeMismatch"),
            # negative is outside u64
            (run(ARITH_SOURCE, "checked_credit", [-1, 1]), "TypeMismatch"),
            # above u64 max
            (run(ARITH_SOURCE, "checked_credit", [MAX + 1, 1]),
             "TypeMismatch"),
            # wrong arity
            (run(ARITH_SOURCE, "checked_credit", [1]), "TypeMismatch"),
            # str where u64 belongs
            (run(ARITH_SOURCE, "checked_credit", ["1", 1]), "TypeMismatch"),
            # unknown function
            (run(ARITH_SOURCE, "missing_fn", [1, 1]), "UnboundName"),
        ]
        for result, kind in cases:
            self.assertFalse(result.ok, kind)
            self.assertEqual(result.error.kind, kind)

    def test_arithmetic_refusals(self):
        over = run(ARITH_SOURCE, "checked_credit", [MAX, 1])
        self.assertEqual(over.error.kind, "ArithmeticOverflow")
        under = run(ARITH_SOURCE, "checked_debit", [0, 1])
        self.assertEqual(under.error.kind, "ArithmeticUnderflow")
        div0 = run(MISC_SOURCE, "ratio", [1, 0])
        self.assertEqual(div0.error.kind, "DivByZero")
        self.assertEqual(div0.error.code, "CSB-E007")

    def test_muldiv_and_ceildiv_match_interpreter(self):
        source = """
fn fee_micro(notional_micro: u64, fee_bps: u64, scale: u64) -> u64 {
    muldiv(notional_micro, fee_bps, scale)
}

fn fee_ceil(notional_micro: u64, fee_bps: u64, scale: u64) -> u64 {
    ceildiv(notional_micro, fee_bps, scale)
}
"""
        floor = run(source, "fee_micro", [1_000_000, 1, 10_000])  # pragma: allowlist secret
        self.assertTrue(floor.ok, floor.error)
        self.assertEqual(floor.value, 100)
        ceil = run(source, "fee_ceil", [1_000_001, 1, 10_000])  # pragma: allowlist secret
        self.assertTrue(ceil.ok, ceil.error)
        self.assertEqual(ceil.value, 101)
        div0 = run(source, "fee_micro", [1, 1, 0])
        self.assertFalse(div0.ok)
        self.assertEqual(div0.error.kind, "DivByZero")
        wide = run(source, "fee_micro", [MAX, MAX, 1])
        self.assertFalse(wide.ok)
        self.assertEqual(wide.error.kind, "ArithmeticOverflow")

    def test_assertion_failure(self):
        result = run(ARITH_SOURCE, "fee_floor", [1000, 10001])
        self.assertFalse(result.ok)
        self.assertEqual(result.error.kind, "AssertionFailed")


class ReceiptTest(unittest.TestCase):
    def test_determinism_byte_identical(self):
        first = run(GCD_SOURCE, "gcd", [1071, 462])
        second = run(GCD_SOURCE, "gcd", [1071, 462])
        self.assertEqual(receipt_bytes(first.receipt),
                         receipt_bytes(second.receipt))
        self.assertEqual(first.receipt_digest, second.receipt_digest)

    def test_receipt_shape(self):
        result = run(ARITH_SOURCE, "checked_credit", [1, 2])
        receipt = result.receipt
        self.assertEqual(receipt["schema"], "crust/sdk-sandbox-receipt/v1")
        self.assertEqual(receipt["function"], "checked_credit")
        self.assertEqual(receipt["fuel_consumed"], result.stats["fuel_used"])
        self.assertEqual(receipt["outcome"],
                         {"status": "ok", "value": {"type": "u64", "value": 3}})
        self.assertEqual(len(receipt["inputs_sha256"]), 64)

    def test_error_receipt_carries_code(self):
        result = run(MISC_SOURCE, "ratio", [1, 0])
        self.assertEqual(result.receipt["outcome"],
                         {"status": "error", "kind": "DivByZero",
                          "code": "CSB-E007"})


if __name__ == "__main__":
    unittest.main()
