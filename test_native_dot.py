"""Checked + - * / % in sbpf-wide-expr, and the dot product at its instruction floor.

Every native result is compared with the Crust interpreter, traps included,
in a local LiteSVM. Nothing touches a cluster.
"""
import random
import unittest

from compiler.errors import CompileError
from compiler.interp import CrustTrap, call, load_module
from compiler.sbpf_wide_expr import compile_wide_expr

MAX = (1 << 64) - 1
EDGES = [0, 1, 2, 3, 7, (1 << 32) - 1, 1 << 32, (1 << 32) + 1, 1 << 63, MAX // 2, MAX - 1, MAX]


def vm():
    try:
        import native.dot_bench as bench
        return bench, bench.Vm()
    except ImportError:
        raise unittest.SkipTest("requires the native replay extra (solders)")


def interp(mod, fn, args):
    try:
        return call(mod, fn, *args)
    except CrustTrap:
        return None


class CheckedOperators(unittest.TestCase):
    def assert_parity(self, source, fn, cases, spill=False):
        bench, v = vm()
        mod, pid = load_module(source), v.deploy(compile_wide_expr(source, spill_params=spill))
        seen = {True: 0, False: 0}
        for args in cases:
            words = list(args) + [0] * (10 - len(args))
            want = interp(mod, fn, args)
            got, _ = v.run(pid, words)
            self.assertEqual(got, want, (source, args))
            seen[want is None] += 1
        return seen

    def test_each_operator_traps_where_the_interpreter_does(self):
        rng = random.Random(0x0B5)
        pairs = [(x, y) for x in EDGES for y in EDGES]
        pairs += [(rng.getrandbits(rng.randint(1, 64)), rng.getrandbits(rng.randint(1, 64))) for _ in range(150)]
        for op in "+-*/%":
            seen = self.assert_parity(f"fn f(x: u64, y: u64) -> u64 {{ x {op} y }}", "f", pairs)
            self.assertTrue(seen[True] and seen[False], f"{op}: both outcomes exercised")

    def test_nesting_lets_and_calls(self):
        rng = random.Random(0x1E7)
        sources = [
            "fn f(a: u64, b: u64, c: u64, d: u64) -> u64 { (a + b) * c - d / (c % 7 + 1) }",
            "fn f(a: u64, b: u64, c: u64, d: u64) -> u64 { a + muldiv(b, c, d) }",
            "fn f(a: u64, b: u64, c: u64, d: u64) -> u64 { muldiv(a, b, c) * d + a }",
            "fn f(a: u64, b: u64, c: u64, d: u64) -> u64 { let s = a * b; let t = s - c; muldiv(t, d, s + 1) % 1000 }",
            "fn f(a: u64, b: u64, c: u64, d: u64) -> u64 { a - (b - (c - d)) }",
        ]
        cases = [tuple(rng.choice(EDGES) for _ in range(4)) for _ in range(60)]
        cases += [tuple(rng.getrandbits(rng.choice((4, 16, 31, 33, 64))) for _ in range(4)) for _ in range(140)]
        for src in sources:
            for spill in (False, True):
                self.assert_parity(src, "f", cases, spill)

    def test_depth_limit_is_a_compile_error(self):
        deep = "x" + "".join(" + (x" for _ in range(8)) + ")" * 8
        with self.assertRaises(CompileError):
            compile_wide_expr(f"fn f(x: u64) -> u64 {{ {deep} }}")


class DotProduct(unittest.TestCase):
    def test_dot5_matches_the_interpreter_at_the_checked_floor(self):
        bench, v = vm()
        source = bench.SOURCE.read_text(encoding="utf-8")
        mod, pid = load_module(source), v.deploy(compile_wide_expr(source))
        empty = v.deploy(compile_wide_expr(bench.empty_source()))
        overhead = v.run(empty, [7] + [0] * 9)[1] - 1
        accepted = 0
        for words in bench.inputs(random.Random(0xD07), 400):
            want = interp(mod, "dot5", words)
            got, units = v.run(pid, words)
            self.assertEqual(got, want, words)
            if want is not None:
                accepted += 1
                self.assertEqual(units - overhead, bench.floor(words, True), words)
        self.assertGreater(accepted, 300)

    def test_iterations_cost_what_the_receipt_says(self):
        bench, v = vm()
        words = [3, 5, 7, 11, 13, 17, 19, 23, 29, 31]                   # every left factor nonzero
        costs = {}
        for name, src, fn, spill, _ in bench.variants():
            costs[name] = v.run(v.deploy(compile_wide_expr(src, spill_params=spill)), words)[1]
        self.assertEqual(costs["v0 frame copies"] - costs["v1 direct params"], 20)   # ten load-store pairs
        self.assertEqual(costs["v1 direct params"] - costs["v2 one expression"], 10)  # five product spills
        self.assertEqual(costs["v2 one expression"], 23 + bench.floor(words, True))


if __name__ == "__main__":
    unittest.main()
