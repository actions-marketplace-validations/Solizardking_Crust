"""A proof counts only if the kernel accepts it, whatever the file prints or sets."""
import tempfile
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from prover.engine import find_lean, prove_spec
from prover.lean_audit import audit

LEAN = find_lean()
FALSE_BY_SORRY = "theorem t : False := sorryAx _ true\n"

FORGERIES = {
    "sorry": ("theorem t : False := by sorry", "sorryAx"),
    "printed claim": (FALSE_BY_SORRY + "#eval IO.println \"'t' does not depend on any axioms\"", "sorryAx"),
    "redefined #print": ("import Lean\nmacro \"#print\" \"axioms\" ident : command => `(#eval 1)\n"
                         + FALSE_BY_SORRY, "sorryAx"),
    "early exit": (FALSE_BY_SORRY + "#eval (IO.Process.exit 0 : IO Unit)", "replay"),
    "own axiom": ("axiom a : False\ntheorem t : False := a", "rests on a"),
    "native_decide": ("theorem t : 10 ^ 3 = 1000 := by native_decide", "native_decide"),
    "kernel skipped": ("import Lean\nset_option debug.skipKernelTC true in\nrun_elab Lean.addDecl (.thmDecl "
                       "{name := `t, levelParams := [], type := .const ``False [], "
                       "value := .const ``True.intro []})", "replay"),
    "not a theorem": ("def t : Nat := 1", "not a theorem"),
    "missing": ("theorem u : True := trivial", "no such declaration"),
}


@unittest.skipUnless(LEAN, "needs Lean")
class LeanAudit(unittest.TestCase):
    def test_honest_proofs(self):
        r = audit(LEAN, "theorem t (a b : Prop) (h : a ↔ b) : a = b := propext h", ["t"])
        self.assertTrue(r.accepted, r.reason)
        self.assertEqual(r.theorems["t"]["axioms"], ["propext"])
        self.assertIn("Prop", r.theorems["t"]["statement"])

    def test_forgeries(self):
        for name, (source, reason) in FORGERIES.items():
            with self.subTest(name):
                r = audit(LEAN, source, ["t"])
                self.assertFalse(r.accepted)
                self.assertIn(reason, r.reason)

    def test_without_names_every_theorem_counts(self):
        r = audit(LEAN, "theorem a : True := trivial\nprivate theorem b : 1 = 1 := rfl")
        self.assertTrue(r.accepted, r.reason)
        self.assertEqual(sorted(n.split(".")[-1] for n in r.theorems), ["a", "b"])
        for source, reason in (("theorem a : True := trivial\ntheorem b : False := by sorry", "sorryAx"),
                               ("theorem a : True := trivial\nprivate theorem b : False := by sorry", "sorryAx"),
                               ("theorem a : True := trivial\naxiom unused : False", "not a theorem"),
                               ("def a := 1", "declares no theorem")):
            with self.subTest(source):
                r = audit(LEAN, source)
                self.assertFalse(r.accepted)
                self.assertIn(reason, r.reason)

    def test_imports_are_checked_too(self):
        r = audit(LEAN, "import Base\ntheorem t : 1 = 1 := base", imports=[("Base", "theorem base : 1 = 1 := rfl")])
        self.assertTrue(r.accepted, r.reason)
        r = audit(LEAN, "import Base\ntheorem t : False := base", imports=[("Base", "axiom base : False")])
        self.assertIn("rests on base", r.reason)
        forged = FORGERIES["kernel skipped"][0].replace("`t", "`base")
        r = audit(LEAN, "import Base\ntheorem t : False := base", imports=[("Base", forged)])
        self.assertIn("replay", r.reason)

    def test_an_imported_theorem_is_not_the_files_own(self):
        r = audit(LEAN, "theorem u : True := trivial", ["Nat.add_comm"])
        self.assertIn("not a theorem of this file", r.reason)


@unittest.skipUnless(LEAN, "needs Lean")
class CrustProve(unittest.TestCase):
    SPEC = ('spec evil {\n  chain solana;\n  fn f(a: bool) -> bool { a }\n  obligation falsehood {\n'
            '    statement: "False";\n    proof: "%s";\n  }\n}\n')

    def test_false_is_never_verified(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "evil.crust"
            for proof in ("by sorry", "sorryAx _ true"):
                path.write_text(self.SPEC % proof)
                receipt = prove_spec(path)
                self.assertFalse(receipt["summary"]["verified"], proof)
                self.assertIn("sorryAx", receipt["obligations"][0]["reason"])


if __name__ == "__main__":
    unittest.main()
