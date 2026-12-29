"""Ordinary fixed-array function-module conformance; no network or deployment."""
from pathlib import Path
import unittest
from compiler import interp
from compiler.codegen_py import generate_python
from compiler.parser import parse_source
from compiler.typecheck import check_module
from compiler.ir import lower_module
from compiler.errors import CompileError

SOURCE = Path(__file__).with_name('inert_record.crust').read_text()

class Arrays(unittest.TestCase):
    def test_ordinary(self):
        m = interp.load_module(SOURCE)
        env = {}
        exec(generate_python(m, {}), env)
        for i in range(256):
            record = (i, 2, 3)
            for fn, args, expect in [('label',(i,2,3),record),('field',(record,0),i),('first',(i,2,3),i),('identical',(record,record),True)]:
                self.assertEqual(interp.call(m, fn, *args), expect)
                self.assertEqual(env[fn](*args), expect)

    def test_scalar_string_does_not_enable_array_helpers(self):
        m = interp.load_module('fn s() -> str { "[u8;literal]" }')
        out = generate_python(m, {})
        self.assertNotIn('def __crust_bytes(', out)
        env = {}; exec(out, env)
        self.assertEqual(env['s'](), '[u8;literal]')

    def test_ordinary_full_lengths(self):
        for n in (1, 64):
            source = f'fn read(a: [u8; {n}], i: u64) -> u64 {{ a[i] }} fn same(a: [u8;{n}], b: [u8;{n}]) -> bool {{ a == b }}'
            m = interp.load_module(source); env = {}; exec(generate_python(m, {}), env)
            a = tuple(range(n)); b = tuple([255] * n)
            for i in range(n):
                self.assertEqual(interp.call(m, 'read', a, i), i)
                self.assertEqual(env['read'](a, i), i)
            self.assertFalse(interp.call(m, 'same', a, b))
            self.assertFalse(env['same'](a,b))

    def test_typed_ir(self):
        m = parse_source(SOURCE)
        ir = lower_module(m, check_module(m))
        self.assertEqual(ir['functions'][0]['returns'], '[u8;3]')
        self.assertEqual(ir['functions'][0]['body']['tail']['kind'], 'byte_array')
        self.assertEqual(ir['functions'][1]['body']['tail']['kind'], 'byte_index')

    def test_annotation_and_length(self):
        m = interp.load_module('fn f() -> [u8;2] { let a: [u8;2] = [1, 2]; a }')
        self.assertEqual(interp.call(m, 'f'), (1,2))
        with self.assertRaises(CompileError):
            interp.load_module('fn f() -> [u8;2] { [1] }')

if __name__ == '__main__':
    unittest.main()
