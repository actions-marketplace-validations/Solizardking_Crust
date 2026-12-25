import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from studio import fellowship


class FellowshipTests(unittest.TestCase):
    def test_snapshot_and_privacy(self):
        row = {"slot_id": "A", "status": "accepted", "stage": "activated_report_pending",
               "contributor": "example", "tx_signature": "private-fixture"}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ledger.json"
            with patch.object(fellowship, "LEDGER", path):
                path.write_text(json.dumps({"schema": "crust-bounty-ledger/v1", "slots": [row]}))
                result = fellowship.directory()
                self.assertEqual(result, fellowship.directory())
                self.assertEqual(result["contributors"][0]["appointment"], "not_asserted")
                self.assertEqual(result["findings"][0]["kind"], "accepted_stage_conflict")
                self.assertNotIn("private-fixture", json.dumps(result))
                self.assertFalse(result["payment_verified"])
                path.write_text(json.dumps({"schema": "crust-bounty-ledger/v1", "slots": [row, row]}))
                self.assertEqual(fellowship.directory(), {"status": "unavailable"})
