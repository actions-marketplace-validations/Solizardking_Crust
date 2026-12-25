"""Artifact verification: ABI layouts, receipts, CLI, and Action mode."""
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]

try:
    import z3
except ImportError:  # pragma: no cover
    z3 = None

try:
    from solders.litesvm import LiteSVM  # noqa: F401
    SOLDERS = True
except ImportError:  # pragma: no cover
    SOLDERS = False


def compile_counter():
    from compiler.sbpf_counter import compile_counter as emit
    return emit((ROOT / "native" / "examples" / "counter.crust").read_text(encoding="utf-8"))


def compile_canary():
    from compiler.sbpf_canary import compile_sbpf
    return compile_sbpf((ROOT / "native" / "examples" / "checked_debit.crust").read_text(encoding="utf-8"))


def compile_hello():
    from compiler.sbpf_hello import compile_hello as emit
    return emit((ROOT / "native" / "examples" / "hello.crust").read_text(encoding="utf-8"))


class AbiLayoutTests(unittest.TestCase):
    @unittest.skipUnless(z3, "needs z3-solver")
    def test_finance_layout_matches_the_hardcoded_offsets(self):
        from verify.abi import INPUT, finance_layout, serialize_input
        from verify.sbpf import IX, OUT, template
        layout = finance_layout()
        offs = layout.offsets()
        self.assertEqual(offs["account_data"], [OUT])
        self.assertEqual(offs["instruction_len"], IX)
        acct = list(range(6))
        ix = list(range(10, 20))
        serialized = serialize_input(layout, [acct], ix)
        classic = template(ix[0], ix[1:], acct)
        for addr, value in classic.items():
            self.assertEqual(serialized[addr], value, hex(addr))
        self.assertEqual(INPUT + OUT, 0x4_0000_0000 + 96)

    def test_concrete_words_accept_short_discriminators(self):
        from dataclasses import replace
        from verify.abi import _instruction_bytes, counter_layout
        layout = counter_layout()
        for size in (1, 4, 8):
            disc = bytes(range(0xA1, 0xA1 + size))
            ix = replace(layout.instruction, length=16, discriminator_hex=disc.hex(),
                         opcode_value=None, opcode_offset=None)
            words = [0x1122334455667788, 42]
            raw = b"".join(w.to_bytes(8, "little") for w in words)
            got = _instruction_bytes(ix, words, None)
            self.assertEqual(b"".join(w.to_bytes(8, "little") for w in got), disc + raw[size:])
            self.assertEqual(_instruction_bytes(ix, None, None)[1], 0)

    @unittest.skipUnless(SOLDERS and z3, "needs solders and z3-solver")
    def test_model_sees_the_balance_installed_in_the_vm(self):
        from verify import artifact
        from verify.abi import counter_layout
        layout, image = counter_layout(), compile_counter()
        cases = artifact.default_vectors(layout)[:1]
        cases[0]["accounts"][0]["lamports"] = 0
        seen = []
        real = artifact._model_case
        with mock.patch.object(artifact, "_model_case",
                            lambda i, l, c: seen.append(c["accounts"][0]["lamports"]) or real(i, l, c)):
            artifact.replay_cases(image, layout, cases)
        self.assertGreater(seen[0], 0)
        self.assertEqual(cases[0]["accounts"][0]["lamports"], 0)

    def test_zero_account_layout_places_instruction_after_the_count(self):
        from verify.abi import checked_debit_layout
        offs = checked_debit_layout().offsets()
        self.assertEqual(offs["instruction_len"], 8)
        self.assertEqual(offs["instruction_data"], 16)

    def test_counter_layout_uses_an_eight_byte_account(self):
        from verify.abi import counter_layout
        layout = counter_layout()
        self.assertEqual(layout.accounts[0].data_len, 8)
        self.assertTrue(layout.accounts[0].signer)
        self.assertEqual(layout.offsets()["account_data"], [96])

    def test_elf_text_finds_hello_after_the_rodata_segment(self):
        from verify.abi import elf_text
        image = compile_hello()
        text, offset, entry_pc = elf_text(image)
        self.assertGreater(offset, 120)
        self.assertEqual(len(text) % 8, 0)
        self.assertEqual(entry_pc, 0)
        finance = __import__("compiler.sbpf_finance_full", fromlist=["full_image"]).full_image()
        text, offset, entry_pc = elf_text(finance)
        self.assertEqual(offset, 120)
        self.assertEqual(text, finance[120:])
        self.assertEqual(entry_pc, 0)

    def test_custom_json_layout_loads(self):
        from verify.abi import load_layout
        layout = load_layout(ROOT / "verify" / "profiles" / "counter.abi.json")
        self.assertEqual(layout.name, "counter")
        self.assertEqual(layout.instruction.length, 0)


