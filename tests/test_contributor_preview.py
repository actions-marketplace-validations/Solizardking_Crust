import unittest
from unittest.mock import patch
from studio import contributor_preview, toolchain


class ContributorPreviewTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(contributor_preview._CACHE.update, at=0.0, data=None)
        contributor_preview._CACHE.update(at=0.0, data=None)
        patcher = patch.object(contributor_preview, "_fetch", side_effect=OSError("offline test"))
        patcher.start()
        self.addCleanup(patcher.stop)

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

    def test_live_and_stale_status(self):
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc).isoformat()
        slot = {"slot_id":"new-01","title":"Test","status":"open","reward_sol":0.25,
                "deadline":"2027-01-06","issue_url":"https://github.com/Solizardking/Crust/issues/1"}
        data = {"source":"github:Solizardking/Crust@main","fresh":True,"last_sync":now,"slots":[slot]}
        result = contributor_preview.catalog(fetch=lambda:data)
        self.assertTrue(result["live_status"])
        self.assertEqual(result["open_slots"], [slot])
        self.assertTrue(contributor_preview.slot_status("new-01",fetch=lambda:data)["found"])
        data["fresh"]=False
        self.assertEqual(contributor_preview.catalog(fetch=lambda:data)["status"],"snapshot")
        data["fresh"]=True
        data["last_sync"]="2020-01-01T00:00:00Z"
        self.assertFalse(contributor_preview.catalog(fetch=lambda:data)["live_status"])
