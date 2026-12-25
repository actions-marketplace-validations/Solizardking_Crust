"""Edited draft AMM kernels must run exactly as the Crust interpreter says."""
import hashlib
import importlib.util
import json
import struct
import unittest
from pathlib import Path

from compiler.interp import CrustTrap, call, load_module
from compiler.sbpf_draft_amm import compile_draft_amm
from native import draft_amm_reference as ref
from tests.test_draft_amm_muldiv import _vm_runner

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "native/examples/draft_amm.crust").read_text()
INIT_ERROR = "if kind != 0 { 2013 } else { if x == 0 || y == 0 { 6001 } else { 0 } }"
INIT_X = "fn init_x(x: u64, y: u64) -> u64 { x }"
INIT_Y = "fn init_y(x: u64, y: u64) -> u64 { y }"
PRE_ERROR = "fn swap_pre_error(kind: u64, amount: u64) -> u64 {"
QUOTE = "muldiv(net, reserve_out, reserve_in + net)"
NEXT_OUT = "{ reserve_out - q }"
IDENTITY = "\nfn identity(net: u64) -> u64 { net }\n"

CASES = [(ref.INIT, (0, 0, 0), 2, 7), (ref.INIT, (0, 0, 0), 1, 7), (ref.INIT, (0, 0, 0), 0, 7),
         (ref.INIT, (ref.POOL_HEADER, 5, 5), 2, 7)] + [
    (tag, (ref.POOL_HEADER, 500_000, 700_000), amount, minimum)
    for tag in (ref.SWAP_X_FOR_Y, ref.SWAP_Y_FOR_X)
    for amount, minimum in ((10_000, 0), (0, 0), (1, 0), (10_000, (1 << 64) - 1))]


def expected(module, tag, state, first, second):
    """The adapter's documented call order, run on the interpreter."""
    try:
        if tag == ref.INIT:
            code = call(module, "init_error", state[0], first, second)
            if code:
                return code, state
            return 0, tuple(call(module, n, first, second) for n in ("init_kind", "init_x", "init_y"))
        i, o = (1, 2) if tag == ref.SWAP_X_FOR_Y else (2, 1)
        code = call(module, "swap_pre_error", state[0], first)
        if code:
            return code, state
        q = call(module, "quote", state[i], state[o], first)
        code = call(module, "swap_quote_error", q, state[o], second)
        if code:
            return code, state
        after = list(state)
        after[i] = call(module, "next_in", state[i], first)
        after[o] = call(module, "next_out", state[o], q)
        return 0, tuple(after)
    except CrustTrap:
        return 6002, state


class DraftAmmShippedBytesTests(unittest.TestCase):
    def test_shipped_source_still_compiles_to_the_receipt_bytes(self):
        receipt = json.loads((ROOT / "native/receipts/draft-amm-802.json").read_text())
        pinned = [v for v in _values(receipt, "elf_sha256")]
        self.assertIn(hashlib.sha256(compile_draft_amm(SRC)).hexdigest(), pinned)


def _values(node, key):
    if isinstance(node, dict):
        for k, v in node.items():
            if k == key:
                yield v
            yield from _values(v, key)
    elif isinstance(node, list):
        for v in node:
            yield from _values(v, key)


@unittest.skipUnless(importlib.util.find_spec("solders"), "native replay extra required")
class DraftAmmEditTests(unittest.TestCase):
    def check(self, *edits, helpers=""):
        source = SRC
        for old, new in edits:
            self.assertEqual(source.count(old), 1, old)
            source = source.replace(old, new)
        source += helpers
        module, run = load_module(source), _vm_runner(compile_draft_amm(source))
        for tag, state, first, second in CASES:
            with self.subTest(tag=tag, state=state, first=first, second=second):
                code, after = expected(module, tag, state, first, second)
                ok, got_code, got, _ = run(state, tag, first, second)
                self.assertEqual((ok, got_code, got), (code == 0, code, after))

    def test_shipped_source(self):
        self.check()

    def test_swap_guard_success_in_the_then_arm(self):
        self.check(("if amount == 0 { 6001 } else { 0 }", "if amount != 0 { 0 } else { 6001 }"))

    def test_init_guard_success_in_the_then_arm(self):
        self.check((INIT_ERROR, "if kind == 0 { if x == 0 || y == 0 { 6001 } else { 0 } } else { 2013 }"))

    def test_guard_let_can_trap(self):
        self.check((PRE_ERROR, PRE_ERROR + " let checked = 1 / (amount - amount);"))

    def test_helper_parameter_shares_a_caller_name(self):
        self.check((QUOTE, "muldiv(net, identity(reserve_out), reserve_in + net)"), helpers=IDENTITY)

    def test_else_arm_does_not_see_loads_from_the_then_arm(self):
        self.check((INIT_X, "fn init_x(x: u64, y: u64) -> u64 { if x == 1 { identity(y) } else { y } }"),
                   helpers=IDENTITY)

    def test_skipped_condition_operand_does_not_leave_loads_behind(self):
        for cond, then, other in (("x == 1 || y == 8", "y", "x"), ("x == 1 && y == 7", "x", "y")):
            with self.subTest(cond=cond):
                self.check((INIT_X, "fn init_x(x: u64, y: u64) -> u64 "
                                    f"{{ if {cond} {{ {then} }} else {{ {other} }} }}"))

    def test_reused_stack_slot(self):
        self.check((INIT_X, "fn init_x(x: u64, y: u64) -> u64 { muldiv(foo(x), foo(y), 1) }"),
                   helpers=IDENTITY + "fn foo(a: u64) -> u64 { let t = a; identity(t) }\n")

    def test_helper_argument_that_multiplies(self):
        self.check((INIT_Y, "fn init_y(x: u64, y: u64) -> u64 { muldiv(x + x, y, scaled(x)) }"),
                   helpers="\nfn scaled(v: u64) -> u64 { muldiv(v, v, v) }\n")

    def test_quote_survives_later_multiplication(self):
        self.check((NEXT_OUT, "{ reserve_out * 1 - q * 1 }"))
        self.check(("if q < minimum", "if q * 1 < minimum"))


if __name__ == "__main__":
    unittest.main()
