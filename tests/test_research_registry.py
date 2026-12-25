import subprocess
import sys
import unittest
from unittest.mock import patch
from pathlib import Path
from studio import toolchain, contributor_preview


class ResearchRegistryTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(contributor_preview._CACHE.update, at=0.0, data=None)
        contributor_preview._CACHE.update(at=0.0, data=None)
        patcher = patch.object(contributor_preview, "_fetch", side_effect=OSError("offline test"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_catalog(self):
        data = toolchain.call_tool("crust_research_list", {})
        self.assertEqual([r["id"] for r in data["notes"]], ["SVMN-0001", "SVMN-0002", "SVMN-0332", "SVMN-0333"])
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

    def test_partly_checked_note_is_not_called_reproduced(self):
        row = toolchain.call_tool("crust_research_evidence", {"note_id": "SVMN-0332"})
        self.assertEqual(row["independent_review"], {"status": "pending"})
        self.assertEqual(row["verification_status"], "committed_receipt_not_replayed")
        self.assertIn("receipt.json", row["artifact_sha256"])
        self.assertTrue(row["receipt_url"].endswith("/svmn-0332-host-provenance/EVIDENCE.json"))
        self.assertFalse(row["proof_replayed"])


class PublicPagesTest(unittest.TestCase):
    def test_every_page_built_from_the_ledger_is_current(self):
        root = Path(__file__).resolve().parents[1]
        run = subprocess.run([sys.executable, str(root / "scripts" / "sync_bounty_board.py"), "--check"],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_research_portal_is_current_with_the_registry(self):
        # build_portal.py --check is byte-identity, which is strictly
        # stronger than "every registry note id appears in the portal":
        # a missing or edited note card (the #378 hand-fix) fails here.
        root = Path(__file__).resolve().parents[1]
        run = subprocess.run([sys.executable, str(root / "svm-notes" / "scripts" / "build_portal.py"), "--check"],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
