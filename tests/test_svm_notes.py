"""svm-notes/: names, ids, index and committed receipts agree. Needs no Lean and runs no note."""
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from crustcli import note as N  # noqa: E402

FOLDER = ROOT / "svm-notes"
NOTES = FOLDER / "notes"
NAME = re.compile(r"svmn-(\d{4})-[a-z0-9]+(?:-[a-z0-9]+)*")


def notes():
    return sorted(p for p in NOTES.iterdir() if p.is_dir())


def checked():
    """The notes that carry a machine-checked manifest."""
    return [p for p in notes() if (p / "note.json").exists()]


class SvmNotes(unittest.TestCase):
    def test_there_is_at_least_one_checked_note(self):
        self.assertTrue(checked())

    def test_names_ids_and_index(self):
        index = (FOLDER / "README.md").read_text(encoding="utf-8")
        numbers = []
        for path in notes():
            with self.subTest(note=path.name):
                match = NAME.fullmatch(path.name)
                self.assertIsNotNone(match, "name the folder svmn-NNNN-short-title")
                numbers.append(match[1])
                self.assertIn(f"](notes/{path.name}/README.md)", index, "add the note to svm-notes/README.md")
                if path in checked():
                    manifest = json.loads((path / "note.json").read_text(encoding="utf-8"))
                    self.assertEqual(manifest["id"], f"SVMN-{match[1]}")
        self.assertEqual(len(numbers), len(set(numbers)), "two notes share a number")

    def test_committed_receipts_are_full_passes_of_these_files(self):
        for path in checked():
            with self.subTest(note=path.name):
                receipt = json.loads((path / "results" / "receipt.json").read_text(encoding="utf-8"))
                self.assertEqual((receipt["mode"], receipt["verdict"]), ("full", "pass"))
                N.validate_receipt(receipt, path)


if __name__ == "__main__":
    unittest.main()
