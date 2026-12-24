import unittest
from studio import toolchain


class ResearchRegistryTest(unittest.TestCase):
    def test_catalog(self):
        data = toolchain.call_tool("crust_research_list", {})
        self.assertEqual([r["id"] for r in data["notes"]], ["SVMN-0001", "SVMN-0002", "SVMN-0333"])
        self.assertEqual(data["notes"][0]["verification_status"], "reference_only")

    def test_search(self):
        data = toolchain.call_tool("crust_research_search", {"query": "signature"})
        self.assertEqual([r["id"] for r in data["notes"]], ["SVMN-0002"])

    def test_evidence(self):
        note = toolchain.call_tool("crust_research_evidence", {"note_id": "SVMN-0002"})
        self.assertFalse(note["proof_replayed"])
        self.assertEqual(note["independent_review"]["status"], "pending")
        self.assertIn("results/receipt.json", note["artifact_sha256"])

    def test_unknown(self):
        self.assertEqual(toolchain.call_tool("crust_research_get", {"note_id": "SVMN-9999"})["status"], "not_found")

    def test_bounds(self):
        with self.assertRaises(ValueError):
            toolchain.call_tool("crust_research_search", {"query": "a" * 129})

    def test_bounty_aliases(self):
        self.assertEqual(toolchain.call_tool("crust_bounty_list", {}), toolchain.call_tool("crust_bounties", {}))
        self.assertEqual(toolchain.call_tool("crust_bounty_status", {}), toolchain.call_tool("crust_svm_research_wave", {}))

    def test_reviewed_note(self):
        row = toolchain.call_tool("crust_research_evidence", {"note_id": "SVMN-0333"})
        self.assertEqual(row["independent_review"]["status"], "reproduced")
        self.assertEqual(len(row["artifact_sha256"]), 7)
        self.assertFalse(row["proof_replayed"])
