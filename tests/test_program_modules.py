"""``use std::...`` and ``use crate::...``: explicit imports, pinned by content hash."""
import hashlib
import tempfile
import unittest
from pathlib import Path

from compiler.errors import CompileError
from compiler.program import STDLIB_DIR, parse_program
from compiler.program_sbpf import compile_program

BODY = """
account Box { n: u64 }
instruction bump(b: mut Box, x: u64) { b.n = saturating_add(b.n, x); }
"""
IMPORTING = "program t;\nuse std::amounts::saturating_add;\n" + BODY


class Modules(unittest.TestCase):
    def test_import_pulls_the_named_function_and_what_it_calls(self):
        p = parse_program(IMPORTING)
        self.assertEqual(set(p.functions), {"saturating_add", "add_within"})   # not the whole module

    def test_braced_list_and_digest(self):
        p = parse_program("program t;\nuse std::amounts::{saturating_add, in_range};\n" + BODY)
        (imp,) = p.imports
        raw = (STDLIB_DIR / "amounts.crust").read_bytes()
        self.assertEqual(imp["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(imp["names"], ["in_range", "saturating_add"])

    def test_imported_program_builds_the_same_elf_as_the_inlined_one(self):
        amounts = (STDLIB_DIR / "amounts.crust").read_text()
        inlined = "program t;\n" + "\n".join(
            part for part in amounts.split("\n\n") if "fn add_within" in part or "fn saturating_add" in part) + BODY
        self.assertEqual(compile_program(IMPORTING).elf, compile_program(inlined).elf)

    def test_crate_modules(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "util").mkdir()
            (Path(d) / "util" / "m.crust").write_text("fn twice(x: u64) -> u64 { x * 2 }\nfn unused() -> u64 { 7 }\n")
            src = "program t;\nuse crate::util::m::twice;\naccount B { n: u64 }\ninstruction go(b: mut B, x: u64) { b.n = twice(x); }"
            p = parse_program(src, d)
            self.assertEqual(set(p.functions), {"twice"})
            with self.assertRaisesRegex(CompileError, "needs a base directory"):
                parse_program(src)

    def fails(self, src, pattern, base=None):
        with self.assertRaisesRegex(CompileError, pattern):
            parse_program(src, base)

    def test_refusals(self):
        self.fails("program t;\nuse std::amounts::nope;\n" + BODY, "no function 'nope'")
        self.fails("program t;\nuse std::nothing::x;\n" + BODY, "no module std::nothing")
        self.fails("program t;\nuse std::amounts::*;\n" + BODY, "by name")
        self.fails("program t;\nuse std::amounts;\n" + BODY, "write 'use")
        self.fails("program t;\nuse other::amounts::saturating_add;\n" + BODY, "start with 'std'")
        self.fails("program t;\nuse std::amounts::saturating_add;\nfn saturating_add(a: u64, b: u64) -> u64 { a }\n" + BODY,
                   "declared twice|already declared")

    def test_cycles_and_escapes_are_refused(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "a.crust").write_text("use crate::b::g;\nfn f() -> u64 { g() }\n")
            (Path(d) / "b.crust").write_text("use crate::a::f;\nfn g() -> u64 { f() }\n")
            self.fails("program t;\nuse crate::a::f;\naccount B { n: u64 }\ninstruction go(b: mut B) { b.n = f(); }",
                       "import each other", d)
            (Path(d) / "c.crust").write_text("account X { n: u64 }\n")
            self.fails("program t;\nuse crate::c::f;\n" + BODY, "only 'use' and 'fn'", d)


if __name__ == "__main__":
    unittest.main()
