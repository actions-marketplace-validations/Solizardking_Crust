"""Anchor IDL import: discriminators, layouts, skeleton emission, CLI."""
import json
import tempfile
import unittest
from pathlib import Path

from compiler.anchor_idl import (
    AnchorIdlError,
    account_discriminator,
    discriminator_u64,
    instruction_discriminator,
    load_idl,
    parse_idl,
)
from compiler.anchor_skeleton import emit_crust, write_skeleton
from compiler.parser import parse_source
from compiler.typecheck import check_module
from native.anchor_client import encode_instruction
import native.draft_amm_reference as ref

ROOT = Path(__file__).resolve().parents[1]
MODERN = ROOT / "fixtures/anchor/draft_amm.idl.json"
LEGACY = ROOT / "fixtures/anchor/draft_amm.legacy.idl.json"


class DiscriminatorTests(unittest.TestCase):
    def test_draft_amm_prefixes_match_the_replay_oracle(self):
        self.assertEqual(discriminator_u64("global:init"), ref.INIT)
        self.assertEqual(discriminator_u64("global:swap_x_for_y"), ref.SWAP_X_FOR_Y)
        self.assertEqual(discriminator_u64("global:swap_y_for_x"), ref.SWAP_Y_FOR_X)
        self.assertEqual(discriminator_u64("account:Pool"), ref.POOL_HEADER)
        self.assertEqual(instruction_discriminator("swapXForY"),
                         instruction_discriminator("swap_x_for_y"))


class ParseTests(unittest.TestCase):
    def test_modern_idl_round_trip(self):
        abi = load_idl(MODERN)
        self.assertEqual(abi.name, "anchor_amm")
        self.assertEqual(abi.spec, "0.1.0")
        names = [ix.rust_name for ix in abi.instructions]
        self.assertEqual(names, ["init", "swap_x_for_y", "swap_y_for_x"])
        self.assertEqual(int.from_bytes(abi.instructions[0].discriminator, "little"), ref.INIT)
        pool = abi.accounts[0]
        self.assertEqual(pool.name, "Pool")
        self.assertEqual(pool.size, 24)
        self.assertEqual(pool.fields[0].offset, 8)
        self.assertEqual(pool.fields[1].offset, 16)
        self.assertEqual([e.code for e in abi.errors], [6000, 6001, 6002])
        option_idl = {
            "name": "option_layout",
            "instructions": [{
                "name": "take",
                "accounts": [],
                "args": [
                    {"name": "maybe", "type": {"option": "u64"}},
                    {"name": "next", "type": "u64"},
                ],
            }],
        }
        option_abi = parse_idl(option_idl)
        self.assertIsNone(option_abi.instructions[0].data_size)
        self.assertTrue(option_abi.instructions[0].args[0]["variable"])
        for ix in abi.instructions:
            self.assertEqual(ix.data_size, 24)

    def _enum_then_u64(self, variants):
        return parse_idl({
            "name": "enum_layout",
            "instructions": [{
                "name": "place",
                "accounts": [],
                "args": [
                    {"name": "kind", "type": {"defined": "Kind"}},
                    {"name": "amount", "type": "u64"},
                ],
            }],
            "accounts": [{"name": "Order", "type": {"kind": "struct", "fields": [
                {"name": "kind", "type": {"defined": "Kind"}},
                {"name": "amount", "type": "u64"},
            ]}}],
            "types": [{"name": "Kind", "type": {"kind": "enum", "variants": variants}}],
        })

    def test_enum_with_unequal_payloads_has_no_fixed_layout(self):
        # Borsh writes only the chosen variant, so amount is at 9 after Market and 17 after Limit.
        abi = self._enum_then_u64([
            {"name": "Market"},
            {"name": "Limit", "fields": [{"name": "price", "type": "u64"}]},
        ])
        kind, amount = abi.instructions[0].args
        self.assertTrue(kind["variable"])
        self.assertIsNone(amount["offset"])
        self.assertIsNone(abi.instructions[0].data_size)
        self.assertIsNone(abi.accounts[0].fields[1].offset)
        self.assertIsNone(abi.accounts[0].size)

    def test_enum_with_equal_payloads_keeps_a_fixed_layout(self):
        for variants, size in (
            ([{"name": "Buy"}, {"name": "Sell"}], 1),
            ([{"name": "Fee", "fields": ["u64"]},
              {"name": "Price", "fields": [{"name": "value", "type": "u64"}]}], 9),
        ):
            with self.subTest(size=size):
                abi = self._enum_then_u64(variants)
                self.assertEqual(abi.instructions[0].args[0]["bytes"], size)
                self.assertEqual(abi.instructions[0].args[1]["offset"], 8 + size)
                self.assertEqual(abi.accounts[0].size, 8 + size + 8)

    def test_legacy_camel_case_recovers_the_same_tags(self):
        modern = load_idl(MODERN)
        legacy = load_idl(LEGACY)
        self.assertEqual(
            [ix.discriminator for ix in modern.instructions],
            [ix.discriminator for ix in legacy.instructions],
        )
        self.assertEqual(legacy.instructions[1].rust_name, "swap_x_for_y")
        self.assertEqual(legacy.accounts[0].size, 24)
        self.assertEqual(legacy.accounts[0].discriminator, account_discriminator("Pool"))

    def test_mismatched_discriminator_is_rejected(self):
        data = json.loads(MODERN.read_text(encoding="utf-8"))
        data["instructions"][0]["discriminator"] = [0] * 8
        with self.assertRaises(AnchorIdlError):
            parse_idl(data)

    def test_missing_instructions_fail_closed(self):
        with self.assertRaises(AnchorIdlError):
            parse_idl({"name": "empty", "instructions": []})


