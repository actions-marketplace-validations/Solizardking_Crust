"""``fast instruction``: a second, shorter copy of the code. The prover checks its bytes like any others."""
import dataclasses
import random
import unittest

try:
    import z3  # noqa: F401
except ImportError:
    raise unittest.SkipTest("needs z3-solver")

from compiler.errors import CompileError
from compiler.program_fast import SMALL, WIDE, Core
from compiler.program_sbpf import compile_program
from verify.exact import MAX, Machine, Unproved
from verify.program import Bytes, Meaning, complete, meaning, prove_bytes
from verify.programs import Reject

TRADE = """
program trade;
account Pool { sol: u64, coins: u64, fees: u64, stage: u64 }
account Seat { pool: key, owner: key, coins: u64 }
fast instruction buy(pool: mut Pool, seat: mut Seat, who: signer, paid: u64) {
    require seat.pool == pool.address;
    require seat.owner == who;
    let net = paid - paid / 100;
    let out = muldiv(net, 73000000000000 + pool.coins, 30000000000 + pool.sol + net);
    require 0 < out < pool.coins;
    require pool.available >= pool.sol + pool.fees + paid;
    pool.sol = pool.sol + net;
    pool.coins = pool.coins - out;
    pool.fees = pool.fees + paid / 100;
    seat.coins = seat.coins + out;
    if pool.sol >= 85000000000 { require muldiv(pool.sol, 5, 7) > 0; pool.stage = 1; }
}
fast instruction sell(pool: mut Pool, seat: mut Seat, who: mut signer, amount: u64) {
    require seat.pool == pool.address;
    require seat.owner == who;
    let gross = muldiv(30000000000 + pool.sol, amount, 73000000000000 + pool.coins + amount);
    require gross <= pool.sol;
    seat.coins = seat.coins - amount;
    pool.sol = pool.sol - gross;
    pool.coins = pool.coins + amount;
    send gross from pool to who;
}
"""


def random_program(rng, divide=True):
    names, lines = ["a.p", "a.q", "b.p", "x", "y"], []

    def term(depth=2):
        if depth == 0 or rng.random() < .3:
            return rng.choice([*names, *names, str(rng.choice((0, 1, 7, 1 << 40)))])
        if divide and rng.random() < .12:
            return f"muldiv({term(0)}, {term(0)}, {rng.choice((1, 100, 1 << 36, 1 << 40))} + {term(0)})"
        if divide and rng.random() < .2:
            return f"({term(depth - 1)} / {rng.choice((2, 100, 200))})"
        return f"({term(depth - 1)} {rng.choice('+-')} {term(depth - 1)})"

    for i in range(rng.randrange(2, 7)):
        kind = rng.random()
        if kind < .3:
            lines.append(f"require {term()} {rng.choice(('<', '<=', '>', '>=', '==', '!='))} {term()};")
        elif kind < .5:
            lines.append(f"let v{i} = {term()};")
            names.append(f"v{i}")
        elif kind < .65:
            lines.append(f"send {term(1)} from a to w;")
        else:
            lines.append(f"{rng.choice(('a.p', 'a.q', 'b.p'))} = {term()};")
    if rng.random() < .3:
        lines.append(f"if a.p {rng.choice(('<', '>=', '=='))} {rng.choice(('a.q', '5'))} {{ a.q = 0; }}")
    return ("program t; account A { p: u64, q: u64 } fast instruction go(a: mut A, b: mut A, w: mut signer, x: u64, y: u64) { "
            + " ".join(lines) + " a.p = a.p; }")


def with_row(build, k, row):
    """The build with one instruction replaced."""
    import struct
    text = b"".join(struct.pack("<BBhi", *r) for r in Machine(build.elf, None).code)
    at = build.elf.index(text) + 8 * k
    return dataclasses.replace(build, elf=build.elf[:at] + struct.pack("<BBhi", *row) + build.elf[at + 8:])


