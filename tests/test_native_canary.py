import itertools
from pathlib import Path
import struct
import unittest

from compiler.compact import compact_source
from compiler.errors import CompileError
from compiler.sbpf_canary import compile_sbpf

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "native/examples/checked_debit.crust").read_text(encoding="utf-8")


class NativeCanaryTests(unittest.TestCase):
    def test_reproducible_and_compaction_preserves_elf(self):
        image = compile_sbpf(SOURCE)
        self.assertEqual(len(image), 232)
        self.assertEqual(image[:4], b"\x7fELF")
        self.assertEqual(image, compile_sbpf(compact_source(SOURCE)))
        self.assertEqual(image, compile_sbpf(SOURCE))

    def test_ast_controls_operand_loads(self):
        images = set()
        signature = "balance: u64, amount: u64, expected: u64"
        for order in itertools.permutations(("balance", "amount", "expected")):
            new = ", ".join(f"{x}: u64" for x in order)
            image = compile_sbpf(SOURCE.replace(signature, new))
            offsets = [struct.unpack_from("<h", image, 120 + 8 * n + 2)[0]
                       for n in (4, 5, 6)]
            self.assertEqual(offsets, [16 + 8 * order.index(x)
                                       for x in ("balance", "amount", "expected")])
            images.add(image)
        self.assertEqual(len(images), 6)

    def test_refuses_semantically_different_programs(self):
        for old, new in [("amount == expected", "amount != expected"),
                         ("balance - amount", "amount - balance"),
                         ("< amount", "<= amount"),
                         ("{ false }", "{ true }")]:
            with self.subTest(new=new), self.assertRaises(CompileError):
                compile_sbpf(SOURCE.replace(old, new))