@unittest.skipUnless(z3, "needs z3-solver")
class ModelLayoutTests(unittest.TestCase):
    def test_counter_model_increments_and_rejects_wrap(self):
        from verify.abi import counter_layout
        from verify.sbpf import execute_layout
        image = compile_counter()
        layout = counter_layout()
        ok, post = execute_layout(image, layout, b"", [[41]])
        self.assertTrue(ok)
        self.assertEqual(post, ((42,),))
        ok, post = execute_layout(image, layout, b"", [[(1 << 64) - 1]])
        self.assertFalse(ok)
        self.assertEqual(post, (((1 << 64) - 1,),))

    def test_checked_debit_model_matches_the_predicate(self):
        from verify.abi import checked_debit_layout
        from verify.sbpf import execute_layout
        image = compile_canary()
        layout = checked_debit_layout()
        ok, post = execute_layout(image, layout, [100, 30, 70], [])
        self.assertTrue(ok)
        self.assertEqual(post, ())
        ok, _ = execute_layout(image, layout, [100, 101, 0], [])
        self.assertFalse(ok)


class SpecFileTests(unittest.TestCase):
    """A specification file means what it says, whatever it is named."""

    def load(self, document):
        from verify.profiles import load_spec
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "spec.json"
            path.write_text(json.dumps(document), encoding="utf-8")
            return load_spec(str(path))

    def test_bare_name_selects_the_builtin(self):
        from verify.profiles import counter_spec
        self.assertIs(self.load({"schema": "crust/artifact-spec/v1", "name": "counter"}), counter_spec)

    def test_predicates_under_a_builtin_name_are_kept(self):
        from verify.profiles import BUILTIN_SPECS
        for name in (*BUILTIN_SPECS, "finance"):
            with self.subTest(name=name):
                spec = self.load({"schema": "crust/artifact-spec/v1", "name": name, "accept": False})
                self.assertEqual(spec.__qualname__, "spec_from_dict.<locals>.spec")

    def test_a_misspelled_predicate_is_refused(self):
        from verify.abi import AbiError
        with self.assertRaises(AbiError):
            self.load({"schema": "crust/artifact-spec/v1", "name": "counter", "acept": False})

    @unittest.skipUnless(z3, "needs z3-solver")
    def test_reject_all_named_counter_is_not_proved(self):
        from verify.abi import counter_layout
        from verify.sbpf import prove_layout
        spec = self.load({"schema": "crust/artifact-spec/v1", "name": "counter", "accept": False})
        result = prove_layout(compile_counter(), counter_layout(), spec, timeout_ms=30_000)
        self.assertEqual(result["status"], "counterexample", result)


