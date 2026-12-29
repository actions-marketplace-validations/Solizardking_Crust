import unittest
from crustcli.effects import summarize
from compiler.errors import CompileError
from tests.test_crustcli import run_cli
from pathlib import Path
from tempfile import TemporaryDirectory


class EffectsPreview(unittest.TestCase):
    def test_transitive(self):
        r = summarize("fn a(x: u64) -> u64 { b(x) } fn b(x: u64) -> u64 { x + 1 }")
        self.assertEqual(r["functions"]["a"]["effects"], ["checked-arithmetic"])
        self.assertEqual(r["functions"]["b"]["effects"], ["checked-arithmetic"])
        self.assertFalse(r["formal_proof"])

    def test_empty(self):
        r = summarize("fn identity(x: u64) -> u64 { x }")
        self.assertEqual(r["functions"]["identity"]["effects"], [])

    def test_recursion(self):
        r = summarize("fn a(x: u64) -> u64 { b(x) } fn b(x: u64) -> u64 { a(x) }")
        for data in r["functions"].values():
            self.assertEqual(data["effects"], ["recursive-call"])

    def test_branch(self):
        r = summarize("fn a(x: bool) -> u64 { if x { 1 } else { 2 + 3 } }")
        self.assertEqual(r["functions"]["a"]["effects"], ["checked-arithmetic"])

    def test_invalid_types(self):
        with self.assertRaises(CompileError):
            summarize("fn a(x: bool) -> u64 { x }")

    def test_array_outside_scalar_scope(self):
        for source in ("fn first(a: [u8;2], i: u64) -> u64 { a[i] }",
                       "fn make(x: u64) -> [u8;1] { [x] }",
                       "fn first(x: u64) -> u64 { let a: [u8;1] = [x]; a[0] }"):
            with self.subTest(source=source):
                with self.assertRaisesRegex(CompileError, "does not support fixed byte arrays"):
                    summarize(source)

    def test_budget(self):
        with TemporaryDirectory() as temp:
            p = Path(temp) / "test.crust"
            p.write_text("fn a(x: u64) -> u64 { x + 1 }")
            self.assertEqual(run_cli(["effects", str(p), "--allow"])[0], 2)
            self.assertEqual(run_cli(["effects", str(p), "--allow", "checked-arithmetic"])[0], 0)
            self.assertEqual(run_cli(["effects", str(p)])[0], 0)

if __name__ == "__main__":
    unittest.main()
