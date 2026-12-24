import unittest
from unittest.mock import patch
from studio import contributor_preview, toolchain


class ContributorPreviewTests(unittest.TestCase):
    def test_onboarding(self):
        data = toolchain.call_tool("crust_contributor_guide", {})
        self.assertTrue(data["review_required"])
        self.assertEqual(data["mcp"], "https://crust.trade/mcp")
        self.assertEqual(data["wallet_standard"], "https://openwallet.sh/")

    def test_public_catalog(self):
        result = toolchain.call_tool("crust_bounties", {})
        self.assertEqual(result["status"], "snapshot")
        self.assertTrue(all(s["status"] == "open" for s in result["open_slots"]))
        self.assertTrue(all(set(s) == {"slot_id", "title", "status", "reward_sol", "deadline", "issue_url"}
                            for s in result["open_slots"]))

    def test_no_arguments_or_wallet_operations(self):
        for name in ("crust_bounties", "crust_contributor_guide"):
            with self.assertRaises(ValueError):
                toolchain.call_tool(name, {"unrecognized": "test"})

    def test_missing_ledger(self):
        with patch.object(contributor_preview, "LEDGER") as ledger:
            ledger.read_text.side_effect = OSError("missing")
            self.assertEqual(contributor_preview.catalog()["status"], "unavailable")