class ReceiptSpecificationNameTests(unittest.TestCase):
    """A receipt says whether its specification was built in or filed in.

    A predicate document may call itself ``counter``; without provenance
    its receipt field is indistinguishable from the built-in rule's.
    """

    def write_spec(self, tmp, document):
        path = Path(tmp) / "spec.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        return str(path)

    def test_builtin_name_is_prefixed(self):
        from verify.profiles import resolve_profile
        _layout, _fn, name = resolve_profile("counter")
        self.assertEqual(name, "builtin:counter")

    def test_finance_name_is_prefixed(self):
        from verify.profiles import resolve_profile
        _layout, _fn, name = resolve_profile("finance")
        self.assertTrue(name.startswith("builtin:finance-opcode-"), name)

    def test_bare_name_document_still_selects_the_builtin(self):
        from verify.profiles import resolve_profile
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_spec(tmp, {"schema": "crust/artifact-spec/v1", "name": "counter"})
            _layout, _fn, name = resolve_profile("counter", spec=path)
        self.assertEqual(name, "builtin:counter")

    def test_file_predicates_under_a_builtin_name_are_marked_file(self):
        from verify.profiles import resolve_profile
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_spec(tmp, {"schema": "crust/artifact-spec/v1",
                                         "name": "counter", "accept": False})
            _layout, _fn, name = resolve_profile("counter", spec=path)
        self.assertEqual(name, "file:counter")

    def test_the_collision_pair_produces_distinct_receipts(self):
        from verify.artifact import verify_artifact
        with tempfile.TemporaryDirectory() as tmp:
            elf = Path(tmp) / "counter.so"
            elf.write_bytes(compile_counter())
            filed = self.write_spec(tmp, {"schema": "crust/artifact-spec/v1",
                                          "name": "counter", "accept": False})
            builtin_receipt = verify_artifact(elf, "counter", replay=False, timeout_ms=30_000)
            filed_receipt = verify_artifact(elf, "counter", spec=filed,
                                            replay=False, timeout_ms=30_000)
        self.assertEqual(builtin_receipt["specification"], "builtin:counter")
        self.assertEqual(filed_receipt["specification"], "file:counter")
        if z3:
            # The names differ because the rules differ: the built-in
            # proves the counter, the filed-in reject-all does not.
            self.assertEqual(builtin_receipt["symbolic"]["status"], "proved")
            self.assertEqual(filed_receipt["symbolic"]["status"], "counterexample")


