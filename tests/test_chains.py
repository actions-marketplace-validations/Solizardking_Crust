"""Tests for the chain execution models (chains/).

Two kinds of checks, kept distinct on purpose:

- the Lean model modules must elaborate under the pinned Lean
  toolchain (a kernel-side fact about the model text);
- the Python mirrors must agree with the Lean models' worked
  examples on concrete inputs. Mirror agreement is agreement, not
  proof — the kernel checks live in test_prover.py.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from chains import CHAINS, get_chain
from prover.engine import find_lean, run_lean


class MirrorTests(unittest.TestCase):
    def test_solana_examples(self):
        solana = get_chain("solana")
        accts = [(100, 7), (50, 7)]
        ix = {"src": 0, "dst": 1, "amount": 30, "signer": True}
        self.assertEqual(solana.step(accts, ix), [(70, 7), (80, 7)])
        self.assertEqual(solana.total(solana.step(accts, ix)), 150)
        self.assertIsNone(solana.step(accts, {**ix, "signer": False}))
        self.assertIsNone(solana.step(accts, {**ix, "amount": 300}))
        self.assertIsNone(solana.step([(100, 9), (50, 7)], ix))  # unowned

    def test_bitcoin_examples(self):
        bitcoin = get_chain("bitcoin")
        self.assertEqual(
            bitcoin.spend([(1, 50000), (2, 30000)], [1], [(3, 45000)],
                          5000, True),
            [(2, 30000), (3, 45000)])
        self.assertIsNone(
            bitcoin.spend([(1, 50000)], [1], [(3, 46000)], 5000, True))
        self.assertIsNone(
            bitcoin.spend([(1, 50000)], [1], [(3, 45000)], 5000, False))
        self.assertIsNone(
            bitcoin.spend([(1, 50000)], [9], [(3, 45000)], 5000, True))

    def test_ethereum_examples(self):
        ethereum = get_chain("ethereum")
        call = {"src": 0, "dst": 1, "value": 40, "slot_value": 99}
        self.assertEqual(ethereum.step([(100, 0), (10, 0)], call),
                         [(60, 0), (50, 99)])
        self.assertEqual(
            ethereum.total(ethereum.step([(100, 0), (10, 0)], call)), 110)
        self.assertIsNone(
            ethereum.step([(100, 0), (10, 0)], {**call, "value": 400}))

    def test_zcash_examples(self):
        zcash = get_chain("zcash")
        self.assertEqual(
            zcash.spend([(1, 100), (2, 50)], [], [1], [(3, 60), (4, 40)]),
            ([(2, 50), (3, 60), (4, 40)], [1]))
        self.assertIsNone(zcash.spend([(1, 100)], [1], [1], [(3, 100)]))
        self.assertIsNone(zcash.spend([(1, 100)], [], [1], [(3, 90)]))

    def test_cardano_examples(self):
        cardano = get_chain("cardano")
        utxos = [(1, 100, 7), (2, 50, 0)]
        self.assertEqual(cardano.spend(utxos, [1], [(3, 98, 9)], 2, True, 10, 20, 15),
                         [(2, 50, 0), (3, 98, 9)])
        self.assertIsNone(cardano.spend(utxos, [1], [(3, 99, 9)], 2, True, 10, 20, 15))
        self.assertIsNone(cardano.spend(utxos, [1], [(3, 98, 9)], 2, False, 10, 20, 15))
        self.assertIsNone(cardano.spend(utxos, [1], [(3, 98, 9)], 2, True, 10, 20, 20))
        self.assertIsNone(cardano.spend(utxos, [4], [(3, 98, 9)], 2, True, 10, 20, 15))
        self.assertIsNone(cardano.spend([(1, 10, 0)], [1, 1], [(2, 20, 0)], 0, True, 0, 10, 1))


@unittest.skipUnless(find_lean(), "lean toolchain not available")
class LeanModelTests(unittest.TestCase):
    def test_models_elaborate(self):
        lean = find_lean()
        for name, module in sorted(CHAINS.items()):
            with self.subTest(chain=name):
                rc, out, err = run_lean(lean, module.MODEL_LEAN)
                self.assertEqual(rc, 0, f"{name} model failed: {err or out}")


if __name__ == "__main__":
    unittest.main()
