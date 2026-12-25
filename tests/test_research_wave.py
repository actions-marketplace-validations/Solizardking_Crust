import unittest
from unittest.mock import patch
from studio import contributor_preview, toolchain


class ResearchWaveTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(contributor_preview._CACHE.update, at=0.0, data=None)
        contributor_preview._CACHE.update(at=0.0, data=None)
        patcher = patch.object(contributor_preview, "_fetch", side_effect=OSError("offline test"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_conditional_snapshot(self):
        result = toolchain.call_tool("crust_svm_research_wave", {})
        self.assertEqual(result["status"], "snapshot")
        self.assertEqual(len(result["slots"]), 5)
        self.assertFalse(result["live_status"])
        self.assertFalse(result["verified_proofs"])
        self.assertTrue(all(row["activation_status"] == "conditional_activation_posted"
                            for row in result["slots"]))

    def test_conditional_slots_excluded_from_open_catalog(self):
        wave = contributor_preview.research_wave()
        catalog = contributor_preview.catalog()
        self.assertEqual(catalog["status"], "snapshot")
        self.assertFalse({row["slot_id"] for row in wave["slots"]}
                         & {row["slot_id"] for row in catalog["open_slots"]})

    def test_missing_snapshot_fails_closed(self):
        with patch.object(contributor_preview, "WAVE") as path:
            path.read_text.side_effect = OSError("missing")
            self.assertEqual(contributor_preview.research_wave()["status"], "unavailable")
            self.assertEqual(contributor_preview.catalog()["status"], "unavailable")

    def test_no_arguments(self):
        with self.assertRaises(ValueError):
            toolchain.call_tool("crust_svm_research_wave", {"unexpected": True})
