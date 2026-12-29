"""Standalone raw ABI, bitwise operators, and generic standalone lowering."""
import struct
import unittest

from compiler import interp
from compiler.errors import CompileError
from compiler.program import idl, is_program, parse_program
from compiler.program_sbpf import compile_program
from verify.exact import Machine, Path, W
from verify.program import Bytes, prove_program


def standalone_words(args, result=0):
    """Valid raw standalone input: one signer/writable account, matching owner, packed u64 args."""
    n_args = len(args)
    ix_len_at = 8 + 88 + 8 + 10240 + 8
    ix = ix_len_at + 8
    program_id = ix + 8 * n_args
    words = {0: 1, 8: 0x000101FF, 88: 8, 96: result, ix_len_at: 8 * n_args}
    for i, value in enumerate(args):
        words[ix + 8 * i] = value
    for k in range(4):
        words[48 + 8 * k] = 0x1111111111111111 * (k + 1)
        words[program_id + 8 * k] = 0x1111111111111111 * (k + 1)
    return words


def replay_standalone(src, args):
    machine = Machine(compile_program(src).elf, Bytes(standalone_words(args)))
    kind, _ = machine.run()
    return kind, machine.reg[0], machine.final(96)


def source(body, name="demo"):
    return f"""standalone program {name};

account State {{
    result: u64,
}}

instruction calc(state: mut State, x: u64, y: u64, z: u64, v: u64) {{
    require x > 0;
    require x <= 10000;
    require y > 0;
    require y <= 10000;
    require z > 0;
    require z <= 10000;
    require v <= 10000;
    {body}
}}
"""


