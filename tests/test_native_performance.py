import unittest
from pathlib import Path

from compiler.compact import compact_source
from compiler.errors import CompileError
from compiler.sbpf_counter import compile_counter
from compiler.sbpf_hello import compile_hello


class NativePerformance(unittest.TestCase):
    def test_reproducible_compaction(self):
        for name, emit, size in (("hello", compile_hello, 232),
                                 ("counter", compile_counter, 272)):
            with self.subTest(name=name):
                source = Path(f"native/examples/{name}.crust").read_text()
                image = emit(source)
                self.assertEqual(len(image), size)
                self.assertEqual(image, emit(compact_source(source)))

    def test_non_supported_forms_rejected(self):
        for emit, source in [(compile_hello, 'fn hello() -> str { "" }'),
                             (compile_hello, 'fn hello() -> str { "é" }'),
                             (compile_hello, 'fn hello() -> u64 { 1 }'),
                             (compile_counter, 'fn increment(x: u64) -> u64 { x + 2 }'),
                             (compile_counter, 'fn increment(x: u64) -> u64 { 1 }')]:
            with self.subTest(source=source), self.assertRaises(CompileError):
                emit(source)

    def test_hello_literal_controls_data(self):
        a = compile_hello('fn hello() -> str { "left" }')
        b = compile_hello('fn hello() -> str { "rght" }')
        self.assertEqual(a[176:180], b"left")
        self.assertEqual(b[176:180], b"rght")
        self.assertEqual(a[184:], b[184:])
