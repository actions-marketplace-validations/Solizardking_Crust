"""Compiler-exported rootbit-abi-1 v2 vault fixture."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.test_rootbit_abi_fixture import CLIENT_FILES, _cargo_available, run_cli

ROOT = Path(__file__).resolve().parents[1]
V1 = ROOT / "fixtures" / "rootbit-abi-1" / "v1"
V2 = ROOT / "fixtures" / "rootbit-abi-1" / "v2"
MANIFEST = V2 / "manifest.rootbit-abi-1.json"
ERRORS = {"unauthorized": 16, "insufficient_funds": 17, "invalid_amount": 18}


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


class RootbitAbiV2FixtureTests(unittest.TestCase):
    def test_error_map_keeps_codes(self):
        self.assertEqual(load(MANIFEST)["errors"], ERRORS)
        for path in (V2 / "clients" / "abi.json", V2 / "idl.anchor.json"):
            self.assertEqual({e["name"]: e["code"] for e in load(path)["errors"]}, ERRORS)

    def test_wire_and_metas_equal_v1(self):
        one, two = (load(p / "expected-vectors.json") for p in (V1, V2))
        self.assertEqual(one["programId"], two["programId"])
        self.assertEqual(one["instructions"], two["instructions"])

    def test_generated_files_match(self):
        for fmt in ("anchor", "codama"):
            code, out, err = run_cli(["idl-export", str(MANIFEST), "--format", fmt])
            self.assertEqual(code, 0, err)
            self.assertEqual(out, (V2 / f"idl.{fmt}.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "clients"
            code, _, err = run_cli(["client-gen", str(MANIFEST), "--out-dir", str(out)])
            self.assertEqual(code, 0, err)
            for rel in CLIENT_FILES:
                self.assertEqual((out / rel).read_text(encoding="utf-8"),
                                 (V2 / "clients" / rel).read_text(encoding="utf-8"), rel)

    @unittest.skipUnless(os.environ.get("ROOTBIT"), "ROOTBIT checkout not set")
    def test_source_exports_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "abi.json"
            subprocess.run(
                [sys.executable, str(Path(os.environ["ROOTBIT"]) / "rootbit.py"),
                 str(V2 / "vault.root"), "--emit", "idl", "-o", str(out)],
                check=True, capture_output=True)
            self.assertEqual(out.read_bytes(), MANIFEST.read_bytes())

    def test_typescript_clients(self):
        for rel in ("examples/ts/check.ts", "clients/ts/client.test.ts"):
            ran = subprocess.run(["node", "--experimental-strip-types", str(V2 / rel)],
                                 cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(ran.returncode, 0, ran.stderr + ran.stdout)

    @unittest.skipUnless(_cargo_available(), "cargo not installed")
    def test_rust_clients(self):
        ran = subprocess.run(
            ["cargo", "test", "--manifest-path", str(V2 / "examples/rust/Cargo.toml")],
            cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(ran.returncode, 0, ran.stderr + ran.stdout)


if __name__ == "__main__":
    unittest.main()
