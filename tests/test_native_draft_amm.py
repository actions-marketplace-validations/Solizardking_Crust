"""The sbpf-draft-amm target matches the 0tx replay spec in LiteSVM."""
import unittest

from compiler.sbpf_draft_amm import compile_draft_amm
from pathlib import Path
import native.draft_amm_reference as ref

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "native/examples/draft_amm.crust").read_text(encoding="utf-8")


class Reference(unittest.TestCase):
    def test_controls_match_reference(self):
        for label, acct, ix, expect, _reset in ref.control_cases():
            try:
                got = ("ok", ref.process(acct, ix))
            except ref.Reject as r:
                got = ("err", r.code)
            self.assertEqual(got, expect, label)


class Image(unittest.TestCase):
    def test_builds_sbpf_v3_elf(self):
        image = compile_draft_amm(SRC)
        self.assertEqual(image[:4], b"\x7fELF")
        self.assertEqual(image[48], 3)   # e_flags low byte == sBPF v3

    def test_rejects_wrong_source(self):
        from compiler.errors import CompileError
        with self.assertRaises(CompileError):
            compile_draft_amm("fn increment(value: u64) -> u64 { value + 1 }")


class Replay(unittest.TestCase):
    def test_litesvm_controls_and_100_swaps(self):
        try:
            import solders  # noqa: F401
        except ImportError:
            self.skipTest("solders not installed")
        from native.draft_amm_replay import run_replay
        receipt, failures = run_replay()
        self.assertEqual(failures, [], "; ".join(failures))
        self.assertTrue(receipt["all_pass"])
        self.assertEqual(receipt["controls_pass"], receipt["controls_total"])
        self.assertEqual(receipt["swaps_pass"], 100)
        self.assertGreater(receipt["swap_cu"]["mean"], 0)


if __name__ == "__main__":
    unittest.main()