class SkeletonTests(unittest.TestCase):
    def test_generated_crust_typechecks(self):
        source = emit_crust(load_idl(MODERN))
        check_module(parse_source(source))
        self.assertIn(str(ref.INIT), source)
        self.assertIn(str(ref.POOL_HEADER), source)
        self.assertIn("fn err_Slippage()", source)
        self.assertIn("6000", source)

    def test_write_skeleton_emits_abi_and_harness(self):
        abi = load_idl(MODERN)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "skel"
            written = write_skeleton(abi, out)
            manifest = json.loads(written["abi"].read_text(encoding="utf-8"))
            self.assertEqual(manifest["schema"], "crust/anchor-abi/v1")
            self.assertEqual(manifest["instructions"][1]["discriminator"]["u64"],
                             ref.SWAP_X_FOR_Y)
            data = encode_instruction(manifest, "swap_x_for_y",
                                      {"amount_in": 10 ** 3, "min_out": 995})
            self.assertEqual(len(data), 24)
            self.assertEqual(int.from_bytes(data[:8], "little"), ref.SWAP_X_FOR_Y)
            self.assertTrue(written["replay"].is_file())
            import subprocess, sys
            encoded = subprocess.run(
                [sys.executable, str(written["replay"])],
                check=True, capture_output=True, text=True)
            self.assertIn("swap_x_for_y discriminator=2fcfdcdedcd02ef0", encoded.stdout)
            with self.assertRaises(AnchorIdlError):
                write_skeleton(abi, out)


class CliTests(unittest.TestCase):
    def test_idl_import_and_alias(self):
        from crustcli.main import main
        import contextlib
        import io

        def run(argv):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(argv)
            return code, out.getvalue(), err.getvalue()

        code, out, _ = run(["idl-import", str(MODERN), "--check"])
        self.assertEqual(code, 0)
        self.assertIn("ok", out)
        code, out, _ = run(["anchor-skeleton", str(LEGACY), "--json"])
        self.assertEqual(code, 0)
        manifest = json.loads(out)
        self.assertEqual(manifest["instructions"][2]["discriminator"]["u64"],
                         ref.SWAP_Y_FOR_X)
        with tempfile.TemporaryDirectory() as tmp:
            code, out, _ = run(["idl-import", str(MODERN), "--out-dir", tmp])
            self.assertEqual(code, 0)
            self.assertTrue((Path(tmp) / "anchor_amm.crust").is_file())
            self.assertTrue((Path(tmp) / "abi.json").is_file())
            code, _, err = run(["idl-import", str(MODERN), "--out-dir", tmp])
            self.assertEqual(code, 2)
            self.assertIn("refusing to overwrite", err)

    def test_bad_idl_is_exit_2(self):
        from crustcli.main import main
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text("{}", encoding="utf-8")
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                code = main(["idl-import", str(bad), "--check"])
            self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
