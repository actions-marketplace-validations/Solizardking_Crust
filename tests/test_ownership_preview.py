import unittest
from crustcli.ownership import check
from compiler.errors import CompileError


class OwnershipPreview(unittest.TestCase):
    def test_move(self):
        r = check("{ own a; move a as b; use b; }")
        self.assertIn("implicit-drop", [e["action"] for e in r["regions"]])
        self.assertFalse(r["formal_proof"])

    def test_nested_shared_borrows(self):
        r = check("{ own a; borrow a as x { use x; borrow a as y { use y; } } use a; }")
        self.assertEqual(sum(e["action"]=="end-loan" for e in r["regions"]),2)

    def test_mutable_borrow_ends(self):
        r = check("{ own a; borrow mut a as x { use x; } move a as b; drop b; }")
        self.assertEqual(sum(e["action"]=="drop" for e in r["regions"]),1)

    def test_inner_scope_cleanup(self):
        r = check("{ scope { own a; } own a; }")
        self.assertEqual(sum(e["action"]=="implicit-drop" for e in r["regions"]),2)

    def test_syntax(self):
        with self.assertRaises(CompileError):
            check("{ nonsense; }")

    def test_missing_close(self):
        with self.assertRaises(CompileError):
            check("{ own a;")

    def test_repeat_determinism(self):
        text="{ own a; borrow a as b { use b; } }"
        self.assertEqual(check(text),check(text))

    def test_diagnostics_point_at_the_source(self):
        cases = {
            "{\n  own a;\n  drop a;\n  use a;\n}": (4, 7),
            "{\n own a; // note\n borrow mut a as r {\n   borrow a as q { }\n }\n}": (4, 11),
            "{ own a; move a as\n a; }": (2, 2),
            "{ fly a; }": (1, 3),
            "{ own a b; }": (1, 9),
            "{\n own $; }": (2, 6),
            "{ own a": (1, 8),
            "{ own a; } x": (1, 12),
        }
        for source, where in cases.items():
            with self.subTest(source=source), self.assertRaises(CompileError) as caught:
                check(source)
            self.assertEqual((caught.exception.line, caught.exception.col), where)
