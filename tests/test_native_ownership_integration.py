"""Regression checks for the opt-in translator, outside the Lean model."""
import unittest

from compiler.errors import CompileError
from crustcli.resource_native import translate


class NativeOwnershipIntegration(unittest.TestCase):
    def test_read_after_move(self):
        with self.assertRaisesRegex(CompileError, "expected available owner"):
            translate("""fn f(x: u64) -> u64 {
                let a = own_u64(x);
                let b = move_u64(a);
                read_u64(a)
            }""")

    def test_move_on_only_one_branch(self):
        with self.assertRaisesRegex(CompileError, "availability differs"):
            translate("""fn f(flag: bool) -> u64 {
                let a = own_u64(1);
                if flag { let b = move_u64(a); read_u64(b) }
                else { read_u64(a) }
            }""")

    def test_move_on_both_branches_consumes_outer_owner(self):
        source = """fn f(flag: bool) -> u64 {
            let a = own_u64(1);
            let result = if flag { let b = move_u64(a); read_u64(b) }
                         else { let c = move_u64(a); read_u64(c) };
            result
        }"""
        self.assertIn("pub fn crust_resource", translate(source))
        with self.assertRaisesRegex(CompileError, "expected available owner"):
            translate(source.replace("result\n", "read_u64(a)\n"))
