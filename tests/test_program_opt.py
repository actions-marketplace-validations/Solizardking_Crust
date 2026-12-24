"""``crust program --optimize``: fewer instructions, and the prover still checks every byte."""
import random
import struct
import unittest

try:
    import z3  # noqa: F401
except ImportError:
    raise unittest.SkipTest("needs z3-solver")

from compiler.program_opt import optimize_body
from compiler.program_sbpf import compile_program
from verify.program import check_receipt, prove_program

# The arithmetic of Percolator Core op 7, WithdrawCollateral.
WITHDRAW = """
program withdraw_math;
account Book { owner: key, free_cap: u64, locked: u64, need: u64, total: u64, vault: u64, }
instruction withdraw(book: mut Book, owner: signer, amount: u64) {
    require owner == book.owner;
    require amount > 0;
    require amount <= book.free_cap;
    require book.free_cap - amount + book.locked >= book.need;
    book.free_cap = book.free_cap - amount;
    book.total = book.total - amount;
    book.vault = book.vault - amount;
    ensure book.free_cap + book.locked >= book.need;
}
"""
MEMORY = (0x79, 0x7b)


def body(build):
    """The instructions from the first use of the amount to the exit."""
    code = build.elf[120:]
    rows = [struct.unpack_from("<BBhi", code, k) for k in range(0, len(code), 8)]
    end = next(k for k, r in enumerate(rows) if r[0] == 0x95)
    amount = 8 + 88 + 80 + 10248 + 88 + 10248 + 8 + 8
    start = next(k for k, r in enumerate(rows) if r[0] == 0x79 and r[2] == amount)
    return rows[start + 2:end - 1]  # after `amount > 0`, before `r0 = 0; exit`


def random_program(rng):
    names, lines = ["a.p", "a.q", "a.r", "x", "y"], []

    def term(depth=2):
        if depth == 0 or rng.random() < .35:
            return rng.choice([*names, *names, str(rng.choice((0, 1, 7, 1 << 40)))])
        return f"({term(depth - 1)} {rng.choice('+-')} {term(depth - 1)})"

    for i in range(rng.randrange(2, 7)):
        kind = rng.random()
        if kind < .35:
            lines.append(f"require {term()} {rng.choice(('<', '<=', '>', '>=', '==', '!='))} {term()};")
        elif kind < .55:
            lines.append(f"let v{i} = {term()};")
            names.append(f"v{i}")
        else:
            lines.append(f"a.{rng.choice('pqr')} = {term()};")
    return ("program t; account A { p: u64, q: u64, r: u64 } instruction go(a: mut A, x: u64, y: u64) { "
            + " ".join(lines) + " a.p = a.p; }")


class OptimizeTest(unittest.TestCase):
    def test_the_withdrawal_math_is_nine_instructions(self):
        plain, short = compile_program(WITHDRAW), compile_program(WITHDRAW, optimize=True)
        self.assertEqual(sum(r[0] not in MEMORY for r in body(short)), 9)
        self.assertEqual(sum(r[0] in MEMORY for r in body(short)), 8)  # five fields read, three written
        self.assertEqual(len(plain.elf) - len(short.elf), 80)

    def test_the_receipt_says_so_and_checks(self):
        row = prove_program(WITHDRAW, optimize=True)
        self.assertEqual((row["status"], row["optimize"]), ("proved", True))
        self.assertEqual(check_receipt(WITHDRAW, row), [])
        plain = {k: v for k, v in row.items() if k != "optimize"}
        self.assertTrue(any(w.startswith("elf_sha256") for w in check_receipt(WITHDRAW, plain)))
        self.assertTrue(check_receipt(WITHDRAW, {**row, "optimize": False}))
        self.assertNotIn("optimize", prove_program(WITHDRAW))

    def test_random_programs_are_proved(self):
        shorter = 0
        for seed in range(40):
            source = random_program(random.Random(seed))
            with self.subTest(seed=seed, source=source):
                build = compile_program(source, optimize=True)
                self.assertEqual(prove_program(source, build, optimize=True)["bytes"]["status"], "proved")
                shorter += len(build.elf) < len(compile_program(source).elf)
        self.assertGreater(shorter, 30)

    def test_code_with_a_branch_is_left_alone(self):
        source = WITHDRAW.replace("    ensure", "    if amount > 5 { book.need = 0; }\n    ensure").replace(">= book.need;\n}", ">= 0;\n}")
        self.assertEqual(compile_program(source).elf, compile_program(source, optimize=True).elf)

    def test_overlapping_memory_is_read_again(self):
        LDX, STX = 0x79, 0x7b
        rows = [(LDX, 2, 1, 8, 0), (LDX, 3, 1, 0, 0), (STX, 1, 3, 12, 0), (LDX, 4, 1, 8, 0), (STX, 1, 4, 32, 0), (LDX, 5, 1, 8, 0),
                (STX, 1, 5, 40, 0), (STX, 1, 2, 48, 0)]
        out, _ = optimize_body(rows, {}, set())
        self.assertEqual([r[3] for r in out if r[0] == LDX], [8, 0, 8])


if __name__ == "__main__":
    unittest.main()
