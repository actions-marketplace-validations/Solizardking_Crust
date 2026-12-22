import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from native.solana_practice import EXAMPLES, policy_checks, registry_checks


class SolanaPracticeTests(unittest.TestCase):
    def test_all_policy_lanes(self):
        cases, digest = policy_checks(EXAMPLES / "developer.crust")
        self.assertEqual(len(cases), 32)
        self.assertEqual(len(digest), 64)
        for lane in {row["lane"] for row in cases}:
            self.assertEqual({row["accepted"] for row in cases if row["lane"] == lane},
                             {True, False})

    def test_fixture_rejects_wrong_bunker_shape(self):
        try:
            from solders.pubkey import Pubkey
        except ImportError:
            self.skipTest("optional Solders dependency")
        fixture = json.loads((EXAMPLES / "fixtures.json").read_text())
        self.assertEqual(len(registry_checks(fixture)), 2)
        fixture["bunker_fixture"]["keys"][0]["bytes"] -= 1
        with self.assertRaisesRegex(ValueError, "Bunker fixture metadata"):
            registry_checks(fixture)

    def test_fixture_rejects_wrong_pda_bump(self):
        try:
            from solders.pubkey import Pubkey
        except ImportError:
            self.skipTest("optional Solders dependency")
        fixture = json.loads((EXAMPLES / "fixtures.json").read_text())
        fixture["sdk_pdas"][0]["bump"] -= 1
        with self.assertRaisesRegex(ValueError, "SDK PDA vector"):
            registry_checks(fixture)

    def test_sdk_policy_must_match_pin(self):
        with TemporaryDirectory() as folder:
            policy = Path(folder) / "changed.crust"
            policy.write_text("fn test() -> bool { true }", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "reviewed pin"):
                policy_checks(EXAMPLES / "developer.crust", policy)
