import json
import unittest
from pathlib import Path

from compiler.interp import CrustTrap

from .replay import report
from .summary import (
    HAND_CASES,
    SIZES,
    State,
    crust_trace,
    fictional_weights,
    generated,
    limit_for,
    native,
    reference_trace,
    verify_trace,
)


class WeightSummaryTests(unittest.TestCase):
    def test_receipt(self):
        expected = Path(__file__).with_name("receipt.json").read_text(encoding="utf-8")
        self.assertEqual(report(), json.loads(expected))

    def test_hand_cases_exact(self):
        # Literal expected traces, independent of every implementation.
        self.assertEqual(
            reference_trace([2, 5, 13], 20),
            [State(2, 1, 2, 0), State(7, 2, 5, 0), State(20, 3, 13, 0)],
        )
        self.assertEqual(
            reference_trace([13, 5, 2], 20),
            [State(13, 1, 13, 0), State(18, 2, 13, 0), State(20, 3, 13, 0)],
        )
        self.assertEqual(
            reference_trace([7, 7, 7], 20),
            [State(7, 1, 7, 0), State(14, 2, 7, 0), State(20, 3, 7, 1)],
        )
        for weights, limit in HAND_CASES.values():
            expected = reference_trace(weights, limit)
            for run in (native, generated()):
                self.assertEqual(crust_trace(weights, limit, run), expected)

    def test_sizes_match_all_variants(self):
        backend = generated()
        for size in SIZES:
            weights = fictional_weights(size)
            limit = limit_for(size)
            expected = reference_trace(weights, limit)
            self.assertEqual(crust_trace(weights, limit, native), expected)
            self.assertEqual(crust_trace(weights, limit, backend), expected)
            if size:
                self.assertEqual(expected[-1].count, size)
                self.assertLessEqual(expected[-1].capped_total, limit)

    def test_negative_controls(self):
        trace_a = reference_trace([2, 5, 13], 20)
        trace_b = reference_trace([13, 5, 2], 20)
        # Same final state, different trace: final-only checks are not enough.
        self.assertEqual(trace_a[-1], trace_b[-1])
        with self.assertRaises(ValueError):
            verify_trace([2, 5, 13], 20, trace_b)
        with self.assertRaises(ValueError):
            verify_trace([2, 5, 13], 20, trace_a + trace_a)
        with self.assertRaises(ValueError):
            verify_trace(
                [7, 7, 7],
                20,
                [State(7, 1, 7, 0), State(14, 2, 7, 0), State(21, 3, 7, 0)],
            )

    def test_boundaries_and_refusals(self):
        self.assertEqual(native("next_total", 20, 0, 20), 20)
        self.assertEqual(native("next_total", 19, 20, 20), 20)
        self.assertEqual(native("next_over", 0, 19, 20, 20), 1)
        self.assertEqual(native("next_over", 0, 20, 0, 20), 0)
        self.assertTrue(native("is_saturated", 20, 20))
        self.assertFalse(native("is_saturated", 19, 20))
        for fn, args in [
            ("next_total", (21, 0, 20)),
            ("next_total", (0, 21, 20)),
            ("next_over", (0, 0, 21, 20)),
            ("next_count", (1000000001,)),
        ]:
            with self.assertRaises(CrustTrap):
                native(fn, *args)
        with self.assertRaises(ValueError):
            reference_trace([21], 20)
        with self.assertRaises(ValueError):
            reference_trace([-1], 20)


if __name__ == "__main__":
    unittest.main()
