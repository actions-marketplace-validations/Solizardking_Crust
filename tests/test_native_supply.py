from pathlib import Path
import subprocess, sys, unittest
from tempfile import TemporaryDirectory

from compiler.errors import CompileError
from compiler.sbpf_supply import compile_supply
from compiler.sbpf_token import compile_token

SRC = Path("stdlib/token_supply.crust")


class NativeSupply(unittest.TestCase):
    def test_profile_is_pinned(self):
        image = compile_supply(SRC.read_text())
        self.assertEqual(len(image), 1064)
        self.assertEqual(image, compile_supply("// note\n" + SRC.read_text()))
        with self.assertRaises(CompileError):
            compile_supply(SRC.read_text().replace("amount <= supply", "amount <= balance"))

    def test_transfer_baseline_untouched(self):
        self.assertEqual(len(compile_token(Path("stdlib/token.crust").read_text())), 880)

    def test_cli(self):
        with TemporaryDirectory() as d:
            out = Path(d) / "s.so"
            subprocess.run([sys.executable, "-m", "crustcli", "compile", str(SRC),
                            "--target", "sbpf-token-supply", "--out", str(out)],
                           check=True, capture_output=True)
            self.assertEqual(out.read_bytes(), compile_supply(SRC.read_text()))

    def test_replay(self):
        try:
            import solders  # noqa: F401
        except ImportError:
            self.skipTest("solders not installed")
        from native.supply_replay import replay
        r = replay(compile_supply(SRC.read_text()))
        cases = {c["case"]: c for c in r["cases"]}
        self.assertTrue(cases["mint-ok"]["accepted"] and cases["burn-ok"]["accepted"])
        fixed_rejects = [c for c in r["cases"][2:23] if c["accepted"]]
        self.assertEqual(fixed_rejects, [])


if __name__ == "__main__":
    unittest.main()
