"""Extra checks for the native CTC1 lifecycle ELF (native/token_lifecycle.py)."""
from pathlib import Path
import hashlib
import importlib.util
import json
import unittest

from compiler.sbpf_supply import compile_supply
from compiler.sbpf_token import compile_token
from native.token_lifecycle import build

ROOT = Path(__file__).resolve().parents[1]
TRANSFER_SHA = "3dcd429c04de41885be6747ee3b79aa0c55a5a2dd14e0aae2d3753dea1f20793"
SUPPLY_SHA = "8e776bfc7955038e0515061fa25a92ab526112bfc3287ab6c6ceacc5cd987aa5"


class LifecycleStreamsTest(unittest.TestCase):
    def test_embedded_streams_are_the_existing_programs(self):
        transfer = compile_token((ROOT / "stdlib/token.crust").read_text())
        supply = compile_supply((ROOT / "stdlib/token_supply.crust").read_text())
        self.assertEqual(hashlib.sha256(transfer).hexdigest(), TRANSFER_SHA)
        self.assertEqual(hashlib.sha256(supply).hexdigest(), SUPPLY_SHA)
        text = build()[120:]
        streams = transfer[120:] + supply[120:]
        # The two bodies sit back to back at the end of the text, on an
        # instruction boundary, byte for byte.
        self.assertTrue(text.endswith(streams))
        self.assertEqual((len(text) - len(streams)) % 8, 0)


@unittest.skipUnless(importlib.util.find_spec("solders"), "native replay extra required")
class LifecycleWalkTest(unittest.TestCase):
    def test_short_walk(self):
        from native.lifecycle_walk import replay
        report = replay(build(), steps=150)
        self.assertEqual(report["mismatches"], 0)
        self.assertEqual(report["invariant_failures"], 0)
        self.assertGreater(report["accepted"], 30)
        self.assertGreater(report["rejected"], 30)

    def test_receipt_reproduces(self):
        from native.lifecycle_walk import replay
        receipt = json.loads((ROOT / "native/receipts/ctc1-lifecycle-walk.json").read_text())
        self.assertEqual(replay(build(), receipt["seed"], receipt["steps"]), receipt)


if __name__ == "__main__":
    unittest.main()
