"""sbpf-wide-expr matches the interpreter, including ceildiv and literal forms."""
import unittest

from compiler.errors import CompileError
from compiler.sbpf_wide_expr import compile_wide_expr

try:
    import solders  # noqa: F401
    from native import wide_expr_bench as bench
except ImportError:
    bench = None

U = (1 << 64) - 1


@unittest.skipIf(bench is None, "solders not installed")
class WideExpr(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vm = bench.VM()

    def run_one(self, body, *words):
        pid = self.vm.deploy(compile_wide_expr(f"fn f(a: u64, b: u64, c: u64) -> u64 {{ {body} }}"))
        return self.vm.run(pid, words)[0]

    def test_ceildiv_edges(self):
        for words, want in [((7, 5, 3), 12), ((6, 5, 3), 10), ((U, U, U), U), ((U, 1, 1), U),
                            ((U, U - 1, U), U - 1), ((U, U, 1), None), ((1, 1, 0), None),
                            ((0, 0, 0), None), ((U, 0, 5), 0), ((1 << 63, 3, 2), 3 << 62)]:
            self.assertEqual(self.run_one("ceildiv(a, b, c)", *words), want, words)
        # The quotient is exactly u64::MAX with a remainder, so rounding up must trap.
        self.assertEqual(self.run_one("muldiv(a, b, c)", (1 << 63) + 1, U - 1, 1 << 63), U)
        self.assertIsNone(self.run_one("ceildiv(a, b, c)", (1 << 63) + 1, U - 1, 1 << 63))

    def test_literal_boundaries(self):
        for n in (1, 2, (1 << 31) - 1, 1 << 31, (1 << 32) - 1, 1 << 32, 1 << 63, U):
            for body, want in [(f"a + {n}", lambda a: a + n), (f"a - {n}", lambda a: a - n),
                               (f"{n} * a", lambda a: a * n), (f"a / {n}", lambda a: a // n),
                               (f"a % {n}", lambda a: a % n)]:
                pid = self.vm.deploy(compile_wide_expr(f"fn f(a: u64) -> u64 {{ {body} }}"))
                for a in (0, 1, n - 1, n, min(U, n + 1), U - n, U // n, min(U, U // n + 1), U):
                    v = want(a)
                    self.assertEqual(self.vm.run(pid, [a])[0], v if 0 <= v <= U else None, (body, a))

    def test_quote_matches_oracle(self):
        self.assertGreater(bench.check_quote(self.vm, count=200)["refused"]["cases"], 0)

    def test_quote_zero_fee_rate_follows_raydium(self):
        pid = self.vm.deploy(compile_wide_expr(bench.QUOTE.read_text(encoding="utf-8")))
        base = [1000, 1000, 1000]
        self.assertIsNone(self.vm.run(pid, [*base, 0, 0, 0, 500, 0])[0])       # default pool mode
        self.assertEqual(self.vm.run(pid, [*base, 0, 0, 0, 500, 1])[0], 500)   # creator fee on output
        self.assertEqual(self.vm.run(pid, [*base, 1, 0, 0, 0, 0])[0],
                         self.vm.run(pid, [*base, 1, 0, 0, 0, 1])[0])          # the side is moot otherwise

    def test_fuzz(self):
        self.assertEqual(bench.fuzz(self.vm, 300, seed=99)["mismatches"], 0)

    def test_everyday_cost_ceiling(self):
        pid = self.vm.deploy(compile_wide_expr(
            "fn f(a: u64, b: u64, c: u64) -> u64 { a - muldiv(a, b, 10000) }"))
        self.assertLessEqual(self.vm.run(pid, [10**6, 30, 0])[1], 39)


class Refusals(unittest.TestCase):
    def test_too_deep_still_refused(self):
        deep = "a"
        for _ in range(9):
            deep = f"(a + {deep})"
        with self.assertRaises(CompileError):
            compile_wide_expr(f"fn f(a: u64) -> u64 {{ {deep} }}")


if __name__ == "__main__":
    unittest.main()
