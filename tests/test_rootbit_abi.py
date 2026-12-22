"""rootbit-abi-1 adapter: Anchor/Codama export and client generation."""
from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from compiler.abi_manifest import load_manifest
from compiler.client_gen import write_clients
from compiler.idl_export import manifest_to_anchor_idl, manifest_to_codama
from compiler.rootbit_abi import looks_like_rootbit_abi, rootbit_abi_to_manifest
from crustcli.main import main

ROOT = Path(__file__).resolve().parents[1]
FINANCE = ROOT / "fixtures" / "rootbit" / "decisions.abi.json"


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


class RootbitAbiAdapterTests(unittest.TestCase):
    def test_finance_decisions_schema_converts(self):
        raw = json.loads(FINANCE.read_text(encoding="utf-8"))
        self.assertTrue(looks_like_rootbit_abi(raw))
        self.assertEqual(raw["program"], "decisions")
        self.assertEqual(raw["instructionBytes"], 80)
        self.assertEqual(raw["accounts"][0]["size"], 48)
        manifest = load_manifest(FINANCE)
        self.assertEqual(manifest["origin"], "rootbit-abi-1")
        self.assertEqual(manifest["program"], "decisions")
        self.assertFalse(manifest["wire"]["instructionDiscriminator"])
        ix = manifest["instructions"][0]
        self.assertEqual(ix["bytes"], 80)
        self.assertEqual([arg["name"] for arg in ix["args"]],
                         ["op", "a", "b", "c", "d", "e", "f", "g", "h", "i"])
        self.assertEqual(ix["args"][0]["offset"], 0)
        self.assertEqual(ix["accounts"][0]["isWritable"], True)
        self.assertEqual(ix["accounts"][0]["isSigner"], False)
        account = manifest["accounts"][0]
        self.assertEqual(account["bytes"], 48)
        self.assertEqual([field["name"] for field in account["fields"]],
                         ["status", "p", "q", "r", "s", "t"])
        self.assertEqual(account["fields"][1]["offset"], 8)

    def test_flag_forces_rootbit_format(self):
        manifest = load_manifest(FINANCE, abi_format="rootbit-abi-1")
        self.assertEqual(manifest["origin"], "rootbit-abi-1")

    def test_anchor_export_maps_inputs_and_account_fields(self):
        exported = manifest_to_anchor_idl(load_manifest(FINANCE))
        self.assertEqual(exported["metadata"]["name"], "decisions")
        self.assertEqual(exported["metadata"]["spec"], "0.1.0")
        self.assertEqual(exported["metadata"]["origin"], "rootbit-abi-1")
        self.assertFalse(exported["rootbit"]["instructionDiscriminator"])
        ix = exported["instructions"][0]
        self.assertEqual(ix["name"], "decisions")
        self.assertEqual(len(ix["discriminator"]), 8)
        self.assertEqual([arg["name"] for arg in ix["args"]],
                         ["op", "a", "b", "c", "d", "e", "f", "g", "h", "i"])
        self.assertEqual(ix["accounts"][0]["name"], "out")
        self.assertTrue(ix["accounts"][0]["writable"])
        self.assertFalse(ix["accounts"][0]["signer"])
        self.assertEqual(exported["accounts"][0]["name"], "out")
        fields = exported["types"][0]["type"]["fields"]
        self.assertEqual([field["name"] for field in fields],
                         ["status", "p", "q", "r", "s", "t"])
        self.assertEqual(fields[0]["type"], "u64")

    def test_codama_export_omits_anchor_discriminators(self):
        root = manifest_to_codama(load_manifest(FINANCE))
        self.assertEqual(root["kind"], "rootNode")
        self.assertEqual(root["standard"], "codama")
        program = root["program"]
        self.assertEqual(program["name"], "decisions")
        self.assertEqual(program["origin"], "rootbit")
        account = program["accounts"][0]
        self.assertEqual(account["name"], "out")
        self.assertEqual(account["discriminators"][0]["kind"], "sizeDiscriminatorNode")
        self.assertEqual(account["discriminators"][0]["size"], 48)
        names = [field["name"] for field in account["data"]["fields"]]
        self.assertEqual(names, ["status", "p", "q", "r", "s", "t"])
        ix = program["instructions"][0]
        self.assertEqual(ix["discriminators"][0]["size"], 80)
        arg_names = [arg["name"] for arg in ix["arguments"]]
        self.assertEqual(arg_names, ["op", "a", "b", "c", "d", "e", "f", "g", "h", "i"])
        self.assertTrue(ix["accounts"][0]["isWritable"])
        self.assertFalse(ix["accounts"][0]["isSigner"])

    def test_generated_clients_pack_native_rootbit_layout(self):
        manifest = load_manifest(FINANCE)
        with tempfile.TemporaryDirectory() as tmp:
            written = write_clients(manifest, Path(tmp) / "clients")
            rust = written["rust_lib"].read_text(encoding="utf-8")
            cpi = written["cpi_lib"].read_text(encoding="utf-8")
            ts = written["ts_client"].read_text(encoding="utf-8")
            self.assertIn("pack_decisions", rust)
            self.assertIn("#![no_std]", cpi)
            self.assertIn("DISCRIMINATOR_LEN: usize = 0", cpi)
            self.assertIn("DECISIONS_IX_LEN: usize = 80", cpi)
            self.assertNotIn("DISCRIMINATOR: [u8; 8]", cpi)
            self.assertIn("decisionsInstruction", ts)
            self.assertIn("writeU64(data, 0, args.op)", ts)
            self.assertIn("writeU64(data, 72, args.i)", ts)
            abi = json.loads(written["abi"].read_text(encoding="utf-8"))
            self.assertEqual(abi["origin"], "rootbit-abi-1")
            if _cargo_available():
                tested = subprocess.run(
                    ["cargo", "test"], cwd=written["rust_manifest"].parent,
                    capture_output=True, text=True)
                self.assertEqual(tested.returncode, 0, tested.stderr)
                checked = subprocess.run(
                    ["cargo", "check"], cwd=written["cpi_manifest"].parent,
                    capture_output=True, text=True)
                self.assertEqual(checked.returncode, 0, checked.stderr)
            node = subprocess.run(
                ["node", "--experimental-strip-types", str(written["ts_test"])],
                capture_output=True, text=True)
            self.assertEqual(node.returncode, 0, node.stderr + node.stdout)
            self.assertIn("client ok", node.stdout)

    def test_cli_export_and_client_gen_accept_rootbit_abi(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err = run_cli([
                "idl-export", str(FINANCE), "--format", "anchor",
            ])
            self.assertEqual(code, 0, err)
            exported = json.loads(out)
            self.assertEqual(exported["metadata"]["name"], "decisions")
            code, out, err = run_cli([
                "idl-export", str(FINANCE), "--format", "codama",
                "--abi-format", "rootbit-abi-1",
            ])
            self.assertEqual(code, 0, err)
            root = json.loads(out)
            self.assertEqual(root["kind"], "rootNode")
            clients = Path(tmp) / "out"
            code, _, err = run_cli([
                "client-gen", str(FINANCE), "--out-dir", str(clients),
            ])
            self.assertEqual(code, 0, err)
            self.assertTrue((clients / "ts" / "client.ts").is_file())

    def test_malformed_rootbit_abi_is_rejected(self):
        payload = json.loads(FINANCE.read_text(encoding="utf-8"))
        payload["accounts"][0]["fields"][0]["offset"] = 99
        with self.assertRaises(Exception):
            rootbit_abi_to_manifest(payload)


if __name__ == "__main__":
    unittest.main()
