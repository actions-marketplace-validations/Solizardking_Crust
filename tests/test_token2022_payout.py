import hashlib
import json
import random
import unittest

from compiler import interp
from compiler.codegen_rust import generate_rust
from compiler.errors import CompileError
from compiler.sbpf_wide_expr import compile_wide_expr
from native.token2022_payout import CHECK, RECEIPT, RULES, U, check_drift

SOURCE = CHECK.read_text(encoding="utf-8")


def expected(total, a, b, c, pa, pb, pc):
    """The split written out independently, over unbounded integers."""
    sa, sb = total * a // 10000, total * b // 10000
    return total if total and a + b + c == 10000 and (pa, pb, pc) == (sa, sb, total - sa - sb) else None


def cases(count=3000, seed=5):
    rng = random.Random(seed)
    for i in range(count):
        total = rng.choice((0, 1, 2, 9999, 10000, 10001, U - 1, U)) if i % 4 == 0 else rng.getrandbits(rng.randint(1, 64))
        a = rng.choice((0, 1, 3333, 5000, 10000)) if i % 2 else rng.randint(0, 10000)
        b = rng.randint(0, 10000 - a)
        c = 10000 - a - b
        pay = [total * a // 10000, total * b // 10000]
        words = [total, a, b, c, *pay, total - sum(pay)]
        yield words
        k, d = rng.randrange(7), rng.choice((-1, 1))
        changed = list(words)
        changed[k] = min(U, max(0, changed[k] + d))
        yield changed
        if pay[0]:                                   # still adds up, but one unit is in the wrong place
            yield [*words[:4], pay[0] - 1, pay[1], words[6] + 1]


def run(module, words):
    try:
        return interp.call(module, "payout_check", *words)
    except interp.CrustTrap:
        return None


def agrees(source):
    module = interp.load_module(source)
    return all(run(module, w) == expected(*w) for w in cases())


class PayoutRules(unittest.TestCase):
    def test_check_matches_an_independent_split(self):
        self.assertTrue(agrees(SOURCE))

    def test_edited_checks_are_refuted(self):
        for old, new in (("1 / total", "1 / (total + 1)"), ("rates - 10000", "rates - 9999"),
                         ("10000 - rates", "10001 - rates"), ("muldiv(total, rate_a", "ceildiv(total, rate_a"),
                         ("pay_a - share_a", "0"), ("share_a - pay_a", "0"), ("pay_b - share_b", "0"),
                         ("share_b - pay_b", "0"), ("pay_c - share_c", "0"), ("share_c - pay_c", "0")):
            self.assertEqual(SOURCE.count(old), 1, old)
            self.assertFalse(agrees(SOURCE.replace(old, new)), old)

    def test_generated_files_are_current(self):
        check_drift()

    def test_receipt_describes_this_check(self):
        receipt = json.loads(RECEIPT.read_text(encoding="utf-8"))
        digest = hashlib.sha256(compile_wide_expr(SOURCE)).hexdigest()
        self.assertEqual((receipt["binary"][0]["sha256"], receipt["binary_proof"]["elf_sha256"]), (digest, digest))
        for path in (CHECK, RULES):
            self.assertEqual(receipt["crust"]["sources"][path.name], hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(len(receipt["runtimes"]), 2)
        for runtime in receipt["runtimes"]:
            self.assertTrue(runtime["passed"])
            for row in runtime["cases"]:
                if row["accepted"]:
                    self.assertEqual(row["units"]["paid"], row["units"]["received"] + row["units"]["withheld"])
                else:
                    self.assertEqual(row["accounts_unchanged"], 6)


class PayoutProgram(unittest.TestCase):
    def test_program_matches_the_split(self):
        try:
            from native.wide_expr_bench import VM
            vm = VM()
        except ImportError:
            self.skipTest("solders is not installed")
        pid = vm.deploy(compile_wide_expr(SOURCE))
        for words in cases(600):
            self.assertEqual(vm.run(pid, words)[0], expected(*words), words)

    def test_bytes_are_proved(self):
        try:
            from verify.wide_expr import Unproved, prove
        except ImportError:
            self.skipTest("z3-solver is not installed")
        image = compile_wide_expr(SOURCE)
        self.assertEqual(prove(SOURCE, image)["result"]["status"], "proved")
        with self.assertRaises(Unproved):
            prove(SOURCE.replace("pay_c - share_c", "pay_c - 0"), image)


class RustGenerator(unittest.TestCase):
    def test_operators_are_checked(self):
        text = generate_rust("fn f(a: u64, b: u64) -> u64 { let c = a * b; if c > 3 && !(a == b) { c - 1 } else { c / b } }")
        for part in ("let c = a.checked_mul(b)?;", "((c > 3u64) && !((a == b)))", "c.checked_sub(1u64)?",
                     "c.checked_div(b)?", "-> Option<u64>"):
            self.assertIn(part, text)

    def test_unsupported_source_is_refused(self):
        for source in ("fn f(a: u64) -> u64 { return a; }", "fn f(a: u64, b: u64) -> bool { a < b < 9 }",
                       "fn f(a: u64) -> u64 { match a { 0 => 1, _ => 2 } }"):
            with self.assertRaises(CompileError):
                generate_rust(source)


if __name__ == "__main__":
    unittest.main()
