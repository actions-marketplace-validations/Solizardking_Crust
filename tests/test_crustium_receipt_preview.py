import importlib.util
import json
from pathlib import Path
import unittest

PATH = Path(__file__).resolve().parents[1] / "research/crustium/receipt_preview.py"
SPEC = importlib.util.spec_from_file_location("receipt_preview", PATH)
preview_module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(preview_module)


def sample():
    return {
        "schema": "solana-evidence/v1", "project": "crust",
        "source_commit": "0" * 40, "question": "Synthetic schema example",
        "evidence": [{"kind": "local_replay", "status": "not_run",
                      "network": "none", "scope": "Illustration only",
                      "artifacts": []}],
        "limitations": ["Not verified"], "authorization": False,
    }


class TestReceiptPreview(unittest.TestCase):
    def test_descriptive_only(self):
        raw = json.dumps(sample()).encode()
        result = preview_module.preview(raw)
        self.assertTrue(result["format_valid"])
        self.assertFalse(result["authorization"])
        self.assertFalse(result["artifact_checks_performed"])
        self.assertFalse(result["proof_checks_performed"])
        self.assertEqual(result, preview_module.preview(raw))

    def test_no_authorization(self):
        record = sample()
        record["authorization"] = True
        with self.assertRaises(ValueError):
            preview_module.preview(json.dumps(record).encode())

    def test_invalid_format(self):
        with self.assertRaises(ValueError):
            preview_module.preview(b"{}")

    def test_duplicate_fields(self):
        with self.assertRaises(ValueError):
            preview_module.preview(b'{"schema":"first","schema":"second"}')

    def test_bounded_input(self):
        with self.assertRaises(ValueError):
            preview_module.preview(b" " * (preview_module.MAX_BYTES + 1))


if __name__ == "__main__":
    unittest.main()
