"""The planner behind ``fast instruction``. The prover checks its bytes, and random programs run next to their meaning."""
import random
import unittest

try:
    import z3  # noqa: F401
except ImportError:
    raise unittest.SkipTest("needs z3-solver")

from compiler import program_tight
from compiler.program_fast import U64, Leave
from compiler.program_order import CUT, Atoms, Short, in_reach
from compiler.program_sbpf import compile_program
from tests.test_program_fast import with_row
from verify.exact import Machine, Unproved
from verify.program import Bytes, Meaning, complete, meaning, prove_bytes
from verify.programs import Reject

CURVE = """
program curve;
account Pool { sol: u64, coins: u64, fees: u64 }
account Seat { owner: key, coins: u64 }
fast instruction buy(pool: mut Pool, seat: mut Seat, who: signer, paid: u64, minimum: u64) {
    require seat.owner == who;
    let net = paid - paid / 100;
    let out = muldiv(net, 73000000000000 + pool.coins, 30000000000 + pool.sol + net);
    require out > 0;
    require out >= minimum;
    require pool.coins > out;
    pool.sol = pool.sol + net;
    pool.coins = pool.coins - out;
    pool.fees = pool.fees + paid / 100;
    seat.coins = seat.coins + out;
}
fast instruction sell(pool: mut Pool, seat: mut Seat, who: mut signer, amount: u64) {
    require seat.owner == who;
    require pool.coins + amount <= 1000000000000000;
    let gross = muldiv(30000000000 + pool.sol, amount, 73000000000000 + pool.coins + amount);
    seat.coins = seat.coins - amount;
    pool.sol = pool.sol - gross;
    pool.coins = pool.coins + amount;
    send gross from pool to who;
}
"""

# Each of these was compiled wrongly by an early version of the planner.
ONE = ("program t; account A { p: u64, q: u64 } fast instruction go(a: mut A, b: mut A, w: mut signer, x: u64, y: u64) { %s }")
WRONG_ONCE = {
    "the if at the end hides an overflow": (
        "let net = x - x / 200; let out = muldiv(8589934592 + a.p, net, 73000000000000 + a.q + net); require a.q > 0; "
        "a.p = a.p + a.p; if a.p <= a.q { require a.p >= 1000; b.q = 1; }", {"a.p": U64 - 1, "a.q": U64 - 1, "x": 5}, 2),
    "the if at the end hides a borrow": (
        "require a.q > 0; a.p = a.p - x; if a.p <= y { b.q = 1; }", {"a.p": 100, "a.q": 1, "x": 10**15, "y": 10**6}, 2),
    "a division by zero behind the if at the end": (
        "let net = x - x / 7; let out = muldiv(net, 0 + a.q, 1 + a.p + net); require a.q > 0; require out > 0; "
        "b.p = b.p + net; send a.q from a to w; if a.p >= y { b.q = 1; }", {"a.p": U64, "a.q": 5, "b.p": 5, "y": 137438953472}, 2),
    "a condition that is never true": (
        "require x < 0; require a.q > 0; a.q = a.q + x;", {"a.q": 5, "x": U64}, 6000),
}


def money(rng):
    """A random program shaped like a real one: balances, a price, fees, a payout."""
    k, lines, names = (lambda *v: str(rng.choice(v))), [], ["a.p", "a.q", "b.p", "x", "y"]
    sol, coins = k(0, 1000, 30000000000, 1 << 33), k(73000000000000, 1 << 41, 1 << 45)
    if rng.random() < .8:
        lines.append(f"let net = x - x / {k(100, 200, 7, 64)};")
        names.append("net")
    paid = "net" if "net" in names else "x"
    if rng.random() < .85:
        lines.append(f"let out = muldiv({sol} + a.p, {paid}, {coins} + a.q + {paid});" if rng.random() < .5 else
                     f"let out = muldiv({paid}, {k(coins, 0)} + a.q, {k(1, sol if sol != '0' else 5)} + a.p + {paid});")
        names.append("out")
    for _ in range(rng.randrange(1, 6)):
        r, op = rng.random(), rng.choice(("<", "<=", ">", ">="))
        lines.append("require " + (
            f"{rng.choice(names)} {op} {rng.choice(names + ['0', '5', '1000000'])};" if r < .45 else
            f"{rng.choice(names)} + {rng.choice(names)} {op} {rng.choice(names + ['1000000000000000'])};" if r < .55 else
            f"a.available >= a.p + {rng.choice(names)};" if r < .65 else f"{rng.choice([n for n in names if n not in ('a.p', 'b.p', 'y')])} > 0;"))
    for target in rng.sample(["a.p", "a.q", "b.p"], rng.randrange(1, 4)):
        lines.append(f"{target} = {target} {rng.choice('+-')} {rng.choice(names)}{rng.choice(['', '', f' + {rng.choice(names)} / 2'])};")
    if rng.random() < .4:
        lines.append(f"send {rng.choice(names)} from a to w;")
    if rng.random() < .35:
        lines.append(f"if a.p {rng.choice(('<', '>=', '>', '<='))} {k('a.q', '85000000000', 'y')} {{ "
                     f"{k('', 'require a.p >= 1000; ', 'require muldiv(a.p, 1000000 + a.q, 30000000000 + a.p) > 0; ')}b.q = 1; }}")
    return ONE % " ".join(lines)


