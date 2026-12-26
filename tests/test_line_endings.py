"""Git must check every file out with exactly the bytes that were committed.

Receipts and locks pin file hashes. Git for Windows converts text files to CRLF
unless .gitattributes forbids it.
"""
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless((ROOT / ".git").exists() and shutil.which("git"), "needs a Git checkout")
class LineEndingsTest(unittest.TestCase):
    def git(self, *args, **kw):
        return subprocess.run(["git", "-C", str(ROOT), *args], check=True, capture_output=True, **kw).stdout

    def test_git_may_not_convert_any_file(self):
        names = self.git("ls-files", "-z")
        fields = self.git("check-attr", "-z", "--stdin", "text", input=names).split(b"\0")
        convertible = [name.decode() for name, value in zip(fields[0::3], fields[2::3]) if value != b"unset"]
        self.assertEqual(convertible, [], "add `* -text` back to .gitattributes")

    def test_this_checkout_was_not_converted(self):
        converted = []
        for row in self.git("ls-files", "-z", "--eol").split(b"\0"):
            info, _, name = row.partition(b"\t")
            if info.startswith(b"i/lf ") and info.split()[1] in (b"w/crlf", b"w/mixed"):
                converted.append(name.decode())
        self.assertEqual(converted, [], "these files have CRLF line endings here but LF in Git. A script wrote them "
                         "without newline=\"\\n\", or this clone is older than .gitattributes")


if __name__ == "__main__":
    unittest.main()
