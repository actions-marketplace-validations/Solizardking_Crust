"""Tests for the BOT-06 typed-data guide; offline, stdlib only.

From the repository root:
    PYTHONPATH=. python3 -B -m unittest discover \
        -s research/bot06-typed-data-guide -v
"""
from pathlib import Path
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


class Guide(unittest.TestCase):
    def test_check_passes(self):
        out = subprocess.run(
            [sys.executable, "-B",
             "research/bot06-typed-data-guide/check.py"],
            cwd=ROOT, env={"PYTHONPATH": ".", "PATH": "/usr/bin:/bin"},
            capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("BOT-06 offline check: PASS", out.stdout)

    def test_readme_outputs_match_exercises(self):
        readme = (HERE / "README.md").read_text()
        for line in [
            "label(7, 0, 255)  ->  (7, 0, 255)",
            "pick((7, 0, 255), 2)  ->  255",
            "same((7, 0, 255), (7, 0, 255))  ->  True",
            "first(7, 0, 255)  ->  7",
            "last(7, 0, 255)  ->  255",
        ]:
            self.assertIn(line, readme)

    def test_scope_table_present(self):
        readme = (HERE / "README.md").read_text()
        for phrase in ["Host (this guide)", "sBPF (#1036)",
                       "Model proof", "1c1123863810c5d9bf85380430d35f7efec25607",
                       "06ecbc76a315c1c45dee950e452594600ba4b461"]:
            self.assertIn(phrase, readme)


if __name__ == "__main__":
    unittest.main()
