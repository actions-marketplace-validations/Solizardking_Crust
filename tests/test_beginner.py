"""The beginner starter: a tiny piggy bank that proves, and a one-line break the checker catches."""
import re
import subprocess
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

from studio.programs import programs

ROOT = Path(__file__).resolve().parents[1]
PIGGY = (ROOT / "examples/programs/piggy_bank.crust").read_text(encoding="utf-8")
CHECK = "    require piggy.saved + amount <= piggy.cap;\n"


class BeginnerProgramTest(unittest.TestCase):
    def test_the_starter_is_tiny_and_in_the_guide(self):
        self.assertLessEqual(len(PIGGY.splitlines()), 18)
        self.assertEqual(PIGGY.count("require "), 1)
        self.assertIn(CHECK, PIGGY)
        guide = (ROOT / "docs/beginners-guide.md").read_text(encoding="utf-8")
        self.assertIn(PIGGY.strip(), guide)                     # the guide explains the real file, not a copy that drifted
        self.assertIn("studio.crust.trade/#beginner", guide)

    def test_studio_offers_the_starter_and_beginner_mode(self):
        starter = next(p for p in programs() if p["id"] == "piggy_bank")
        self.assertEqual((starter["source"], starter["breaks"]), (PIGGY, CHECK))
        page = (ROOT / "studio/index.html").read_text(encoding="utf-8")
        script = (ROOT / "studio/studio.js").read_text(encoding="utf-8")
        self.assertIn("New to Crust? Start here (1 click)", page)
        for text in ("Break the rule", "Fix it back", "Show full Studio", "docs/beginners-guide.md"):
            self.assertIn(text, page)
        self.assertIn('location.hash.slice(1) === "beginner"', script)
        self.assertIn('get("beginner") === "1"', script)
        self.assertIn("beginner-mode", (ROOT / "studio/studio.css").read_text(encoding="utf-8"))

    @unittest.skipUnless(find_spec("z3"), "needs z3-solver")
    def test_the_starter_proves_every_rule(self):
        from compiler.program_sbpf import compile_program
        from verify.program import prove_program
        receipt = prove_program(PIGGY, compile_program(PIGGY))
        self.assertEqual(receipt["status"], "proved")
        self.assertEqual([r["status"] for r in receipt["rules"]], ["proved", "proved"])
        self.assertEqual(receipt["bytes"]["status"], "proved")

    @unittest.skipUnless(find_spec("z3"), "needs z3-solver")
    def test_removing_the_one_check_is_caught_with_a_counterexample(self):
        from compiler.program_sbpf import compile_program
        from verify.program import prove_program
        broken = PIGGY.replace(CHECK, "", 1)
        receipt = prove_program(broken, compile_program(broken))
        self.assertEqual(receipt["status"], "not proved")
        bad = [r for r in receipt["rules"] if r["status"] != "proved"]
        self.assertEqual([(r["instruction"], r["status"]) for r in bad], [("save", "broken")])
        self.assertEqual(bad[0]["example"]["values"], {"amount": 1})
        self.assertEqual(bad[0]["example"]["after"]["piggy.saved"], 1)

    @unittest.skipUnless(find_spec("z3"), "needs z3-solver")
    def test_the_command_line_agrees(self):
        import tempfile
        with tempfile.TemporaryDirectory() as out:
            ok = subprocess.run([sys.executable, str(ROOT / "crust"), "program", "examples/programs/piggy_bank.crust",
                                 "--out-dir", out], cwd=ROOT, capture_output=True, text=True, timeout=120)
            self.assertEqual(ok.returncode, 0, ok.stderr)
            self.assertIn("piggy_bank: PROVED. 2 of 2 rules", ok.stdout)
            self.assertTrue((Path(out) / "piggy_bank.so").exists())
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "piggy_bank.crust"
            path.write_text(PIGGY.replace(CHECK, "", 1), encoding="utf-8")
            bad = subprocess.run([sys.executable, str(ROOT / "crust"), "program", str(path), "--out-dir", tmp + "/build"],
                                 cwd=ROOT, capture_output=True, text=True, timeout=120)
            self.assertNotEqual(bad.returncode, 0)
            self.assertRegex(bad.stdout, r"BROKEN\s+save: always saved <= cap")
            self.assertIn("amount = 1", bad.stdout)
            self.assertFalse((Path(tmp) / "build" / "piggy_bank.so").exists())


if __name__ == "__main__":
    unittest.main()