@unittest.skipUnless(z3, "needs z3-solver")
class SymbolicArtifactTests(unittest.TestCase):
    def test_counter_is_proved_for_every_u64(self):
        from verify.abi import counter_layout
        from verify.profiles import counter_spec
        from verify.sbpf import prove_layout
        result = prove_layout(compile_counter(), counter_layout(), counter_spec, timeout_ms=30_000)
        self.assertEqual(result["status"], "proved", result)

    def test_checked_debit_is_proved_for_every_input(self):
        from verify.abi import checked_debit_layout
        from verify.profiles import checked_debit_spec
        from verify.sbpf import prove_layout
        result = prove_layout(compile_canary(), checked_debit_layout(), checked_debit_spec,
                              timeout_ms=30_000)
        self.assertEqual(result["status"], "proved", result)

    def test_finance_block_capacity_still_proves_through_the_layout_api(self):
        from compiler.sbpf_finance_full import full_image
        from verify.abi import finance_layout
        from verify.profiles import finance_spec_for
        from verify.sbpf import prove, prove_layout
        from verify.finance_spec import spec_for
        image = full_image()
        classic = prove(image, 14, spec_for(14), timeout_ms=30_000)
        layout = prove_layout(image, finance_layout(14), finance_spec_for(14),
                              timeout_ms=30_000, opcode=14)
        self.assertEqual(classic["status"], "proved")
        self.assertEqual(layout["status"], "proved")

    def test_one_edit_yields_a_replayable_counterexample(self):
        from verify.abi import counter_layout, elf_text
        from verify.profiles import counter_spec
        from verify.sbpf import execute_layout, prove_layout
        image = bytearray(compile_counter())
        text, offset, _entry_pc = elf_text(image)
        # Last successful path stores the incremented word; flip ADD to SUB.
        site = None
        for pc in range(len(text) // 8):
            if text[8 * pc] == 0x07:
                site = pc
        self.assertIsNotNone(site)
        image[offset + 8 * site] = 0x1f
        result = prove_layout(bytes(image), counter_layout(), counter_spec, timeout_ms=30_000)
        self.assertEqual(result["status"], "counterexample", result)
        cex = result["counterexample"]
        pre = cex["accounts"][0]
        ok, post = execute_layout(bytes(image), counter_layout(), b"", [pre])
        honest_ok, honest_post = execute_layout(compile_counter(), counter_layout(), b"", [pre])
        self.assertNotEqual((ok, post), (honest_ok, honest_post))

    def test_json_predicate_proves_the_counter(self):
        from verify.artifact import verify_artifact
        with tempfile.TemporaryDirectory() as tmp:
            elf = Path(tmp) / "counter.so"
            elf.write_bytes(compile_counter())
            receipt = verify_artifact(
                elf, ROOT / "verify" / "profiles" / "counter.abi.json",
                spec=None, timeout_ms=30_000)
        self.assertEqual(receipt["symbolic"]["status"], "proved", receipt["symbolic"])
        self.assertTrue(receipt["bytecode_verified"])
        self.assertFalse(receipt["on_chain_verified"])


class ReceiptTests(unittest.TestCase):
    def test_receipt_is_deterministic_and_records_the_digest(self):
        from verify.artifact import receipt_bytes, verify_artifact
        image = compile_counter()
        with tempfile.TemporaryDirectory() as tmp:
            elf = Path(tmp) / "counter.so"
            elf.write_bytes(image)
            first = verify_artifact(elf, "counter", timeout_ms=5_000, symbolic=bool(z3))
            second = verify_artifact(elf, "counter", timeout_ms=5_000, symbolic=bool(z3))
        self.assertEqual(receipt_bytes(first), receipt_bytes(second))
        self.assertEqual(first["elf_sha256"], hashlib.sha256(image).hexdigest())
        self.assertEqual(first["schema"], "crust/verify-artifact/v1")
        self.assertIn("not_modelled", first["scope"])
        self.assertFalse(first["on_chain_verified"])
        if first["symbolic"]["status"] != "proved":
            self.assertFalse(first["bytecode_verified"])

    def test_missing_z3_is_unknown_never_proved(self):
        from verify import artifact
        with tempfile.TemporaryDirectory() as tmp:
            elf = Path(tmp) / "counter.so"
            elf.write_bytes(compile_counter())
            with mock.patch.object(artifact, "_z3_available", return_value=(False, "missing")):
                receipt = artifact.verify_artifact(elf, "counter", replay=False)
        self.assertEqual(receipt["symbolic"]["status"], "unknown")
        self.assertIn("z3-solver", receipt["symbolic"]["reason"])
        self.assertFalse(receipt["bytecode_verified"])

    def test_missing_solders_is_unavailable(self):
        from verify import artifact
        with tempfile.TemporaryDirectory() as tmp:
            elf = Path(tmp) / "counter.so"
            elf.write_bytes(compile_counter())
            with mock.patch.object(artifact, "_litesvm_available",
                                   return_value=(False, "missing")):
                receipt = artifact.verify_artifact(elf, "counter", symbolic=False)
        self.assertEqual(receipt["replay"]["status"], "unavailable")
        self.assertIn("LiteSVM", receipt["replay"]["reason"])

    def test_hello_symbolic_status_does_not_overclaim(self):
        from verify.artifact import verify_artifact
        with tempfile.TemporaryDirectory() as tmp:
            elf = Path(tmp) / "hello.so"
            elf.write_bytes(compile_hello())
            receipt = verify_artifact(elf, "hello", replay=False, timeout_ms=5_000)
        self.assertEqual(receipt["symbolic"]["status"], "unknown")
        self.assertFalse(receipt["bytecode_verified"])
        self.assertTrue(receipt["symbolic"].get("reason"))


@unittest.skipUnless(SOLDERS, "needs solders")
class ReplayTests(unittest.TestCase):
    def test_counter_vectors_replay_in_litesvm(self):
        from verify.artifact import verify_artifact
        with tempfile.TemporaryDirectory() as tmp:
            elf = Path(tmp) / "counter.so"
            elf.write_bytes(compile_counter())
            vectors = Path(tmp) / "vectors.json"
            start, after = 3, 4
            wrap = (1 << 64) - 1
            vectors.write_text(json.dumps({
                "schema": "crust/replay-vectors/v1",
                "cases": [
                    {
                        "name": "increment",
                        "instruction_hex": "",
                        "accounts": [{"data_hex": start.to_bytes(8, "little").hex()}],
                        "expect": {"ok": True, "accounts": [
                            {"data_hex": after.to_bytes(8, "little").hex()}
                        ]},
                    },
                    {
                        "name": "max-rejects",
                        "instruction_hex": "",
                        "accounts": [{"data_hex": wrap.to_bytes(8, "little").hex()}],
                        "expect": {"ok": False},
                    },
                ],
            }), encoding="utf-8")
            receipt = verify_artifact(elf, "counter", vectors=vectors, symbolic=False)
        self.assertEqual(receipt["replay"]["status"], "passed", receipt["replay"])
        self.assertEqual(len(receipt["replay"]["cases"]), 2)

    def test_hello_replays_even_though_the_model_cannot_prove_it(self):
        from verify.artifact import verify_artifact
        with tempfile.TemporaryDirectory() as tmp:
            elf = Path(tmp) / "hello.so"
            elf.write_bytes(compile_hello())
            receipt = verify_artifact(elf, "hello", symbolic=False)
        self.assertEqual(receipt["replay"]["status"], "passed", receipt["replay"])


class CliAndActionTests(unittest.TestCase):
    def test_cli_verify_artifact_writes_json(self):
        from crustcli.main import main
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as tmp:
            elf = Path(tmp) / "counter.so"
            elf.write_bytes(compile_counter())
            out_path = Path(tmp) / "receipt.json"
            stdout, stderr = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = main(["verify-artifact", str(elf), "--abi", "counter",
                             "--out", str(out_path), "--json"])
            self.assertEqual(code, 0, stderr.getvalue())
            receipt = json.loads(out_path.read_text(encoding="utf-8"))
            self.assertEqual(receipt["elf_sha256"], hashlib.sha256(elf.read_bytes()).hexdigest())
            self.assertEqual(json.loads(stdout.getvalue())["schema"], receipt["schema"])

    def test_cli_rejects_a_missing_abi(self):
        from crustcli.main import main
        with self.assertRaises(SystemExit) as caught:
            main(["verify-artifact", "x.so"])
        self.assertEqual(caught.exception.code, 2)

    def test_action_verify_artifact_mode(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "action_check", ROOT / "scripts" / "action_check.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        action_main = module.main
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            elf = workspace / "counter.so"
            elf.write_bytes(compile_counter())
            output = workspace / "github_output"
            output.write_text("", encoding="utf-8")
            env = {
                "CRUST_ACTION_MODE": "verify-artifact",
                "CRUST_ACTION_ARTIFACT": "counter.so",
                "CRUST_ACTION_ABI": "counter",
                "GITHUB_WORKSPACE": str(workspace),
                "GITHUB_OUTPUT": str(output),
                "RUNNER_TEMP": str(workspace),
            }
            with mock.patch.dict(os.environ, env, clear=False):
                rc = action_main()
            self.assertEqual(rc, 0)
            text = output.read_text(encoding="utf-8")
            self.assertIn("fidelity=artifact-", text)
            self.assertIn("receipt=", text)
            receipt = json.loads((workspace / "crust-verify-artifact.json").read_text())
            self.assertEqual(receipt["schema"], "crust/verify-artifact/v1")

    def test_action_check_mode_still_requires_a_crust_spec(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "action_check", ROOT / "scripts" / "action_check.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        action_main = module.main
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "github_output"
            output.write_text("", encoding="utf-8")
            env = {
                "CRUST_ACTION_MODE": "check",
                "CRUST_ACTION_SPEC": "",
                "GITHUB_WORKSPACE": tmp,
                "GITHUB_OUTPUT": str(output),
                "RUNNER_TEMP": tmp,
            }
            with mock.patch.dict(os.environ, env, clear=False):
                with self.assertRaises(ValueError):
                    action_main()


if __name__ == "__main__":
    unittest.main()
