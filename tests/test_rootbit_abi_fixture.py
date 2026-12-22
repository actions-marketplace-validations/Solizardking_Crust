"""Pinned rootbit-abi-1 v1 vault fixture: IDL, clients, and vectors."""
from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from crustcli.main import main

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures" / "rootbit-abi-1" / "v1"
MANIFEST = FIXTURE / "manifest.rootbit-abi-1.json"
CLIENT_FILES = (
    "abi.json",
    "README.md",
    "rust/Cargo.toml",
    "rust/src/lib.rs",
    "rust/src/cpi.rs",
    "cpi/Cargo.toml",
    "cpi/src/lib.rs",
    "ts/client.ts",
    "ts/client.test.ts",
)


def run_cli(argv):
    import contextlib
    import io
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


def _cargo_available():
    try:
        subprocess.run(["cargo", "--version"], check=True, capture_output=True)
        return True
    except (OSError, subprocess.CalledProcessError):
        return False


class RootbitAbiV1FixtureTests(unittest.TestCase):
    def test_manifest_covers_flags_scalars_and_errors(self):
        raw = json.loads(MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual(raw["format"], "rootbit-abi-1")
        self.assertEqual(raw["program"], "vault")
        self.assertEqual(raw["instructionBytes"], 41)
        self.assertEqual(
            [(item["name"], item["type"], item["offset"]) for item in raw["inputs"]],
            [("amount", "u64", 0), ("bump", "u8", 8), ("owner", "pubkey", 9)],
        )
        self.assertEqual(
            [account["name"] for account in raw["accounts"]],
            ["authority", "delegate", "vault", "mint"],
        )
        flags = [
            (account["signer"], account["writable"]) for account in raw["accounts"]
        ]
        self.assertEqual(flags, [(True, True), (True, False), (False, True), (False, False)])
        self.assertEqual(
            [(err["code"], err["name"], err["msg"]) for err in raw["errors"]],
            [
                (1, "unauthorized", "authority did not sign"),
                (2, "insufficient_funds", "vault balance is below the requested amount"),
                (3, "invalid_amount", "amount must be non-zero"),
            ],
        )
        code, out, err = run_cli(["idl-import", str(MANIFEST), "--check"])
        self.assertEqual(code, 0, err)
        self.assertIn("rootbit-abi-1, 1 instructions, 4 accounts, 3 errors", out)

    def test_vectors_match_packed_inputs_and_anchor_discriminator(self):
        vectors = json.loads((FIXTURE / "expected-vectors.json").read_text(encoding="utf-8"))
        spec = vectors["instructions"][0]
        amount = spec["inputs"]["amount"]
        if isinstance(amount, str):
            amount = int(amount)
        bump = spec["inputs"]["bump"]
        owner = bytes(spec["inputs"]["owner"]["bytes"])
        wire = bytearray(41)
        wire[0:8] = amount.to_bytes(8, "little")
        wire[8] = bump
        wire[9:41] = owner
        self.assertEqual(bytes(spec["wire"]["bytes"]), bytes(wire))
        self.assertEqual(spec["wire"]["hex"], bytes(wire).hex())
        self.assertFalse(spec["wire"]["discriminator"]["onWire"])
        disc = hashlib.sha256(b"global:vault").digest()[:8]
        self.assertEqual(bytes(spec["wire"]["discriminator"]["bytes"]), disc)
        idl = json.loads((FIXTURE / "idl.anchor.json").read_text(encoding="utf-8"))
        self.assertEqual(bytes(idl["instructions"][0]["discriminator"]), disc)
        self.assertFalse(idl["rootbit"]["instructionDiscriminator"])
        self.assertNotEqual(bytes(wire[:8]), disc)

    def test_import_export_and_client_gen_match_committed_files(self):
        code, imported, err = run_cli(["idl-import", str(MANIFEST), "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(imported, (FIXTURE / "clients" / "abi.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            imported_path = Path(tmp) / "abi.json"
            imported_path.write_text(imported, encoding="utf-8")
            for fmt, name in (("anchor", "idl.anchor.json"), ("codama", "idl.codama.json")):
                for source in (MANIFEST, imported_path):
                    code, out, err = run_cli(["idl-export", str(source), "--format", fmt])
                    self.assertEqual(code, 0, err)
                    self.assertEqual(out, (FIXTURE / name).read_text(encoding="utf-8"))
            for label, source in (("manifest", MANIFEST), ("imported", imported_path)):
                out = Path(tmp) / label
                code, _, err = run_cli(["client-gen", str(source), "--out-dir", str(out)])
                self.assertEqual(code, 0, err)
                for rel in CLIENT_FILES:
                    self.assertEqual(
                        (out / rel).read_text(encoding="utf-8"),
                        (FIXTURE / "clients" / rel).read_text(encoding="utf-8"),
                        rel,
                    )
            code, _, err = run_cli(["idl-import", str(MANIFEST), "--out-dir", str(Path(tmp) / "skel")])
            self.assertEqual(code, 0, err)
            self.assertTrue((Path(tmp) / "skel" / "abi.json").is_file())
            self.assertFalse((Path(tmp) / "skel" / "vault.crust").exists())
        ts = (FIXTURE / "clients" / "ts" / "client.ts").read_text(encoding="utf-8")
        self.assertIn("writePubkey(data, 9, args.owner)", ts)

    def test_typescript_example_matches_vectors(self):
        for rel in (
            "fixtures/rootbit-abi-1/v1/examples/ts/check.ts",
            "fixtures/rootbit-abi-1/v1/clients/ts/client.test.ts",
        ):
            ran = subprocess.run(
                ["node", "--experimental-strip-types", rel],
                cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(ran.returncode, 0, ran.stderr + ran.stdout)

    @unittest.skipUnless(_cargo_available(), "cargo not installed")
    def test_rust_example_matches_vectors(self):
        manifest = FIXTURE / "examples" / "rust" / "Cargo.toml"
        tested = subprocess.run(
            ["cargo", "test", "--manifest-path", str(manifest)],
            cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(tested.returncode, 0, tested.stderr)
        ran = subprocess.run(
            ["cargo", "run", "--manifest-path", str(manifest), "--quiet"],
            cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertIn("rootbit-abi-1 v1 vault vectors match", ran.stdout)


if __name__ == "__main__":
    unittest.main()