class StandaloneProgramTest(unittest.TestCase):
    def test_check_recognizes_standalone(self):
        self.assertTrue(is_program(source("state.result = x + y;")))
        self.assertTrue(parse_program(source("state.result = x + y;")).standalone)

    def test_bitwise_and_complement_compile(self):
        for body in ("state.result = x & y;", "state.result = x | y;", "state.result = x ^ y;", "state.result = ~x;"):
            elf = compile_program(source(body)).elf
            self.assertGreater(len(elf), 0)

    def test_lowering_does_not_depend_on_the_program_name(self):
        a = compile_program(source("state.result = x + y;", "sum")).elf
        b = compile_program(source("state.result = x + y;", "other")).elf
        self.assertEqual(a, b)

    def test_reused_operand_is_not_overwritten_while_still_needed(self):
        # x is read again after x + y, inside the same statement.
        elf = compile_program(source("state.result = (x + y) + x;")).elf
        self.assertGreater(len(elf), 0)

    def test_standalone_rejects_two_accounts(self):
        bad = source("state.result = x;").replace("state: mut State", "state: mut State, other: mut State")
        with self.assertRaises(CompileError):
            compile_program(bad)

    # --- Codex review regressions ---

    def test_squaring_fast_path_preserves_overflow_check(self):
        src = """standalone program sq;
account State { result: u64, }
instruction calc(state: mut State, x: u64) {
    state.result = x * x;
}
"""
        build = compile_program(src)
        row = prove_program(src, build)
        self.assertEqual(row["status"], "proved", row)
        self.assertEqual(row["bytes"]["status"], "proved", row["bytes"])

    def test_branch_caches_do_not_leak_across_else_or_join(self):
        for name, cond in (
            ("plain", "x == 0"),
            ("short_circuit", "x == 0 && (y + 1 > 2)"),
        ):
            with self.subTest(name):
                src = f"""standalone program br;
account State {{ result: u64, }}
instruction calc(state: mut State, x: u64, y: u64) {{
    if {cond} {{
        state.result = y + 1;
    }} else {{
        state.result = y + 1;
    }}
    require y > 0;
}}
"""
                build = compile_program(src)
                row = prove_program(src, build)
                self.assertEqual(row["status"], "proved", row)
                self.assertEqual(row["bytes"]["status"], "proved", row["bytes"])
        # One-armed if followed by identical expression.
        one_arm = """standalone program br1;
account State { result: u64, }
instruction calc(state: mut State, x: u64, y: u64) {
    if x == 0 {
        state.result = y + 1;
    }
    state.result = y + 1;
}
"""
        build = compile_program(one_arm)
        row = prove_program(one_arm, build)
        self.assertEqual(row["status"], "proved", row)

    def test_bit_select_rewrite_checks_selected_operand_width(self):
        unbounded = """standalone program mc;
account State { result: u64, }
instruction calc(state: mut State, x: u64, y: u64, m: u64) {
    require m <= 255;
    state.result = (x & m) | (y & (255 ^ m));
}
"""
        build = compile_program(unbounded)
        row = prove_program(unbounded, build)
        self.assertEqual(row["status"], "proved", row)
        bounded = """standalone program mc2;
account State { result: u64, }
instruction calc(state: mut State, x: u64, y: u64, m: u64) {
    require m <= 255;
    require y <= 255;
    state.result = (x & m) | (y & (255 ^ m));
}
"""
        build2 = compile_program(bounded)
        row2 = prove_program(bounded, build2)
        self.assertEqual(row2["status"], "proved", row2)

    def test_python_codegen_handles_bitwise_operators(self):
        from tests.test_compiler import compile_py
        src = """fn f(x: u64) -> u64 { ~x }
fn g(x: u64, y: u64) -> u64 { (x & 7) | ((y ^ 3) & 15) }
fn h(x: u64, y: u64) -> u64 { (x & y) ^ (~y) }
"""
        gen = compile_py(src)
        im = interp.load_module(src)
        u64_mask = (1 << 64) - 1
        for x in (0, 5, 255, u64_mask):
            self.assertEqual(gen.f(x), (~x) & u64_mask)
            self.assertEqual(gen.f(x), interp.call(im, "f", x))
            for y in (0, 6, 13, u64_mask):
                self.assertEqual(gen.g(x, y), interp.call(im, "g", x, y))
                self.assertEqual(gen.h(x, y), interp.call(im, "h", x, y))

    def test_non_standalone_program_lowers_complement_not_boolean_not(self):
        src = """program ns;
account State { result: u64, }
instruction calc(state: mut State, x: u64) {
    state.result = ~x;
}
"""
        build = compile_program(src)
        row = prove_program(src, build)
        self.assertEqual(row["status"], "proved", row)
        self.assertEqual(row["bytes"]["status"], "proved", row["bytes"])

    def test_result_register_not_returned_to_free_pool(self):
        src7 = """standalone program r7;
account State { result: u64, }
instruction calc(state: mut State, x: u64, y: u64, a: u64, b: u64, c: u64, d: u64, e: u64) {
    state.result = (1 - x) & ((~y) | y);
}
"""
        build7 = compile_program(src7)
        row7 = prove_program(src7, build7)
        self.assertEqual(row7["status"], "proved", row7)

        src8 = """standalone program r8;
account State { result: u64, }
instruction calc(state: mut State, x: u64, y: u64, a: u64, b: u64, c: u64, d: u64, e: u64, g: u64) {
    state.result = (1 - x) & ((~y) | y);
}
"""
        try:
            build8 = compile_program(src8)
        except CompileError:
            pass
        else:
            row8 = prove_program(src8, build8)
            self.assertEqual(row8["status"], "proved", row8)

    def test_standalone_idl_and_sdk_match_raw_abi(self):
        import sys
        from pathlib import Path as _Path
        sdk_path = str(_Path(__file__).resolve().parents[1] / "sdk" / "python")
        if sdk_path not in sys.path:
            sys.path.insert(0, sdk_path)
        import crust_sdk as sdk

        src = source("state.result = x + y;", "raw_demo")
        out = idl(parse_program(src))
        self.assertEqual(out["metadata"]["abi"], "crust-standalone-raw")
        self.assertEqual(out["instructions"][0]["discriminator"], [])
        self.assertEqual(out["accounts"][0]["discriminator"], [])
        acct = out["instructions"][0]["accounts"][0]
        self.assertTrue(acct["writable"])
        self.assertTrue(acct["signer"])

        app = sdk.App(out, sdk.address(b"\x5c" * 32))
        self.assertEqual(app.space("State"), 8)
        ix = app.instruction(
            "calc",
            {"state": sdk.address(b"\x2a" * 32)},
            {"x": 1, "y": 2, "z": 3, "v": 4},
        )
        self.assertEqual(len(ix.data), 32)
        self.assertTrue(ix.accounts[0].signer)
        self.assertTrue(ix.accounts[0].writable)
        self.assertEqual(app.decode("State", struct.pack("<Q", 42)), {"result": 42})

    def test_exact_path_equal_does_not_wrap_mod_2_64(self):
        p = Path()
        self.assertFalse(p.equal(0, W))
        self.assertFalse(p.equal(1, W + 1))
        hi, lo, a = p.fresh("hi"), p.fresh("lo"), p.fresh("a")
        self.assertFalse(p.equal(hi * W + lo, a))
        self.assertFalse(p.equal(0, hi * W))
        self.assertTrue(p.equal(lo, lo))


    def test_live_cached_operand_is_not_destructively_reused(self):
        c1 = """standalone program c1;
account State { result: u64, }
instruction calc(state: mut State, x: u64, y: u64) {
    require x <= 100;
    require y <= 100;
    require (x + y) == ((x + y) & 7);
    state.result = x + y;
}
"""
        b1 = compile_program(c1)
        self.assertEqual(prove_program(c1, b1)["status"], "proved")

        c2 = """standalone program c2;
account State { result: u64, }
instruction calc(state: mut State, x: u64, y: u64, z: u64) {
    require x <= 100;
    require y <= 100;
    state.result = ((x + y) & z) | (((x + y) & 7) & ~z);
}
"""
        b2 = compile_program(c2)
        self.assertEqual(prove_program(c2, b2)["status"], "proved")

    def test_named_operand_stays_live_until_enclosing_comparison_finishes(self):
        # Codex: require x == ~x must not overwrite x while the comparison still holds it.
        src = """standalone program named_cmp;
account State { result: u64, }
instruction calc(state: mut State, x: u64, y: u64) {
    require x == ~x;
    state.result = y;
}
"""
        build = compile_program(src)
        row = prove_program(src, build)
        self.assertEqual(row["status"], "proved", row)
        self.assertEqual(row["bytes"]["status"], "proved", row["bytes"])
        kind, code, result = replay_standalone(src, (5, 8))
        self.assertEqual(kind, "exit")
        self.assertEqual(code, 6000)
        self.assertEqual(result, 0)

    def test_named_operand_stays_live_until_bit_selection_finishes(self):
        # Named x is held by the comparison while bit-selection rewrites
        # (x & z) | (y & ~z). Overwriting x made the compare succeed for every input.
        src = """standalone program named_sel;
account State { result: u64, }
instruction calc(state: mut State, x: u64, y: u64, z: u64) {
    require x == ((x & z) | (y & ~z));
    state.result = y;
}
"""
        kind, code, result = replay_standalone(src, (5, 8, 3))
        self.assertEqual(kind, "exit")
        self.assertEqual(code, 6000)
        self.assertEqual(result, 0)
        kind, code, result = replay_standalone(src, (1, 0, 1))
        self.assertEqual((kind, code, result), ("exit", 0, 0))
        assigned = """standalone program named_sel_xor;
account State { result: u64, }
instruction calc(state: mut State, x: u64, y: u64, z: u64) {
    state.result = x ^ ((x & z) | (y & ~z));
}
"""
        build = compile_program(assigned)
        row = prove_program(assigned, build)
        self.assertEqual(row["status"], "proved", row)
        self.assertEqual(row["bytes"]["status"], "proved", row["bytes"])

    def test_checked_lean_rejects_bitwise_operators_cleanly(self):
        from compiler.codegen_lean import generate_checked_module
        from compiler.parser import parse_source
        from compiler.typecheck import check_module

        for expr in ("x & 7", "x | 7", "x ^ 7", "~x"):
            with self.subTest(expr=expr):
                src = f"fn f(x: u64) -> u64 {{ {expr} }}"
                mod = parse_source(src)
                check_module(mod)
                with self.assertRaises(CompileError):
                    generate_checked_module(mod, "BitwiseTest")


if __name__ == "__main__":
    unittest.main()
