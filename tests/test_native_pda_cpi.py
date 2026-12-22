import importlib.util
import unittest
from pathlib import Path

from compiler.errors import CompileError
from compiler.sbpf_pda_cpi import compile_pda_cpi
from native.pda_cpi_replay import run

SOURCE = Path("native/examples/pda_cpi.crust").read_text(encoding="utf-8")


class NativePdaCpiTests(unittest.TestCase):
    def test_reproducible_and_source_controls_seed(self):
        image = compile_pda_cpi(SOURCE)
        self.assertEqual(image, compile_pda_cpi(SOURCE + "\n// comment\n"))
        self.assertNotEqual(image, compile_pda_cpi(SOURCE.replace("crust-cpi", "alternate")))
        self.assertEqual(image[:4], b"\x7fELF")

    def test_unsupported_shape_and_seed_reject(self):
        for text in ('fn pda_seed() -> str { "" }',
                     'fn pda_seed() -> str { "' + "a" * 33 + '" }',
                     'fn pda_seed() -> str { "' + "é" * 17 + '" }',
                     'fn pda_seed() -> str { let s = "a"; s }',
                     'fn other() -> str { "a" }'):
            with self.subTest(text=text), self.assertRaises(CompileError):
                compile_pda_cpi(text)

    @unittest.skipUnless(importlib.util.find_spec("solders"), "install native replay extra")
    def test_runtime_including_nontrivial_bump(self):
        from solders.pubkey import Pubkey
        key = Pubkey.from_bytes(b"P" * 32)
        seed = next(s for i in range(32) if Pubkey.find_program_address(
            [s := f"alt-{i}".encode()], key)[1] < 255)
        text = SOURCE.replace("crust-cpi", seed.decode())
        report = run(compile_pda_cpi(text), seed)
        self.assertLess(report["bump"], 255)
        self.assertEqual(len(report["cases"]), 10)
        self.assertEqual(sum(c["accepted"] for c in report["cases"]), 1)
