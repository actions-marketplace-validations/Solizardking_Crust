"""Feature boundary tests and exact-byte correspondence for fictional labels."""
from pathlib import Path
import unittest

from compiler import ast_nodes as A
from compiler.errors import CompileError
from compiler.program import parse_program
from compiler.program_sbpf import compile_program
from verify.program import prove_program

SOURCE = Path(__file__).with_name("typed_label.crust").read_text()

class TypedInstruction(unittest.TestCase):
    def test_real_ast_and_exact_correspondence(self):
        build = compile_program(SOURCE)
        ins = build.program.instructions[0]
        self.assertIsInstance(ins.body[0].expr, A.ByteArray)
        self.assertEqual(ins.body[0].expr.typ, "[u8;2]")
        self.assertIsInstance(ins.body[1].expr, A.ByteIndex)
        self.assertEqual(ins.body[1].expr.typ, "u64")
        self.assertEqual(build.elf, compile_program(SOURCE).elf)
        receipt = prove_program(SOURCE, build)
        self.assertEqual(receipt["bytes"]["status"], "proved")
        self.assertEqual(receipt["status"], "proved")
        self.assertEqual(len(receipt["rules"]), 4)

    def test_explicit_subset(self):
        for source in (
            SOURCE.replace("bytes[index]", "[first, second][index]"),
            SOURCE.replace("let selected: u64 = bytes[index];", "let selected: u64 = if bytes == bytes { 1 } else { 0 };"),
            SOURCE.replace("let selected: u64 = bytes[index];", "let other: [u8;2] = bytes; let selected: u64 = other[index];"),
            SOURCE.replace("instruction initialize", "fast instruction initialize"),
            SOURCE.replace("bytes[index]", "bytes[2]"),
            SOURCE.replace("[first, second]", "[256, second]"),
        ):
            with self.subTest(source=source):
                with self.assertRaises(CompileError):
                    compile_program(source)
        with self.assertRaises(CompileError):
            compile_program(SOURCE, optimize=True)

    def test_array_lengths(self):
        for size in (1, 64):
            items = ", ".join(str(i) for i in range(size))
            source = f"program p; account Label {{ selected: u64, }} instruction set(label: new Label, index: u64) {{ let bytes: [u8;{size}] = [{items}]; label.selected = bytes[index]; }}"
            build = compile_program(source)
            self.assertEqual(build.program.instructions[0].body[0].expr.typ, f"[u8;{size}]")
            self.assertEqual(build.elf, compile_program(source).elf)

if __name__ == "__main__":
    unittest.main()
