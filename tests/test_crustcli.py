"""Tests for the crust client CLI (crustcli/): exit-code conventions
(0 ok, 2 invalid, 3 unverifiable/failed) and the honesty rule that a
receipt with open obligations is never summarized as verified."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crustcli.main import main
from prover.engine import find_lean
from compiler.sbpf_hello import compile_hello
from compiler.sbpf_token import compile_token
from compiler.sbpf_wide_expr import compile_wide_expr

ROOT = Path(__file__).resolve().parents[1]
SOLANA = ROOT / "chains" / "examples" / "solana_transfer.crust"
TOKEN_SRC = ROOT / "stdlib" / "token.crust"
DOT_SRC = ROOT / "native" / "examples" / "dot5.crust"
HELLO_SRC = ROOT / "native" / "examples" / "hello.crust"

FALSE_SPEC = """spec false_claim {
  chain solana;
  obligation impossible {
    statement: "∀ (a b : Nat), a * b = b * a";
  }
}
"""


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class CliTests(unittest.TestCase):
    def test_check_ok(self):
        code, out, _ = run_cli(["check", str(SOLANA)])
        self.assertEqual(code, 0)
        self.assertIn("ok", out)

    def test_check_existing_language_still_works(self):
        code, _, _ = run_cli(["check", str(ROOT / "unlock.crust")])
        self.assertEqual(code, 0)
        code, _, _ = run_cli(["check", str(ROOT / "stdlib" / "amounts.crust")])
        self.assertEqual(code, 0)

    def test_check_invalid_is_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.crust"
            bad.write_text("spec x {\n  chain dogecoin;\n}\n")
            code, _, _ = run_cli(["check", str(bad)])
            self.assertEqual(code, 2)

    def test_check_missing_file_is_3(self):
        code, _, _ = run_cli(["check", "/nonexistent/nope.crust"])
        self.assertEqual(code, 3)

    def test_compile_chain_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, _, _ = run_cli(["compile", str(SOLANA), "--chain",
                                  "solana", "--out-dir", tmp])
            self.assertEqual(code, 0)
            self.assertTrue((Path(tmp) / "solana_transfer.lean").is_file())
            manifest = json.loads(
                (Path(tmp) / "solana_transfer.obligations.json").read_text())
            self.assertEqual(manifest["schema"], "crust/obligations/v1")
            self.assertEqual(len(manifest["obligations"]), 5)


class CliGuidanceTests(unittest.TestCase):
    """A newcomer who runs the wrong thing is told what to run instead."""
    PROGRAM = ROOT / "examples" / "programs" / "agent_budget.crust"

    def test_no_command_shows_the_first_steps(self):
        code, out, err = run_cli([])
        self.assertEqual((code, err), (2, ""))
        self.assertIn("crust new solana-program", out)
        self.assertIn("crust program my_program.crust", out)
        self.assertNotIn("rootbit", out)

    def test_unknown_command_suggests_the_closest(self):
        code, _, err = run_cli(["porgram", "x.crust"])
        self.assertEqual(code, 2)
        self.assertIn("Did you mean: crust program?", err)
        code, _, err = run_cli(["zzzz"])
        self.assertEqual(code, 2)
        self.assertNotIn("Did you mean", err)

    def test_program_file_points_to_crust_program(self):
        for command in ("prove", "explain"):
            with self.subTest(command):
                code, _, err = run_cli([command, str(self.PROGRAM)])
                self.assertEqual(code, 2)
                self.assertIn("Try: crust program ", err)

    def test_spec_file_points_to_crust_prove(self):
        code, _, err = run_cli(["program", str(SOLANA)])
        self.assertEqual(code, 2)
        self.assertIn("Try: crust prove ", err)

    def test_no_hint_when_the_command_was_right(self):
        with tempfile.TemporaryDirectory() as tmp:
            for command, text in (("program", "program x"), ("prove", "spec x { chain solana; }"),
                                  ("explain", "spec x { chain solana; }")):
                with self.subTest(command):
                    bad = Path(tmp) / "bad.crust"
                    bad.write_text(text)
                    code, _, err = run_cli([command, str(bad)])
                    self.assertEqual(code, 2)
                    self.assertNotIn("hint:", err)

    def test_usage_line_stays_short(self):
        with self.assertRaises(SystemExit) as caught:
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                main(["compile", "x.crust"])
        self.assertEqual(caught.exception.code, 2)
        self.assertNotIn("rootbit-peep", err.getvalue())
        self.assertIn("compile requires --target or --chain", err.getvalue())


@unittest.skipUnless(find_lean(), "lean toolchain not available")
class CliProveVerifyTests(unittest.TestCase):
    def test_prove_and_verify_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            receipt_path = str(Path(tmp) / "receipt.json")
            code, out, _ = run_cli(["prove", str(SOLANA), "--out",
                                    receipt_path])
            self.assertEqual(code, 0)
            self.assertIn("VERIFIED: 5/5", out)
            code, out, _ = run_cli(["verify", receipt_path])
            self.assertEqual(code, 0, out)

    def test_prove_false_spec_is_3_and_never_verified(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "false.crust"
            path.write_text(FALSE_SPEC)
            code, out, _ = run_cli(["prove", str(path)])
            self.assertEqual(code, 3)
            self.assertIn("NOT VERIFIED", out)
            self.assertNotIn("VERIFIED: ", out.replace("NOT VERIFIED", ""))

    def test_verify_tampered_receipt_is_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            receipt_path = Path(tmp) / "receipt.json"
            code, _, _ = run_cli(["prove", str(SOLANA), "--out",
                                  str(receipt_path)])
            self.assertEqual(code, 0)
            receipt = json.loads(receipt_path.read_text())
            receipt["summary"]["proved"] = 99
            receipt_path.write_text(json.dumps(receipt))
            code, _, _ = run_cli(["verify", str(receipt_path)])
            self.assertEqual(code, 2)


class CliCuReportTests(unittest.TestCase):
    def _write(self, directory, name, blob):
        path = Path(directory) / name
        path.write_bytes(blob)
        return path

    def test_cu_report_token_human(self):
        with tempfile.TemporaryDirectory() as tmp:
            elf = self._write(tmp, "token.so", compile_token(TOKEN_SRC.read_text()))
            code, out, err = run_cli(["cu-report", str(elf)])
            self.assertEqual(code, 0, err)
            self.assertIn("cu-report", out)
            self.assertIn("880 B", out)
            self.assertIn("95 instructions", out)
            self.assertIn("95 (static)", out)

    def test_cu_report_json_determinism_and_asm(self):
        with tempfile.TemporaryDirectory() as tmp:
            elf = self._write(tmp, "hello.so", compile_hello(HELLO_SRC.read_text()))
            code1, out1, _ = run_cli(["cu-report", str(elf), "--json", "--asm"])
            code2, out2, _ = run_cli(["cu-report", str(elf), "--json", "--asm"])
            self.assertEqual(code1, 0)
            self.assertEqual(out1, out2)
            report = json.loads(out1)
            self.assertEqual(report["schema"], "crust/cu-report/v1")
            self.assertEqual(report["instruction_count"], 5)
            self.assertEqual(len(report["asm"]), 5)
            self.assertEqual(list(report), sorted(report))

    def test_cu_report_compare_dot_spill(self):
        with tempfile.TemporaryDirectory() as tmp:
            left = self._write(tmp, "dot.so", compile_wide_expr(DOT_SRC.read_text()))
            right = self._write(
                tmp, "dot-spill.so",
                compile_wide_expr(DOT_SRC.read_text(), spill_params=True))
            code, out, err = run_cli(
                ["cu-report", str(left), "--compare", str(right)])
            self.assertEqual(code, 0, err)
            self.assertIn("cu-report compare", out)
            self.assertIn("+20", out)
            code, out, _ = run_cli(
                ["cu-report", str(left), "--compare", str(right), "--json"])
            self.assertEqual(code, 0)
            cmp = json.loads(out)
            self.assertEqual(cmp["schema"], "crust/cu-report-compare/v1")
            self.assertEqual(cmp["delta"]["spills"], 20)
            self.assertEqual(cmp["delta"]["instruction_count"], 20)

    def test_cu_report_missing_file_is_3(self):
        code, _, err = run_cli(["cu-report", "/nonexistent/nope.so"])
        self.assertEqual(code, 3)
        self.assertIn("cannot read", err)

    def test_cu_report_invalid_elf_is_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.so"
            bad.write_bytes(b"not-elf")
            code, _, err = run_cli(["cu-report", str(bad)])
            self.assertEqual(code, 2)
            self.assertIn("ELF", err)


if __name__ == "__main__":
    unittest.main()
