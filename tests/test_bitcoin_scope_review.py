"""Native Crust review-status example; not a Bitcoin verifier."""
import unittest
from importlib.util import find_spec
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'examples/bitcoin/research/scope_review.crust'


@unittest.skipUnless(find_spec('z3'), 'needs z3-solver')
class ScopeReviewTest(unittest.TestCase):
    def test_native_review_program(self):
        from verify.program import prove_program
        result = prove_program(SOURCE.read_text(encoding='utf-8'))
        self.assertEqual(result['status'], 'proved')
        self.assertEqual(result['bytes']['status'], 'proved')
        self.assertEqual(len(result['rules']), 5)
        self.assertTrue(all(rule['status'] == 'proved' for rule in result['rules']))


if __name__ == '__main__':
    unittest.main()