def fields(program):
    """{name: offset} of the numbers that ``ONE`` works with."""
    ins = program.instructions[0]
    m = Meaning(program, ins, Bytes({}))
    out = {"a.p": m.at["a"].data + 8, "a.q": m.at["a"].data + 16, "b.p": m.at["b"].data + 8, "x": m.ix + 16, "y": m.ix + 24}
    return ins, out | {f"{n}.lamports": m.at[n].at + 72 for n, _, _ in ins.accounts}


class TightTest(unittest.TestCase):
    def run_both(self, build, ins, words, spoil=None):
        """The program's result, after checking that it is what the source says. None if both refuse."""
        src = Bytes(complete(build.program, ins, words))
        if spoil:
            spoil(src)
        want, machine = meaning(build.program, src), Machine(build.elf, src)
        self.assertEqual(machine.run()[0], "exit")
        if isinstance(want, Reject):
            self.assertEqual(machine.reg[0], want.code)
            return want.code
        self.assertEqual(machine.reg[0], 0)
        for k in {**machine.stores, **want.writes}:
            self.assertEqual(machine.final(k), want.writes.get(k, src.word(k)))
        return None

    def planned(self, source):
        """The build, and how many of its instructions the planner handled."""
        count, original = [], program_tight.Plan.__init__

        def init(plan, *args):
            original(plan, *args)
            count.append(plan)
        program_tight.Plan.__init__ = init
        try:
            return compile_program(source, optimize=True), len(count)
        finally:
            program_tight.Plan.__init__ = original

    def test_the_bytes_are_proved_with_both_kinds_of_short_division(self):
        build, planned = self.planned(CURVE)
        self.assertEqual((planned, [type(c) for c in build.cores], [c.wide for c in build.cores]), (2, [Short, Short], [False, True]))
        self.assertIn("short division 2", prove_bytes(build)["lemmas"])

    def test_random_programs_run_as_the_source_says(self):
        accepted = planned = 0
        for seed in range(60):
            rng = random.Random(seed)
            source = money(rng)
            build, n = self.planned(source)
            planned += n
            ins, at = fields(build.program)
            for _ in range(50):
                pick = (lambda: rng.choice((0, 1, 5, U64, U64 - 1, 1 << 63, (1 << 50) - 1, 1 << 50, 1 << 37, rng.randrange(1 << rng.randrange(1, 65))))) \
                    if rng.random() < .35 else (lambda: rng.choice((0, 1, 99, 100, 10**6, 10**9, rng.randrange(10**11), rng.randrange(10**15))))
                words = {f: pick() for f in at.values()}
                if rng.random() < .6:
                    words[at["a.lamports"]] = rng.choice((10**15, words[at["a.p"]] + 152 * 6960 + rng.randrange(4))) & U64
                with self.subTest(seed=seed, source=source, words=words):
                    accepted += self.run_both(build, ins, words) is None
        self.assertGreater(accepted, 200)
        self.assertGreater(planned, 25)

    def test_programs_that_an_early_version_got_wrong(self):
        for what, (body, values, code) in WRONG_ONCE.items():
            with self.subTest(what):
                build = compile_program(ONE % body, optimize=True)
                ins, at = fields(build.program)
                words = {at[n]: v for n, v in values.items()} | {at["a.lamports"]: 10**17, at["b.lamports"]: 10**9, at["w.lamports"]: 0}
                self.assertEqual(self.run_both(build, ins, words), code)

    def test_a_number_whose_top_byte_is_not_read(self):
        """Four bytes of a sum are read back from memory. A sum of 2^56 looks small there, and has to be refused."""
        build = compile_program(CURVE, optimize=True)
        ins = build.program.instructions[1]
        m = Meaning(build.program, ins, Bytes({}))
        pool, seat, who = m.at["pool"], m.at["seat"], m.at["who"].at
        signer = complete(build.program, ins, {})
        half = 5 * 10**14
        for coins, amount, code in ((half, half, None), (half, half + 1, 6005), (0, (1 << 56) + 5, 6005), (half, 1 << 56, 6005),
                                    (half, 1 << 63, 6005), (half, U64 - half + 1, 2)):
            words = {pool.at + 72: 10**12, pool.data + 8: 10**11, pool.data + 16: coins, seat.data + 40: U64, m.ix + 16: amount, who + 72: 0,
                     **{seat.data + 8 + k: signer.get(who + 8 + k, 0) for k in range(0, 32, 8)}}
            with self.subTest(coins=coins, amount=amount):
                self.assertEqual(self.run_both(build, ins, words), code)

    def test_the_prover_refuses_a_changed_instruction(self):
        build = compile_program(CURVE, optimize=True)
        code, (buy, sell) = Machine(build.elf, None).code, build.cores
        ends = next(k for k in range(buy.end, len(code)) if code[k][0] == 0x95)
        after = lambda start, *codes: next(k for k in range(start, len(code)) if code[k][0] in codes)
        changes = {
            "the correction is not added": (buy.end - 1, lambda r: (0xbf, r[1] & 15 | (r[1] & 15) << 4, 0, 0)),
            "the guess leaves out other bits": (buy.wrap - 1, lambda r: (*r[:3], r[3] - 1)),
            "the divisor of the guess is too small": (max(k for k in range(sell.start) if code[k][0] == 0x07), lambda r: (*r[:3], r[3] - 2)),
            "the combined limit is one bit too wide": (after(buy.start - 40, 0x55) - 1, lambda r: (*r[:3], r[3] + 8)),
            "a store goes to another field": (next(k for k in range(ends, 0, -1) if code[k][0] == 0x7b), lambda r: (*r[:2], r[2] - 8, r[3])),
            "the account flags are not checked": (next(k for k, r in enumerate(code) if r[0] == 0x55 and r[3] == 0x100ff), lambda r: (0xbf, 0x22, 0, 0)),
        }
        for what, (k, change) in changes.items():
            with self.subTest(what):
                bad = with_row(build, k, change(code[k]))
                self.assertNotEqual(bad.elf, build.elf)
                with self.assertRaises(Unproved):
                    prove_bytes(bad)

    def test_the_short_division_at_the_edges(self):
        build, rng = compile_program(CURVE, optimize=True), random.Random(7)
        for core in build.cores:
            top_a, top_b, top_c = core.most
            self.assertTrue(in_reach(core.wide, *core.most))
            pick = lambda top: rng.choice((1, top, max(top - 1, 1), rng.randrange(1, top + 1), 1 << rng.randrange(top.bit_length() - 1), min(top, (1 << CUT) - 1)))
            for _ in range(6000):
                c = pick(top_c)
                a, b = (pick(top_a), min(rng.choice((0, c, rng.randrange(c + 1))), top_b)) if core.wide else (
                    min(rng.choice((0, c, rng.randrange(c + 1))), top_a), pick(top_b))
                m = Machine(build.elf, None)
                for r, v in zip(core.regs, (a, b, c, b >> CUT, (c >> CUT) + rng.choice((1, 2)))):
                    m.reg[r] = v
                m.run(core.start, (core.end,))
                self.assertEqual(m.reg[core.regs[0]], a * b // c, (core, a, b, c))

    def test_a_test_counts_only_when_its_numbers_are_in_range(self):
        """x + y <= 100 shows nothing by itself, because x + y may wrap around to a small number."""
        atoms = Atoms()
        x, y = atoms.get("load", 0), atoms.get("load", 8)
        both = {**x, **y}
        path = object.__new__(program_tight.Path)
        path.atoms, path.divided, path.shifted = atoms, {}, ()
        test = lambda shows, fits: program_tight.Test(0, 0, 0, True, "slow", shows, fits)
        limit = test([program_tight.most(both, 100)], [(both, 0, U64)])
        self.assertEqual(path.learn([limit])[2], [limit])
        no_wrap = test([program_tight.most(both, U64)], [(x, 0, U64), (y, 0, U64)])
        known, _, left = path.learn([limit, no_wrap])
        self.assertEqual((left, known.upper(x)), ([], 100))

    def test_what_it_cannot_plan_keeps_the_other_fast_code(self):
        for body in ("a.p = a.p * 3;", "require x != y; a.p = x;", "let z = a.p; a.p = a.q; a.q = z;"):
            with self.subTest(body):
                build, planned = self.planned(ONE % body)
                self.assertEqual(planned, 0)
                ins, at = fields(build.program)
                self.assertIsNone(self.run_both(build, ins, {f: 10**7 + i for i, f in enumerate(at.values())}))
        self.assertTrue(issubclass(Leave, Exception))


if __name__ == "__main__":
    unittest.main()
