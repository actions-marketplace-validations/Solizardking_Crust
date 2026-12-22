"""Schedule B fee kernel: source shape, oracle, ELF replay, ABI export."""
import unittest
from pathlib import Path

from compiler.anchor_idl import parse_idl
from compiler.errors import CompileError
from compiler.idl_export import manifest_to_anchor_idl
from compiler.sbpf_schedule_b import compile_schedule_b
from compiler.interp import call, load_module
import native.schedule_b_reference as ref

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "native/examples/schedule_b.crust").read_text(encoding="utf-8")


class FormulaTests(unittest.TestCase):
    def test_schedule_b_matches_curve_v2_floors(self):
        self.assertEqual(ref.fees(0), (0, 0, 0))
        self.assertEqual(ref.fees(99), (0, 0, 0))
        self.assertEqual(ref.fees(100), (1, 0, 1))
        self.assertEqual(ref.fees(200), (2, 1, 1))
        self.assertEqual(ref.fees(10_000), (100, 50, 50))
        total, creator, protocol = ref.fees((1 << 64) - 1)
        self.assertEqual(protocol, total - creator)
        self.assertEqual(total, (((1 << 64) - 1) * 100) // 10_000)

    def test_interpreter_matches_oracle(self):
        module = load_module(SRC)
        for gross in (0, 1, 199, 200, 10_000, 1_000_000):
            self.assertEqual(call(module, "total", gross), ref.fees(gross)[0])
            self.assertEqual(call(module, "creator", gross), ref.fees(gross)[1])
            self.assertEqual(call(module, "protocol", gross), ref.fees(gross)[2])


class ImageTests(unittest.TestCase):
    def test_builds_sbpf_v3_elf(self):
        image = compile_schedule_b(SRC)
        self.assertEqual(image[:4], b"\x7fELF")
        self.assertEqual(image[48], 3)

    def test_rejects_wrong_source(self):
        with self.assertRaises(CompileError):
            compile_schedule_b("fn increment(value: u64) -> u64 { value + 1 }")

    def test_exported_idl_account_is_32_bytes(self):
        exported = manifest_to_anchor_idl(parse_idl(ref.schedule_b_idl()).to_manifest())
        again = parse_idl(exported)
        self.assertEqual(again.accounts[0].size, 32)
        self.assertEqual(again.errors[0].code, 6000)


class ReplayTests(unittest.TestCase):
    def test_litesvm_matches_oracle(self):
        try:
            import solders  # noqa: F401
        except ImportError:
            self.skipTest("solders not installed")
        from native.schedule_b_replay import run_replay
        receipt, failures = run_replay()
        self.assertEqual(failures, [])
        self.assertTrue(receipt["all_pass"])
        self.assertTrue(receipt["unknown_discriminator_rejected"])
        self.assertGreaterEqual(receipt["accepted_cu"]["count"], 19)


if __name__ == "__main__":
    unittest.main()
