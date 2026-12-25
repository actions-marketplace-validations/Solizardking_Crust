"""Deterministic tests for CA-07 generated/log_core.crust.

Verifies all 16 automatically lowered rust-lang/log Level & LevelFilter
functions against an independent Python reference model of the pinned Rust
semantics, including invalid-discriminant traps and saturation boundaries.
"""

from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path

from compiler.interp import CrustTrap, call, load_module
from compiler.typecheck import U64_MAX

HERE = Path(__file__).resolve().parent
CRUST_PATH = HERE / "generated" / "log_core.crust"
RECEIPT_PATH = HERE / "receipt.json"
DIFF_RESULTS_PATH = HERE / "diff_results.json"
DIFF_HARNESS_PATH = HERE / "diff_harness.rs"

NAMES = ["OFF", "ERROR", "WARN", "INFO", "DEBUG", "TRACE"]


def ref_cmp(a: int, b: int) -> int:
    if a < b:
        return 0
    return 1 if a == b else 2


class Ca07LogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.source = CRUST_PATH.read_text(encoding="utf-8")
        cls.module = load_module(cls.source)
        cls.receipt = json.loads(RECEIPT_PATH.read_text(encoding="utf-8"))

    def test_receipt_counts_consistent(self) -> None:
        c = self.receipt["counts"]
        self.assertEqual(c["generated"], 16)
        self.assertEqual(c["type_checked"], 16)
        self.assertEqual(c["executable"], 16)
        self.assertEqual(c["runtime_tested"], 16)
        self.assertEqual(c["formally_proved"], 0)
        self.assertEqual(
            c["generated"] + c["blocked_non_test"],
            c["denominator_non_test_source_bodies"],
        )

    def test_level_from_usize(self) -> None:
        for u in [0, 1, 2, 3, 4, 5, 6, 42, U64_MAX]:
            expected = u if 1 <= u <= 5 else 0
            self.assertEqual(call(self.module, "level_from_usize", u), expected)

    def test_level_filter_from_usize(self) -> None:
        for u in [0, 1, 2, 3, 4, 5, 6, 99, U64_MAX]:
            expected = u if 0 <= u <= 5 else U64_MAX
            self.assertEqual(call(self.module, "level_filter_from_usize", u), expected)

    def test_max_variants(self) -> None:
        self.assertEqual(call(self.module, "level_max"), 5)
        self.assertEqual(call(self.module, "level_filter_max"), 5)

    def test_conversions(self) -> None:
        for lv in range(1, 6):
            self.assertEqual(call(self.module, "level_to_level_filter", lv), lv)
        # Note: LevelFilter::from_usize(0) returns Some(LevelFilter::Off) -> 0
        self.assertEqual(call(self.module, "level_to_level_filter", 0), 0)
        for bad in [6, 100, U64_MAX]:
            with self.assertRaises(CrustTrap):
                call(self.module, "level_to_level_filter", bad)
        for lf in [0, 1, 2, 3, 4, 5, 6, 100]:
            expected = lf if 1 <= lf <= 5 else 0
            self.assertEqual(call(self.module, "level_filter_to_level", lf), expected)

    def test_as_str_and_bounds_trap(self) -> None:
        for lv in range(1, 6):
            self.assertEqual(call(self.module, "level_as_str", lv), NAMES[lv])
        for bad in [0, 6, 99]:
            with self.assertRaises(CrustTrap):
                call(self.module, "level_as_str", bad)

        for lf in range(0, 6):
            self.assertEqual(call(self.module, "level_filter_as_str", lf), NAMES[lf])
        for bad in [6, 7, U64_MAX]:
            with self.assertRaises(CrustTrap):
                call(self.module, "level_filter_as_str", bad)

    def test_increment_and_decrement_severity(self) -> None:
        for lv in range(1, 6):
            self.assertEqual(call(self.module, "level_increment_severity", lv), min(5, lv + 1))
            self.assertEqual(call(self.module, "level_decrement_severity", lv), max(1, lv - 1))
        # Boundary: Level::Error (1) decrements to self; Level::Trace (5) increments to self
        self.assertEqual(call(self.module, "level_decrement_severity", 1), 1)
        self.assertEqual(call(self.module, "level_increment_severity", 5), 5)
        # Saturating sub at 0 does not underflow trap
        self.assertEqual(call(self.module, "level_decrement_severity", 0), 0)
        # Checked add overflow traps at U64_MAX
        with self.assertRaises(CrustTrap):
            call(self.module, "level_increment_severity", U64_MAX)

        for lf in range(0, 6):
            self.assertEqual(call(self.module, "level_filter_increment_severity", lf), min(5, lf + 1))
            self.assertEqual(call(self.module, "level_filter_decrement_severity", lf), max(0, lf - 1))
        self.assertEqual(call(self.module, "level_filter_decrement_severity", 0), 0)
        self.assertEqual(call(self.module, "level_filter_increment_severity", 5), 5)
        with self.assertRaises(CrustTrap):
            call(self.module, "level_filter_increment_severity", U64_MAX)

    def test_cross_type_eq_and_partial_cmp(self) -> None:
        for lv in range(1, 6):
            for lf in range(0, 6):
                self.assertEqual(
                    call(self.module, "level_eq_level_filter", lv, lf),
                    lv == lf,
                )
                self.assertEqual(
                    call(self.module, "level_filter_eq_level", lf, lv),
                    lf == lv,
                )
                self.assertEqual(
                    call(self.module, "level_partial_cmp_level_filter", lv, lf),
                    ref_cmp(lv, lf),
                )
                self.assertEqual(
                    call(self.module, "level_filter_partial_cmp_level", lf, lv),
                    ref_cmp(lf, lv),
                )

    def test_differential_replay_artifact_consistent(self) -> None:
        diff = json.loads(DIFF_RESULTS_PATH.read_text(encoding="utf-8"))
        self.assertTrue(self.receipt["runtime_rust_comparison"])
        s = diff["summary"]
        self.assertEqual(s["functions_covered"], 16)
        self.assertEqual(s["total_vectors"], 200)
        self.assertEqual(s["ok_vectors"], 189)
        self.assertEqual(s["trap_vectors"], 11)
        self.assertEqual(s["matched"], 200)
        self.assertEqual(s["mismatched"], 0)
        self.assertEqual(
            diff["artifact_sha256"]["generated/log_core.crust"],
            hashlib.sha256(CRUST_PATH.read_bytes()).hexdigest(),
        )
        self.assertEqual(
            diff["artifact_sha256"]["diff_harness.rs"],
            hashlib.sha256(DIFF_HARNESS_PATH.read_bytes()).hexdigest(),
        )


if __name__ == "__main__":
    unittest.main()
