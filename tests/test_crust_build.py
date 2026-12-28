"""Tests for the unified `crust build` sBPF entry point and target listing."""
import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from crustcli.main import main
from crustcli.sbpf_targets import SBPF_TARGET_NAMES, list_sbpf_targets

ROOT = Path(__file__).resolve().parents[1]
TOKEN = ROOT / "stdlib" / "token.crust"
HELLO = ROOT / "native" / "examples" / "hello.crust"
COUNTER = ROOT / "native" / "examples" / "counter.crust"


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 2
    return code, out.getvalue(), err.getvalue()


class BuildCliTests(unittest.TestCase):
    def test_list_targets_names_every_shape(self):
        code, out, _ = run_cli(["build", "--list-targets"])
        self.assertEqual(code, 0)
        self.assertEqual(len(SBPF_TARGET_NAMES), 15)
        self.assertEqual(len(set(SBPF_TARGET_NAMES)), 15)
        for name in SBPF_TARGET_NAMES:
            self.assertIn(name, out)
        self.assertIn("source shape", out)
        self.assertIn("fixed-lowering", out)
        self.assertIn("source-driven", out)
        self.assertIn("source-literal", out)

    def test_list_targets_json_matches_catalog(self):
        code, out, _ = run_cli(["build", "--list-targets", "--json"])
        self.assertEqual(code, 0)
        items = json.loads(out)
        self.assertEqual([item["name"] for item in items], list(SBPF_TARGET_NAMES))
        self.assertEqual(items, list_sbpf_targets())
        for item in items:
            self.assertTrue(item["source_shape"])
            self.assertTrue((ROOT / item["example_source"]).is_file())

    def test_build_family_kernel_matches_compile(self):
        with tempfile.TemporaryDirectory() as tmp:
            built = Path(tmp) / "token-build.so"
            compiled = Path(tmp) / "token-compile.so"
            code, out, _ = run_cli([
                "build", str(TOKEN), "--target", "sbpf", "--kernel", "token",
                "--out", str(built),
            ])
            self.assertEqual(code, 0, out)
            self.assertIn("sbpf-token", out)
            code, _, _ = run_cli([
                "compile", str(TOKEN), "--target", "sbpf-token", "--out", str(compiled),
            ])
            self.assertEqual(code, 0)
            self.assertEqual(built.read_bytes(), compiled.read_bytes())
            self.assertEqual(len(built.read_bytes()), 880)
            self.assertEqual(
                hashlib.sha256(built.read_bytes()).hexdigest(),
                "3dcd429c04de41885be6747ee3b79aa0c55a5a2dd14e0aae2d3753dea1f20793",
            )

    def test_build_specific_target_name_still_works(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "hello.so"
            code, out, _ = run_cli([
                "build", str(HELLO), "--target", "sbpf-hello", "--out", str(dest),
            ])
            self.assertEqual(code, 0, out)
            self.assertTrue(dest.read_bytes().startswith(b"\x7fELF"))

    def test_compile_sbpf_counter_remains_backwards_compatible(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "counter.so"
            code, out, _ = run_cli([
                "compile", str(COUNTER), "--target", "sbpf-counter", "--out", str(dest),
            ])
            self.assertEqual(code, 0, out)
            self.assertIn("experimental sBPF v3: sbpf-counter", out)

    def test_build_rejects_source_outside_the_accepted_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "bad.so"
            code, _, err = run_cli([
                "build", str(HELLO), "--target", "sbpf", "--kernel", "token",
                "--out", str(dest),
            ])
            self.assertEqual(code, 2)
            self.assertFalse(dest.exists())
            self.assertTrue(err)

    def test_build_family_without_kernel_is_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "token.so"
            code, _, err = run_cli([
                "build", str(TOKEN), "--target", "sbpf", "--out", str(dest),
            ])
            self.assertEqual(code, 2)
            self.assertIn("--kernel", err)

    def test_existing_subcommands_are_unchanged(self):
        code, out, _ = run_cli(["check", str(ROOT / "unlock.crust")])
        self.assertEqual(code, 0)
        self.assertIn("ok", out)
        code, out, _ = run_cli(["templates"])
        self.assertEqual(code, 0)
        self.assertEqual(len([line for line in out.splitlines() if line.strip()]), 17)


if __name__ == "__main__":
    unittest.main()
