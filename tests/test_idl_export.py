"""Anchor IDL and Codama export from crust/anchor-abi/v1, plus round-trip."""
import json
import tempfile
import unittest
from pathlib import Path

from compiler.abi_manifest import load_manifest
from compiler.anchor_idl import load_idl, parse_idl
from compiler.idl_export import manifest_to_anchor_idl, manifest_to_codama
from native.anchor_client import encode_instruction
import native.draft_amm_reference as ref
from native.schedule_b_reference import schedule_b_idl

ROOT = Path(__file__).resolve().parents[1]
MODERN = ROOT / "fixtures/anchor/draft_amm.idl.json"
SCHEDULE = ROOT / "fixtures/anchor/schedule_b.idl.json"


class ExportTests(unittest.TestCase):
    def test_draft_amm_anchor_export_matches_client_abi(self):
        manifest = load_idl(MODERN).to_manifest()
        exported = manifest_to_anchor_idl(manifest)
        self.assertEqual(exported["metadata"]["spec"], "0.1.0")
        self.assertEqual(exported["address"], "FCuEXpfr8X3b4RukatCvYejbzgVGbKxFzwvV3rkRfAXy")
        names = [ix["name"] for ix in exported["instructions"]]
        self.assertEqual(names, ["init", "swap_x_for_y", "swap_y_for_x"])
        self.assertEqual(exported["instructions"][1]["discriminator"],
                         list(bytes.fromhex("2fcfdcdedcd02ef0")))
        self.assertEqual([e["code"] for e in exported["errors"]], [6000, 6001, 6002])
        self.assertEqual(exported["accounts"][0]["name"], "Pool")
        self.assertEqual(exported["types"][0]["type"]["fields"][0]["name"], "reserve_x")
        data = encode_instruction(parse_idl(exported).to_manifest(), "swap_x_for_y",
                                  {"amount_in": 10 ** 3, "min_out": 995})
        self.assertEqual(len(data), 24)
        self.assertEqual(int.from_bytes(data[:8], "little"), ref.SWAP_X_FOR_Y)

    def test_exported_idl_reimports_cleanly(self):
        original = load_idl(MODERN)
        exported = manifest_to_anchor_idl(original.to_manifest())
        again = parse_idl(exported)
        self.assertEqual(
            [ix.discriminator for ix in original.instructions],
            [ix.discriminator for ix in again.instructions],
        )
        self.assertEqual(again.accounts[0].size, 24)
        self.assertEqual([e.code for e in again.errors], [6000, 6001, 6002])
        self.assertEqual(again.instructions[0].data_size, 24)

    def test_codama_root_preserves_discriminators_and_errors(self):
        root = manifest_to_codama(load_idl(MODERN).to_manifest())
        self.assertEqual(root["kind"], "rootNode")
        self.assertEqual(root["standard"], "codama")
        program = root["program"]
        self.assertEqual(program["kind"], "programNode")
        self.assertEqual(program["name"], "anchorAmm")
        swap = next(ix for ix in program["instructions"] if ix["name"] == "swapXForY")
        disc = swap["arguments"][0]
        self.assertEqual(disc["name"], "discriminator")
        self.assertEqual(disc["defaultValue"]["data"], "2fcfdcdedcd02ef0")
        self.assertEqual(program["accounts"][0]["name"], "pool")
        self.assertEqual([e["code"] for e in program["errors"]], [6000, 6001, 6002])

    def test_schedule_b_export_round_trip(self):
        manifest = parse_idl(schedule_b_idl()).to_manifest()
        exported = manifest_to_anchor_idl(manifest)
        again = parse_idl(exported)
        self.assertEqual(again.instructions[0].rust_name, "quote_fees")
        self.assertEqual(again.accounts[0].size, 32)
        self.assertEqual([f.name for f in again.accounts[0].fields],
                         ["total", "creator", "protocol"])
        root = manifest_to_codama(manifest)
        self.assertEqual(root["program"]["instructions"][0]["name"], "quoteFees")


class CliExportTests(unittest.TestCase):
    def test_idl_export_cli_round_trip(self):
        from crustcli.main import main
        import contextlib
        import io

        def run(argv):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(argv)
            return code, out.getvalue(), err.getvalue()

        with tempfile.TemporaryDirectory() as tmp:
            abi = Path(tmp) / "abi.json"
            code, out, _ = run(["idl-import", str(MODERN), "--json"])
            self.assertEqual(code, 0)
            abi.write_text(out, encoding="utf-8")
            exported = Path(tmp) / "exported.idl.json"
            code, _, err = run(["idl-export", str(abi), "--format", "anchor",
                                "--out", str(exported)])
            self.assertEqual(code, 0, err)
            code, out, _ = run(["idl-import", str(exported), "--check"])
            self.assertEqual(code, 0)
            self.assertIn("ok", out)
            code, out, _ = run(["idl-export", str(SCHEDULE), "--format", "codama"])
            self.assertEqual(code, 0)
            root = json.loads(out)
            self.assertEqual(root["kind"], "rootNode")
            loaded = load_manifest(abi)
            self.assertEqual(loaded["schema"], "crust/anchor-abi/v1")


if __name__ == "__main__":
    unittest.main()
