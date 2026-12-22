"""Regressions for rewrites and lowerings that changed a program's result."""
import struct
import unittest

from compiler.anchor_idl import AnchorIdlError
from compiler.errors import CompileError
from compiler.rootbit_bridge import emit_wide_expr
from compiler.rootbit_parse import parse_rootbit
from compiler.sbpf_finance_wide import elf
from compiler.sbpf_peep import optimize_elf
from compiler.sbpf_schedule_b import compile_schedule_b
from crust_c.errors import CError
from crust_c.frontend import lower_text
from crust_c.semantics import Undefined, evaluate

try:
    import solders  # noqa: F401
    SOLDERS = True
except ImportError:
    SOLDERS = False

EXIT = struct.pack("<BBhi", 0x95, 0, 0, 0)


def insn(op, dst=0, src=0, off=0, imm=0):
    return struct.pack("<BBhi", op, dst | (src << 4), off, imm)


class Peephole(unittest.TestCase):
    def unchanged(self, *code):
        image = elf(b"".join(code) + EXIT)
        self.assertEqual(optimize_elf(image)[0], image)

    def test_32_bit_identity_clears_the_upper_half(self):
        self.unchanged(insn(0x18, 0, imm=1), insn(0, imm=1), insn(0x04, 0))

    def test_narrow_store_truncates(self):
        self.unchanged(insn(0xB7, 0, imm=256), insn(0x73, 10, 0, -8), insn(0x71, 0, 10, -8))

    def test_overlapping_and_immediate_stores_invalidate(self):
        head = [insn(0x7B, 10, 1, -8), insn(0x79, 2, 10, -8)]
        for store in (insn(0x73, 10, 3, -7), insn(0x7A, 10, 0, -8, 5), insn(0x7B, 4, 3, 0)):
            new, _ = optimize_elf(elf(b"".join([*head, store, insn(0x79, 0, 10, -8)]) + EXIT))
            self.assertIn(insn(0x79, 0, 10, -8), new)

    def test_call_invalidates_registers_and_memory(self):
        code = [insn(0x7B, 10, 1, -8), insn(0x79, 2, 10, -8), insn(0x85, 0, 1, 0, 2),
                insn(0x79, 2, 10, -8), EXIT, insn(0xB7, 2, imm=9)]
        new, _ = optimize_elf(elf(b"".join(code) + EXIT))
        self.assertIn(insn(0x79, 2, 10, -8), new)

    def test_load_into_its_own_base(self):
        self.unchanged(insn(0x79, 2, 2, 8), insn(0x79, 2, 2, 8))

    @unittest.skipUnless(SOLDERS, "solders not installed")
    def test_fuzz(self):
        from native.peep_fuzz import fuzz
        result = fuzz(300, seed=5)
        self.assertEqual(result["mismatches"], 0)
        self.assertGreater(result["removed_instructions"], 0)


class Lowerings(unittest.TestCase):
    def test_schedule_b_checks_every_argument(self):
        with open("native/examples/schedule_b.crust", encoding="utf-8") as handle:
            source = handle.read()
        compile_schedule_b(source)
        for old, new in [("creator(g) }", "creator(0) }"), ("total(g) -", "total(7) -"),
                         ("muldiv(g, 100", "muldiv(U64_MAX, 100")]:
            self.assertIn(old, source)
            with self.assertRaises(CompileError):
                compile_schedule_b(source.replace(old, new))

    def rootbit(self, body):
        return emit_wide_expr(parse_rootbit(
            "program t\ninput x:u64 y:u64\naccount out mut owned value:u64\n" + body + "\naccept\n"))

    def test_rootbit_keeps_an_unused_trapping_binding(self):
        self.assertIn("x / 0", self.rootbit("let unused = x / 0\nout.value = x"))

    def test_rootbit_inlines_a_binding_used_once(self):
        self.assertNotIn("let", self.rootbit("let a = x + y\nout.value = a - y"))

    def test_rootbit_shares_a_binding_used_twice(self):
        text = self.rootbit("let a = x + y\nout.value = a * a")
        self.assertEqual(text.count("x + y"), 1, text)

    def test_rootbit_names_that_look_generated(self):
        from compiler.interp import call, load_module
        for first, second in (("longname", "let0_"), ("let1_", "let0_"), ("let0_", "let1_")):
            text = self.rootbit(f"let {first} = x + 1\nlet {second} = y + 1\n"
                                f"out.value = {first} + {second}")
            self.assertEqual(call(load_module(text), "t", 10, 20), 32, text)

    def test_idl_export_refuses_enums(self):
        import json
        from compiler.anchor_idl import parse_idl
        from compiler.idl_export import manifest_to_anchor_idl, manifest_to_codama
        with open("fixtures/anchor/draft_amm.idl.json", encoding="utf-8") as handle:
            idl = json.load(handle)
        idl.setdefault("types", []).append(
            {"name": "Mode", "type": {"kind": "enum", "variants": [{"name": "A"}, {"name": "B"}]}})
        manifest = parse_idl(idl).to_manifest()
        for export in (manifest_to_anchor_idl, manifest_to_codama):
            with self.assertRaisesRegex(AnchorIdlError, "enum type 'Mode'"):
                export(manifest)


class Promotion(unittest.TestCase):
    def run_c(self, source, **args):
        return evaluate(lower_text("#include <stdint.h>\n" + source + "\n"), "f", args)

    def test_narrow_arithmetic_promotes_to_int(self):
        self.assertEqual(self.run_c(
            "uint64_t f(uint8_t a, uint8_t b) { return a + b; }", a=200, b=100), 300)
        self.assertEqual(self.run_c(
            "int64_t f(uint8_t a, uint8_t b) { return a - b; }", a=1, b=2), -1)
        self.assertEqual(self.run_c("int32_t f(uint8_t a) { return a << 4u; }", a=255), 4080)
        self.assertEqual(self.run_c("int32_t f(uint8_t a, uint16_t b) { return a & b; }",
                                    a=0xF0, b=0x1FF), 0xF0)

    def test_promoted_overflow_and_negative_shift_are_undefined(self):
        with self.assertRaises(Undefined):
            self.run_c("int64_t f(uint16_t a) { return a * a; }", a=65535)
        with self.assertRaises(Undefined):
            self.run_c("int32_t f(int32_t a) { return a << 1u; }", a=-1)

    def test_complement_of_a_narrow_value_is_refused(self):
        with self.assertRaises(CError):
            lower_text("#include <stdint.h>\nint32_t f(uint8_t a) { return ~a; }\n")


if __name__ == "__main__":
    unittest.main()
