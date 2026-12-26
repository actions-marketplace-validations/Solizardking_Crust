import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("research_client", HERE / "client.py")
client = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(client)


class ClientTests(unittest.TestCase):
    def test_reference(self):
        self.assertEqual(client.model_step(60, 40, 100), (True, 100))
        self.assertEqual(client.model_step(60, 50, 100), (False, 60))
        self.assertEqual(client.model_step(1, client.U64_MAX, 100), (False, 1))

    def test_replay(self):
        r = client.replay()
        self.assertEqual(r["proof_status"], "proved")
        self.assertEqual(r["rules_proved"], 2)
        self.assertEqual(r["reference_agreement"], 6)
        self.assertEqual(r["final_account"], {"cap": 100, "saved": 100})
        self.assertEqual([s["accepted"] for s in r["steps"]],
                         [True, False, True, True, False, False])
        self.assertEqual(r["steps"][0]["data_sha256"], r["steps"][1]["data_sha256"])
        self.assertEqual(r["steps"][3]["data_sha256"], r["steps"][5]["data_sha256"])

    def test_receipt_check(self):
        cmd = [sys.executable, str(HERE / "client.py"), "check"]
        self.assertIn(b"PASS", subprocess.check_output(cmd))
        with tempfile.TemporaryDirectory() as tmp:
            altered = Path(tmp) / "altered.json"
            value = json.loads((HERE / "receipt.json").read_text(encoding="utf-8"))
            value["reference_agreement"] = 0
            altered.write_text(json.dumps(value), encoding="utf-8")
            result = subprocess.run(cmd + ["--receipt", str(altered)], capture_output=True)
            self.assertEqual(result.returncode, 1)

    def test_cli_reproducible(self):
        cmd = [sys.executable, str(HERE / "client.py"), "replay"]
        first = subprocess.check_output(cmd)
        second = subprocess.check_output(cmd)
        self.assertEqual(first, second)
        self.assertEqual(json.loads(first)["reference_agreement"], 6)

    def test_replay_pinned_matches_receipt_without_changing_check(self):
        pinned = client.replay_pinned()
        receipt = json.loads((HERE / "receipt.json").read_text(encoding="utf-8"))
        self.assertEqual(pinned["elf_sha256"], receipt["elf_sha256"])
        self.assertEqual(pinned["steps"], receipt["steps"])
        self.assertEqual(client.replay(), receipt)
        cmd = [sys.executable, str(HERE / "client.py"), "check"]
        self.assertIn(b"PASS", subprocess.check_output(cmd))


if __name__ == "__main__":
    unittest.main()
