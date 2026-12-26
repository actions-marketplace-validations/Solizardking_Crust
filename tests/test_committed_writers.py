"""Scripts that rewrite committed files must write LF on every system.

Path.write_text turns "\\n" into CRLF on Windows unless newline is given. This reads
the source, so it finds a missing newline on Linux and macOS too.
"""
import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WRITERS = (
    "scripts/build_anything_catalog.py",
    "scripts/build_contributors.py",
    "scripts/check_evidence.py",
    "scripts/competition_page.py",
    "scripts/evidence_catalog.py",
    "scripts/sync_bounty_board.py",
    "svm-notes/scripts/build_catalog.py",
    "svm-notes/scripts/build_portal.py",
    "svm-notes/scripts/build_registry.py",
    "tools/checked_u64.py",
)


class CommittedWriterTest(unittest.TestCase):
    def test_every_write_uses_lf(self):
        for name in WRITERS:
            calls = [node for node in ast.walk(ast.parse((ROOT / name).read_text(encoding="utf-8")))
                     if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "write_text"]
            self.assertTrue(calls, f"{name} no longer calls write_text. Update WRITERS")
            for call in calls:
                newline = next((k.value for k in call.keywords if k.arg == "newline"), None)
                with self.subTest(script=name, line=call.lineno):
                    self.assertEqual(getattr(newline, "value", None), "\n",
                                     f"{name}:{call.lineno} writes CRLF on Windows. Pass newline=\"\\n\"")


if __name__ == "__main__":
    unittest.main()