class FastTest(unittest.TestCase):
    def test_the_bytes_are_proved_and_include_every_kind_of_division(self):
        build = compile_program(TRADE, optimize=True)
        self.assertEqual(sorted(c.wide for c in build.cores), [False, False, True])
        self.assertIn("short division 3", prove_bytes(build)["lemmas"])

    def test_without_optimize_nothing_changes(self):
        self.assertEqual(compile_program(TRADE).elf, compile_program(TRADE.replace("fast ", "")).elf)

    def test_fast_belongs_to_an_instruction(self):
        with self.assertRaisesRegex(CompileError, "'fast' goes in front of 'instruction'"):
            compile_program("program t; fast account A { p: u64 } instruction go(a: mut A) { a.p = 1; }")

    def test_random_programs_are_proved(self):
        faster = 0
        for seed in range(30):
            source = random_program(random.Random(seed), divide=False)
            with self.subTest(seed=seed, source=source):
                build = compile_program(source, optimize=True)
                prove_bytes(build)
                faster += len(build.elf) > len(compile_program(source.replace("fast ", ""), optimize=True).elf)
        self.assertGreater(faster, 15)

    def test_random_programs_with_divisions_run_as_the_source_says(self):
        """Too much multiplication for the solver, so these run on real numbers next to the source's meaning."""
        accepted = 0
        for seed in range(150):
            rng = random.Random(1000 + seed)
            source = random_program(rng)
            build = compile_program(source, optimize=True)
            ins = build.program.instructions[0]
            m = Meaning(build.program, ins, Bytes({}))
            held = [m.at[n].at + 72 for n, _, _ in ins.accounts]
            fields = [m.at["a"].data + 8, m.at["a"].data + 16, m.at["b"].data + 8, m.ix + 16, m.ix + 24, *held]
            for _ in range(60):
                words = {f: rng.choice((0, 1, 5, MAX, 10**7, rng.randrange(1 << rng.randrange(1, 65)))) for f in fields}
                src = Bytes(complete(build.program, ins, words))
                if rng.random() < .1:  # break one thing the program has to check
                    src.words[rng.choice(list(src.words))] ^= 1 << rng.randrange(24)
                want, machine = meaning(build.program, src), Machine(build.elf, src)
                end = machine.run()
                with self.subTest(seed=seed, source=source, words=words):
                    self.assertEqual(end[0], "exit")
                    if isinstance(want, Reject):
                        self.assertEqual(machine.reg[0], want.code)
                        continue
                    self.assertEqual(machine.reg[0], 0)
                    self.assertEqual({k: machine.final(k) for k in {**machine.stores, **want.writes}},
                                     {k: want.writes.get(k, src.word(k)) for k in {**machine.stores, **want.writes}})
                    accepted += 1
        self.assertGreater(accepted, 500)

    def test_the_prover_refuses_a_changed_instruction(self):
        build = compile_program(TRADE, optimize=True)
        code, core = Machine(build.elf, None).code, build.cores[0]
        ends = next(k for k, r in enumerate(code) if r[0] == 0x95)
        changes = {
            "the guess uses other bits": (core.start + 1, lambda r: (*r[:3], r[3] - 1)),
            "the correction is not added": (core.end - 1, lambda r: (0xbf, r[1] & 15 | (r[1] & 15) << 4, 0, 0)),
            "a wrong range before the division": (next(k for k in range(core.start, 0, -1) if code[k][0] == 0) , lambda r: (*r[:3], r[3] << 4)),
            "the account flags are not checked": (next(k for k, r in enumerate(code) if r[0] == 0x55 and r[3] == 0x100ff), lambda r: (0xbf, 0x22, 0, 0)),
            "a store goes to another field": (next(k for k in range(core.end, ends) if code[k][0] == 0x7b and code[k][1] & 15 == 1),
                                              lambda r: (*r[:2], r[2] + 8, r[3])),
            "a comparison is off by one": (next(k for k in range(core.end, ends) if code[k][0] in (0x3d, 0x2d, 0xad)),
                                           lambda r: (r[0] ^ 0x10, *r[1:])),
        }
        for what, (k, change) in changes.items():
            with self.subTest(what):
                bad = with_row(build, k, change(code[k]))
                self.assertNotEqual(bad.elf, build.elf)
                with self.assertRaises(Unproved):
                    prove_bytes(bad)

    def test_the_short_division_at_the_edges(self):
        build, rng = compile_program(TRADE, optimize=True), random.Random(7)
        cores = [c for c in build.cores if isinstance(c, Core)]  # the other kind is in test_program_tight
        self.assertEqual(len(cores), 2)
        for core in cores:
            for n in range(4000):
                small, wide = (lambda top: rng.choice((1, 2, top - 1, rng.randrange(1, top), 1 << rng.randrange(top.bit_length() - 1))))(SMALL), \
                    rng.choice((1, WIDE - 1, rng.randrange(1, WIDE), 1 << rng.randrange(50), (1 << 23) - 1))
                if core.wide:
                    a, c = small, wide
                    b = rng.choice((0, c, rng.randrange(c + 1)))
                else:
                    c, b = small, wide
                    a = rng.choice((0, c, rng.randrange(c + 1)))
                m = Machine(build.elf, None)
                ra, rb, rc, _, _ = core.regs
                m.reg[ra], m.reg[rb], m.reg[rc] = a, b, c
                m.run(core.start, (core.end,))
                self.assertEqual(m.reg[ra], a * b // c, (core, a, b, c))


if __name__ == "__main__":
    unittest.main()
