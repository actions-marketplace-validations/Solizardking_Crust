"""Deterministic local model checks; not rust-bitcoin or consensus parity."""
from pathlib import Path
import random
import unittest
from compiler.interp import call, load_module

MAX = 2_100_000_000_000_000
U64_MAX = (1 << 64) - 1
BOUNDARIES = [0, 1, MAX - 1, MAX, MAX + 1, U64_MAX]
MODULE = load_module(Path(__file__).with_name("amount.crust").read_text())

class AmountTests(unittest.TestCase):
    def test_boundaries(self):
        for value in BOUNDARIES:
            self.assertEqual(call(MODULE, "valid_amount", value), 0 <= value <= MAX)
        for a in BOUNDARIES:
            for b in BOUNDARIES:
                self.assertEqual(call(MODULE, "sum_fits", a, b), a + b <= MAX)
                self.assertEqual(call(MODULE, "subtract_fits", a, b), 0 <= b <= a <= MAX)

    def test_seeded_pairs(self):
        rng = random.Random(20261225)
        for _ in range(1000):
            a = rng.choice([rng.randrange(MAX + 1), rng.randrange(U64_MAX + 1)])
            b = rng.choice([rng.randrange(MAX + 1), rng.randrange(U64_MAX + 1)])
            self.assertEqual(call(MODULE, "sum_fits", a, b), a + b <= MAX)
            self.assertEqual(call(MODULE, "subtract_fits", a, b), 0 <= b <= a <= MAX)

if __name__ == "__main__":
    unittest.main()
