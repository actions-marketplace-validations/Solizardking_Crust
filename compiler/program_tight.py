"""The tightest code for a ``fast instruction``. Used by ``crust program --optimize`` before ``program_fast``.

A fast instruction may give up and start over in the ordinary code as long as it has written nothing. So this
pass does not follow the source line by line. It reads the source as a list of conditions and final values,
all of them whole numbers, and is free to choose how to get there:

- **Fewer checks.** A condition that others already imply is dropped. Several limits become one test of the
  combined bits, and ``x > 0`` joins the overflow check of a sum that x goes into.
- **Shorter sums.** A sum is built from values that are needed anyway.
- **Cheaper division.** A product that fits 64 bits is divided directly. Otherwise the quotient is guessed
  from the top bits and corrected once, as in ``program_fast``.
- **No wasted moves.** ``program_order`` orders the steps so that a value is overwritten by its last use.

It handles a common shape only and raises ``Leave`` for the rest. A version is used only if its tests settle every
condition, and a test counts only once the numbers it compares are known to be in range (``Path.learn``). Nothing
here has to be trusted, though: ``verify/program.py`` proves the final bytes against the source.
"""
from dataclasses import dataclass, field
from fractions import Fraction
from itertools import chain, combinations, islice, product
from math import ceil

from . import ast_nodes as A
from . import phase_timing
from .program import Assign, Field, IfStmt, Require, Send, data_size
from .program_fast import FLIP, HEADER, JUMP, KINDS, LAMPORTS, NOT, RSH, SPARE, U64, Leave, header, imm
from .program_order import CUT, Atoms, Graph, Order, alone, fixed, in_reach, name, plus, whole
from .sbpf_finance_wide import ADDI, JNE, JNEI, LDX

SIGNED = {"<": 0xcd, ">=": 0x7d}
TOP = 50                               # the combined test asks for numbers below 2^50
FEW, PART = (1 << 37) - 1, (1 << 30) - 1  # other limits for a number: its own, or that of a share of it
SIGN = 1 << 63
PATIENCE = 20                          # versions without progress before the search stops
CHOICES = 6000                         # ways to limit the numbers that are looked at
COST = {"": 0, "few": 2, "or": 1, "share": 1}  # about one more test each; the first "or" also needs a shift


class Known:
    """Facts: sums that are not negative. A fact about one atom is a limit for it, and all limits are used together. Of the
    other facts, one at a time is used. ``shifted``: see ``Path.shifted``."""

    def __init__(self, atoms, facts=(), shifted=()):
        self.atoms, self.facts, self.sums, self.shifted = atoms, list(facts), [], shifted
        self.most, self.least = {a: U64 - k for a, k in shifted}, {a: -k for a, k in shifted}
        for f in self.facts:
            parts = [(a, c) for a, c in f.items() if a]
            if len(parts) != 1:
                self.sums.append(f)
                continue
            (a, c), = parts
            if c < 0:
                self.most[a] = min(f.get(0, 0) // -c, self.most.get(a, U64))
            else:
                self.least[a] = max(-(f.get(0, 0) // c), self.least.get(a, 0))
        self.seen = atoms.lows.setdefault((name(self.most), name(self.least)), {})

    def more(self, facts):
        return Known(self.atoms, self.facts + [f for f in facts if f not in self.facts], self.shifted)

    def but(self, fact):
        return Known(self.atoms, [f for f in self.facts if f != fact], self.shifted)

    def low(self, p):
        """A number that p cannot be below, from the limits alone."""
        key = frozenset(p.items())
        if key not in self.seen:
            self.seen[key] = self.find_low(p)
        return self.seen[key]

    def find_low(self, p):
        made = [a for a in p if a and self.atoms.what[a][0] != "load"]
        if not made:
            return sum(c * (1 if not a else self.least.get(a, 0) if c > 0 else self.most.get(a, U64)) for a, c in p.items())
        top = max(made)  # what it is made from has lower numbers
        c, rest = p[top], {a: v for a, v in p.items() if a != top}
        options = [plus(rest, whole(c * (self.least.get(top, 0) if c > 0 else self.most.get(top, U64))))]
        kind, *of = self.atoms.what[top]
        if kind == "div":
            share = {a: Fraction(v, of[1]) for a, v in of[0]}
            options.append(plus(rest, share if c < 0 else plus(share, {0: Fraction(1 - of[1], of[1])}), c))
        elif c < 0:  # a * b / c is at most the operand that is not known to be within c
            options.append(plus(rest, dict(of[0] if of[3] else of[1]), c))
        return max(map(self.low, options))

    def lower(self, p):
        return ceil(max([self.low(p)] + [self.low(plus(p, f, -1)) for f in self.sums]))

    def upper(self, p):
        return -self.lower(plus({}, p, -1))

    def sure(self, p):
        """p >= 0"""
        return self.low(p) >= 0 or any(self.low(plus(p, f, -1)) >= 0 for f in self.sums)


def most(p, limit):
    """The fact p <= limit."""
    return plus(whole(limit), p, -1)


# --- one version of the code ---------------------------------------------

@dataclass
class Test:
    """Go to ``label`` if the condition holds. ``b`` is a node, or a constant if ``inside``."""
    code: int
    a: int
    b: int
    inside: bool
    label: str
    shows: list          # facts, if the program does not go there
    fits: list           # (sum, least, most): the ranges in which the test shows them
    near: tuple = ()     # (limit, node): when the test hits, compare this node with the limit
    late: bool = False   # only after every other test


def ask(g, op, x, y, label, shows, fits=None, signed=False):
    """A test that goes to ``label`` if x op y, for two sums."""
    k = fixed(y)
    inside = k is not None and imm(k)
    code = SIGNED[op] if signed else JUMP[op]
    return Test(code ^ 8 if inside else code, g.value(x), k if inside else g.value(y), inside, label, shows,
                fits or [(x, 0, U64), (y, 0, U64)])


class Path:
    """One version of the code: what it computes, tests and stores."""

    def __init__(self, plan, known, graph):
        self.plan, self.atoms, self.known, self.graph = plan, plan.atoms, known, graph
        self.tests, self.stores, self.divided, self.guards = [], [], {}, {}
        self.when, self.early, self.undo = "", None, None
        # ((atom, k), ...): numbers whose sum with k is tested in their place. That sum may wrap. All arithmetic is modulo
        # 2^64, so until the tests show otherwise, such an atom stands for a number from -k to 2^64 - 1 - k.
        self.shifted = ()

    def shape(self):
        """Equal for two versions that would lead to the same code."""
        return (tuple(self.graph.nodes), self.when, tuple(self.stores), tuple((t.code, t.a, t.b, t.label, t.near) for t in self.tests))

    # tests
    def encode(self, e, label, exact=False):
        """Leave for ``label`` unless e >= 0. That may refuse a few inputs too many, except if ``exact``."""
        known, ways = self.known.but(e), []

        def attempt(build):
            """Note what this way costs, with a test for every sum in it that could overflow."""
            g, before, facts, wraps = self.graph.copy(), len(self.graph.nodes), known, []
            tests = build(g)
            for t in tests:
                for p, low, high in t.fits:
                    if facts.lower(p) < low or facts.upper(p) > high != U64:
                        return
                    if facts.upper(p) > high and p not in wraps:
                        wraps.append(p)
                facts = facts.more(t.shows) if len(tests) > 1 else facts
            cost = len(g.nodes) - before + sum(2.5 if t.near else 2 for t in tests) + 2 * len(wraps)
            ways.append((cost, len(ways), g, tests, wraps))
        have = [dict(m) for m in self.graph.made if fixed(dict(m)) is None] + self.graph.have + [{a: 1} for a in e if a]
        have = {name(h): h for h in have}
        for h in have.values():
            m = fixed(plus(h, e, -1))
            if m is not None and m >= 0:  # h >= m
                if known.sure(h):
                    attempt(lambda g: [ask(g, "==", h, {}, label, [e]) if m == 1 else ask(g, "<", h, whole(m), label, [e])])
                elif not exact and imm(m):
                    attempt(lambda g: [ask(g, "<", h, whole(m), label, [e, most(h, SIGN - 1)], [(h, -SIGN, U64)], True)])
            m = fixed(plus(h, e))
            if m is not None and m >= 0:  # h <= m
                attempt(lambda g: [ask(g, ">", h, whole(m), label, [e])])
                v = self.graph.made.get(name(h))
                shift, again = ("imm", RSH, v, CUT), ("again", (self.graph.early or 0) + CUT // 8, v)
                if v is not None and not imm(m) and (shift in self.graph.known or again in self.graph.known):
                    top, reach = (shift, U64) if shift in self.graph.known else (again, (1 << CUT + 32) - 1)
                    # compare the top bits first, and all of it only near the limit
                    attempt(lambda g: [Test(JUMP[">="] ^ 8, g.node(*top), m >> CUT, True, label, [e], [(h, 0, reach)], (m, v))])
            y = plus(h, e, -1)  # h >= y, or h > y - 1
            if name(y) in have and y != h:
                attempt(lambda g: [ask(g, "<", h, y, label, [e])])
            y = plus(y, whole(-1))
            if name(y) in have and y != h:
                if not exact and known.upper(y) < SIGN:
                    attempt(lambda g: [ask(g, ">=", y, h, label, [e, most(h, SIGN - 1)], [(y, 0, SIGN - 1), (h, -SIGN, U64)], True)])
                else:
                    attempt(lambda g: [ask(g, ">=", y, h, label, [e])])
        if not exact and (not ways or min(w[0] for w in ways) > 4):
            self.leftover(e, have.values(), attempt, label)
        if not ways:
            raise Leave
        _, _, self.graph, tests, wraps = min(ways, key=lambda w: w[:2])
        self.tests += tests
        for p in wraps:
            self.wraps(p)

    def leftover(self, e, have, attempt, label):
        """e = held - (a sum) - m: take the sum away one stored value at a time, and look at what is left."""
        final = [p for _, p in self.plan.main.final if fixed(p) is None]
        for a in [a for a in e if a and e[a] == 1 and self.atoms.what[a][0] == "load"]:
            held = {a: 1}
            owed = plus(held, e, -1)
            for chosen in chain.from_iterable(combinations([p for p in final if a not in p], n) for n in range(1, 5)):
                left = held
                for p in chosen:
                    left = plus(left, p, -1)
                m = fixed(plus(left, e, -1))
                if m is None or m < 0 or not imm(m):
                    continue

                def build(g):
                    v = g.value(held)
                    for p in chosen:
                        v = g.node("sub", v, g.value(p))
                    return [Test(SIGNED["<"] ^ 8, v, m, True, label, [e, most(left, SIGN - 1)], [(left, -SIGN, U64)])]
                attempt(build)
            for h in have:  # or take one value away, and see that it did not borrow
                m, left = fixed(plus(owed, h, -1)), plus(held, h, -1)
                if m is not None and m >= 0 and imm(m) and h != held:
                    attempt(lambda g: [ask(g, "<", held, h, label, [left]), ask(g, "<", left, whole(m), label, [e])])

    def wraps(self, p):
        """Test the addition in p that could overflow: the one that its large number joins."""
        g, a = self.graph, self.plan.joiner(p, self.known)
        if a is None:
            raise Leave
        v, large = g.value(p), g.value({a: 1})
        while g.nodes[v][0] == "sub":
            v = g.nodes[v][1]
        if g.nodes[v][0] != "add" or large not in g.nodes[v][1:]:
            raise Leave
        other = next(w for w in g.nodes[v][1:] if w != large)
        if g.nodes[other][0] == "load":  # either will do: the one that is read more often
            uses = [*self.plan.main.lets, *(q for _, q in self.plan.main.final)]
            other = g.value({max((sum(b in q for q in uses), b) for b in p if b)[1]: 1})
        total, part = self.sum_of(v), self.sum_of(other)
        self.tests.append(Test(JUMP["<"], v, other, False, self.plan.slow, [most(total, U64)], [(part, 0, U64), (plus(total, part, -1), 0, U64)]))

    def sum_of(self, v):
        kind, value = self.graph.nodes[v][:2]
        return whole(value) if kind == "const" else next(dict(k) for k, w in self.graph.made.items() if w == v)

    # what the tests show
    def in_range(self, ranges, known, ready):
        return all(ready.issuperset(set(p) - {0}) and known.lower(p) >= low and known.upper(p) <= high for p, low, high in ranges)

    def learn(self, tests, known=None, ready=frozenset()):
        """(known, ready, tests that do not count) after these tests. A test counts only once the numbers it compares are
        known to be in range, so none can rest on its own result. ``ready``: the atoms that the code computes exactly."""
        known, tests, count = known or Known(self.atoms, (), self.shifted), list(tests), None
        while count != (len(tests), len(ready)):
            count = len(tests), len(ready)
            for a in set(range(1, len(self.atoms.what))) - ready:
                kind, *of = self.atoms.what[a]
                if kind == "load" or kind == "div" and self.in_range([(dict(of[0]), 0, U64)], known, ready):
                    ready = ready | {a}
                elif a in self.divided:
                    x, y, z, high = self.divided[a]
                    if self.in_range([(x, 0, high[0]), (y, 0, high[1]), (z, 1, high[2])], known, ready):
                        ready = ready | {a}
                        known = known.more([{a: 1, **whole(-(known.lower(x) * known.lower(y) // known.upper(z)))}])
            for t in [t for t in tests if self.in_range(t.fits, known, ready)]:
                tests.remove(t)
                known = known.more(t.shows)
            known = known.more([{a: 1} for a, _ in self.shifted if known.sure({a: 1})])
        return known, ready, tests

    def settles(self, part, tests, known=None, ready=frozenset()):
        """Do these tests settle all conditions, and are the values to store exact?"""
        known, ready, left = self.learn(tests, known, ready)
        exact = all(ready.issuperset(set(p) - {0}) for p in [*(p for p, _ in part.need), *(p for _, p in part.final)])
        return exact and not left and all(map(known.sure, [*(p for p, _ in part.need), *({a: 1} for a, _ in self.shifted)]))

    def guard(self, passed=(), before=None):
        """For every quotient, the tests that keep its divisor from being zero. They come first. None: these tests do not.
        ``passed``: tests that were made earlier. ``before``: the path that this one continues, which knows its quotients."""
        for q, (_, _, c, _) in self.divided.items():
            v = self.graph.made.get(((q, 1),))
            if v is None and before:
                v = before.graph.made.get(((q, 1),))
            if v is None:
                continue

            def enough(tests):
                known, ready, _ = self.learn([*passed, *tests])
                return self.in_range([(c, 1, U64)], known, ready)
            loads = self.atoms.loads(c)
            tests = [t for t in self.tests if any(loads & set(f) for f in t.shows) and not self.rests(t, v)]
            if enough(tests):
                for t in list(tests):
                    fewer = [s for s in tests if s is not t]
                    if enough(fewer):
                        tests = fewer
                self.guards[v] = tests
            else:
                self.guards[v] = None

    def rests(self, t, v):
        """Does this test need node v?"""
        stack = [t.a] + ([] if t.inside else [t.b]) + ([t.near[1]] if t.near else [])
        while stack:
            w = stack.pop()
            if w == v:
                return True
            stack += self.graph.inputs(w)
        return False


# --- one instruction -----------------------------------------------------

@dataclass
class Part:
    """What a stretch of the source asks for."""
    memory: dict = field(default_factory=dict)     # {offset: the sum that is there now}
    need: list = field(default_factory=list)       # [(sum that must not be negative, "fits", "send" or an error code)]
    lets: list = field(default_factory=list)       # sums that have a name, or go into a division
    divisions: dict = field(default_factory=dict)  # {quotient atom: (a, b, c, wide)}
    final: list = ()                               # [(offset, sum)] for everything that changes


class Plan:
    """One fast instruction. ``tests`` is what the dispatcher checks before ``emit``."""

    def __init__(self, gen, ins, slow, writable_signers=frozenset()):
        self.gen, self.ins, self.slow, self.tests = gen, ins, slow, header(ins, writable_signers)
        self.atoms, self.at, at = Atoms(), {}, 8
        for n, kind, typ in ins.accounts:
            if kind not in KINDS:
                raise Leave
            self.at[n] = at
            at += HEADER + (data_size(ins, kind, typ) + 7 & ~7) + SPARE
        self.ix = at + 8
        if self.ix + ins.size + 32 > 32767:
            raise Leave
        self.types = {n: t for n, _, t in ins.accounts}
        self.same, self.tail, self.main = [], None, Part()
        self.part = self.main
        env = {n: ("key", self.ix + ins.arg_offset(n)) if t == "key" else self.load(self.ix + ins.arg_offset(n)) for n, t in ins.args}
        env.update({n: ("key", self.at[n] + 8) for n, _, t in ins.accounts if not t})
        self.accounts()
        self.read(ins.body, env)
        if self.tail:
            _, then, env, _ = self.tail
            self.part = self.inside = Part(dict(self.main.memory), [], list(self.main.lets), dict(self.main.divisions))
            self.read(then, env)
        self.codes = self.solve()

    # --- the source as conditions and final values ---
    def load(self, off):
        return self.part.memory.setdefault(off, self.atoms.get("load", off))

    def accounts(self):
        """``same``: [(offsets that hold the same word, that word or ("load", offset))]."""
        program, typed = self.ix + self.ins.size, [(self.at[n], t) for n, _, t in self.ins.accounts if t]
        for n, kind, _ in self.ins.accounts:
            if kind == "payer":
                self.same += [((self.at[n] + 40 + k,), 0) for k in range(0, 32, 8)]
        self.same += [((at + HEADER,), typ.tag) for at, typ in typed]
        for k in range(0, 32, 8):
            ours = tuple(at + 40 + k for at, typ in typed if not typ.owner)
            if ours:
                self.same.append((ours, ("load", program + k)))
            self.same += [((at + 40 + k,), int.from_bytes(typ.owner[k:k + 8], "little")) for at, typ in typed if typ.owner]

    def place(self, n):
        return self.at[n.account] + (LAMPORTS if n.name == "lamports" else 8 if n.name == "address"
                                     else HEADER + self.types[n.account].offset(n.name))

    def must(self, p, why="fits"):
        if fixed(p) is None:
            self.part.need.append((p, why))
        elif fixed(p) < 0:
            raise Leave

    def total(self, a, b):
        p = plus(a, b)
        self.must(most(p, U64))
        return p

    def rest(self, a, b):
        p = plus(a, b, -1)
        self.must(p)
        return p

    def value(self, n, env):
        if isinstance(n, A.IntLit):
            return whole(n.value)
        if isinstance(n, A.Ident):
            if n.name == "U64_MAX":
                return whole(U64)
            if not isinstance(env[n.name], dict):
                raise Leave
            return env[n.name]
        if isinstance(n, Field):
            if n.typ == "key" or self.types[n.account] is None and n.name != "lamports":
                raise Leave
            if n.name == "available":
                return self.rest(self.load(self.at[n.account] + LAMPORTS), whole(self.types[n.account].reserve))
            return self.load(self.place(n))
        if isinstance(n, A.BinOp) and n.op in "+-/":
            a, b = self.value(n.left, env), self.value(n.right, env)
            if n.op != "/":
                return self.total(a, b) if n.op == "+" else self.rest(a, b)
            k = fixed(b)
            if not k or not imm(k) or fixed(a) is not None:
                raise Leave
            for smaller in range(k // 2, 1, -1):  # x / 200 is x / 100 / 2
                if k % smaller == 0 and ("div", name(a), smaller) in self.atoms.number:
                    return self.atoms.get("div", name(self.atoms.get("div", name(a), smaller)), k // smaller)
            return self.atoms.get("div", name(a), k)
        if isinstance(n, A.Call):
            args = [self.value(a, env) for a in n.args]
            if n.name == "muldiv":
                return self.muldiv(*args)
            fn = self.gen.program.functions.get(n.name)
            if fn is None or fn.body.tail is None or n.name in ("trap", "assert", "old"):
                raise Leave
            inner = {p: v for (p, _), v in zip(fn.params, args)}
            for s in fn.body.stmts:
                if not isinstance(s, A.Let):
                    raise Leave
                inner[s.name] = self.value(s.expr, inner)
            return self.value(fn.body.tail, inner)
        raise Leave

    def muldiv(self, a, b, c):
        plain = Known(self.atoms)
        if any(fixed(p) is not None for p in (a, b, c)) or plain.low(c) < 1:
            raise Leave
        wide = plain.low(c) >= 1 << 40
        inside = [plain.low(plus(c, p, -1)) >= 0 for p in (a, b)]
        if not any(inside):
            raise Leave
        if inside[0] == wide and inside[1] != wide or wide and not inside[1]:
            a, b = b, a  # b is within c if c is wide, and a is otherwise
        q = self.atoms.get("quotient", name(a), name(b), name(c), wide)
        self.part.divisions[alone(q)] = a, b, c, wide
        self.part.lets += [a, b, c]
        return q

    def condition(self, n, env, code):
        if isinstance(n, A.Call) and n.name in self.gen.program.functions:
            fn = self.gen.program.functions[n.name]
            if fn.body.stmts or fn.body.tail is None:
                raise Leave
            args = {p: self.value(a, env) for (p, _), a in zip(fn.params, n.args)}
            return self.condition(fn.body.tail, args, code)
        if isinstance(n, A.BinOp) and n.op == "&&":
            self.condition(n.left, env, code)
            return self.condition(n.right, env, code)
        if not isinstance(n, A.Compare):
            raise Leave
        if n.first.typ == "key":
            if [op for op, _ in n.ops] != ["=="] or self.tail:
                raise Leave
            a, b = (env[s.name][1] if isinstance(s, A.Ident) else self.place(s) for s in (n.first, n.ops[0][1]))
            self.same += [((a + k,), ("load", b + k)) for k in range(0, 32, 8)]
            return
        left = self.value(n.first, env)
        for op, right in n.ops:
            right = self.value(right, env)
            if op == "==":
                self.equal(left, right)
            elif op == "!=":
                raise Leave
            else:
                self.must(self.holds(op, left, right), code)
            left = right

    def equal(self, a, b):
        """Only a value in memory with a constant, before the ``if`` at the end."""
        for x, y in ((a, b), (b, a)):
            if not self.tail and self.lone(x) and fixed(y) is not None:
                self.same.append(((self.atoms.what[alone(x)][1],), fixed(y)))
                return
        raise Leave

    @staticmethod
    def holds(op, a, b):
        """The sum that is not negative exactly if a op b."""
        if op in ("<", "<="):
            op, a, b = FLIP[op], b, a
        return plus(plus(a, b, -1), whole(-(op == ">")))

    def read(self, body, env):
        env, part = dict(env), self.part
        for i, s in enumerate(body):
            if isinstance(s, A.Let):
                env[s.name] = self.value(s.expr, env)
                part.lets.append(env[s.name])
            elif isinstance(s, Require):
                self.condition(s.expr, env, s.code)
            elif isinstance(s, Assign):
                if s.target.typ == "key":
                    raise Leave
                part.memory[self.place(s.target)] = self.value(s.expr, env)
            elif isinstance(s, Send) and s.amount is not None and self.types[s.source]:
                held, target = self.at[s.source] + LAMPORTS, self.at[s.target] + LAMPORTS
                amount = self.value(s.amount, env)
                spare = self.rest(self.load(held), whole(self.types[s.source].reserve))
                self.must(plus(spare, amount, -1), "send")
                part.lets.append(amount)
                more = self.total(self.load(target), amount)
                part.memory[held], part.memory[target] = plus(self.load(held), amount, -1), more
            elif isinstance(s, IfStmt) and i == len(body) - 1 and not s.otherwise and not self.tail:
                c = s.cond
                if not isinstance(c, A.Compare) or len(c.ops) != 1 or c.first.typ == "key" or c.ops[0][0] in ("==", "!="):
                    raise Leave
                (op, right), = c.ops
                stay = self.holds(NOT[op], self.value(c.first, env), self.value(right, env))
                if fixed(stay) is not None:
                    raise Leave
                self.tail = stay, s.then, env, self.gen.asm.fresh("rare")
            else:
                raise Leave
        part.final = [(off, p) for off, p in part.memory.items() if p != self.atoms.get("load", off)]
        if not part.final:
            raise Leave

    def lone(self, p):
        """Is p just one value in memory?"""
        return alone(p) is not None and self.atoms.what[alone(p)][0] == "load"

    # --- choosing the checks ---
    def solve(self):
        """[(order, order behind the ``if``)] for the shortest code found. With two of them, the first one is for small
        products and tells which. Versions differ in which numbers they limit, how, and in which order they add."""
        split = next((q for q, d in self.main.divisions.items() if not d[3]), None) if self.ins.args else None
        self.after_split, codes, start = self.gen.asm.fresh("large") if split else None, [], None
        for plain in (split, None) if split else (None,):
            best, size, idle, seen = None, 0, 0, set()
            for path in self.versions(plain):
                if idle > PATIENCE:
                    break
                if path.shape() in seen:
                    continue
                seen.add(path.shape())
                try:
                    order = Order(self, path, start)
                    least = order.least()
                    if best and (least > int(size) or least == int(size) and not self.tail) or not path.settles(self.main, path.tests):
                        continue
                    idle += 1
                    if not order.run(self.after_split if plain else None):
                        continue
                    new, rare = order.size(), None
                    if self.tail:  # among equals, the one with the shorter way through the ``if``
                        rare = self.rare(path, order)
                        new += (order.size(self.tail[3]) + rare.size()) / (10 ** 3)
                    if not best or new < size:
                        best, size, idle = (order, rare), new, 0
                except Leave:
                    continue
            if best is None:
                raise Leave
            codes.append(best)
            start = best[0].states.get(self.after_split)
        return codes

    def versions(self, plain):
        """A path for every way to limit the numbers that costs about the least."""
        paths = self._versions(plain)
        while True:
            started = phase_timing.start()
            try:
                path = next(paths)
            except StopIteration:
                phase_timing.stop("tight.versions", started)
                return
            phase_timing.stop("tight.versions", started)
            yield path

    def _versions(self, plain):
        explicit, implicit = [p for p, why in self.main.need if why != "fits"], [p for p, why in self.main.need if why == "fits"]
        operands = [p for d in self.main.divisions.values() for p in d[:3]]
        loads = sorted(set().union(*map(self.atoms.loads, operands), {a for p in implicit for a in p if a and self.atoms.what[a][0] == "load"}))
        args, options, shares = range(self.ix + 8, self.ix + self.ins.size), [], {}
        for a in loads:
            shares[a] = next((w[2] for w in self.atoms.what[1:] if w[0] == "div" and w[1] == ((a, 1),)), None)
            beside = max([p.get(0, 0) for p in operands if a in p], default=0)
            options.append(["", *["few"] * (beside <= FEW), "or",  # a number next to a large constant is large too
                            *["share"] * (shares[a] is not None and self.atoms.what[a][1] in args)])

        def choices(i, cost, combined):
            """Every way to limit the numbers from i on for exactly this cost."""
            if i == len(options):
                yield from [()] * (not cost)
                return
            for way in options[i]:
                rest = cost - COST[way] - (way == "or" and not combined)
                if rest >= 0:
                    yield from ((way, *more) for more in choices(i + 1, rest, combined or way == "or"))
        least, ranked = 99, []
        for cost, choice in islice(((c, w) for c in range(2 * len(options) + 2) for w in choices(0, c, False)), CHOICES):
            if cost > least + 1:
                break
            how = {a: way for a, way in zip(loads, choice) if way}
            limits = [most({a: 1}, (1 << TOP) - 1 if way == "or" else FEW if way == "few" else PART * shares[a] + shares[a] - 1)
                      for a, way in how.items()]
            found = self.settle(limits, plain, explicit, implicit)
            if found:
                cost += len(found[1])
                least = min(least, cost)
                ranked.append((cost, len(ranked), how, limits, *found))
        ranked.sort(key=lambda r: r[:2])
        for cost, _, *found in ranked[:8]:
            if cost > ranked[0][0] + 1:
                break
            group = [a for a, way in found[0].items() if way == "or"]
            for turn, first, alias, when in product(range(2), group or [None], (False, True), ("first", "divided", "last") if self.tail else ("", "store")):
                try:
                    yield self.path(*found, shares, plain, [first] + [a for a in group if a != first] if group else [], alias, turn, when)
                except Leave:
                    pass

    def settle(self, limits, plain, explicit, implicit):
        """(largest operand of a plain product, conditions still to test) if these limits make every division exact and
        every condition can be tested, else None."""
        started = phase_timing.start()
        try:
            return self._settle(limits, plain, explicit, implicit)
        finally:
            phase_timing.stop("tight.settle", started)

    def _settle(self, limits, plain, explicit, implicit):
        bare, limit = Known(self.atoms, limits), None
        for q, (a, b, c, wide) in self.main.divisions.items():
            known = bare.more(explicit)
            if q == plain:
                limit = U64 // max(known.upper(b), 1)
                if limit < 1 << 10:
                    return None
                bare = bare.more([most(a, limit)])
            elif known.upper(c) > U64 or not in_reach(wide, known.upper(a), known.upper(b), known.upper(c)):
                return None
        left = []
        for e in explicit:  # what it takes away could wrap and fool the test, and then e must not be the reason why not
            owed = {a: -c for a, c in e.items() if a and c < 0}
            named = any(self.lone({a: c for a, c in plus(h, e, -1).items() if a}) for h in self.main.lets)  # a named sum against one number
            if len(owed) < 2 or bare.upper(owed) < SIGN or named:
                continue
            if len(owed) > 2 or not all(self.lone({a: c}) for a, c in owed.items()):
                return None
            if most(owed, U64) not in left:
                left.append(most(owed, U64))
        known = bare.more(explicit)
        for p in implicit:
            if p not in left and not known.sure(p):
                if p.get(0, 0) == U64 and self.joiner(most(p, U64), known) is None:
                    return None
                left.append(p)
        return limit, left

    def joiner(self, total, known):
        """The one large number in a sum that is otherwise small."""
        loads = [a for a in total if a and total[a] == 1 and self.atoms.what[a][0] == "load"]
        for a in loads:
            if known.low(plus(whole(SIGN), plus(total, {a: 1}, -1), -1)) > 0:
                return a
        return loads[0] if len(loads) == 2 == len(total) else None

    def path(self, how, limits, limit, left, shares, plain, group, alias, turn, when):
        """One version, as a graph of steps. ``group``: the numbers limited by one test of their combined bits."""
        main, slow = self.main, self.slow
        explicit = [p for p, why in main.need if why != "fits"]
        known = Known(self.atoms, limits + explicit + left + ([most(main.divisions[plain][0], limit)] if plain else []))
        path = Path(self, known, Graph(self.atoms, [p for _, p in main.final] + main.lets, turn))
        path.when, path.graph.early = when, when == "store" or None
        for q in main.divisions:
            self.divide(path, main, q, limit if q == plain else None)
        if plain:
            a = main.divisions[plain][0]
            path.tests.append(ask(path.graph, ">", a, whole(limit), self.after_split, [most(a, limit)]))
        for p in left:
            if p.get(0, 0) == U64 and len(p) == 3 and all(c == -1 for a, c in p.items() if a):
                path.graph.value(most(p, U64))  # a sum that is tested anyway is worth building on
        for p in [*main.lets, *(p for _, p in main.final)]:
            if fixed(p) is None:
                path.graph.value(p)
        left, asked = list(left), list(dict.fromkeys(map(name, explicit)))
        for p in map(dict, list(asked)):  # x > 0 joins the overflow check of a sum with x in it
            x = plus(p, whole(1))
            for t in list(left):
                total = most(t, U64)
                y = plus(total, x, -1) if total != x else {max(x): 1} if len(x) == 2 and 0 not in x else {}
                if self.lone(y) and fixed(x) is None and name(p) in asked:
                    path.tests.append(ask(path.graph, "<=", total, y, slow, [t, plus(plus(total, y, -1), whole(-1))],
                                          [(y, 0, U64), (plus(total, y, -1), 0, U64)]))
                    left.remove(t)
                    asked.remove(name(p))
        for p in left:
            if p.get(0, 0) == U64:
                path.wraps(most(p, U64))
            else:
                path.encode(p, slow)
        for (a, way), fact in zip(how.items(), limits):
            if way == "few":
                path.tests.append(ask(path.graph, ">", {a: 1}, whole(FEW), slow, [fact]))
            elif way == "share":
                path.tests.append(ask(path.graph, ">", self.atoms.get("div", ((a, 1),), shares[a]), whole(PART), slow, [fact], [({a: 1}, 0, U64)]))
        for p in map(dict, asked):
            if not any(p != f and Known(self.atoms, limits + [f]).sure(p) for f in explicit):
                path.encode(p, slow)
        if group:
            g, v, sums = path.graph, None, []
            for a in group:
                p = {a: 1}
                if alias:  # a sum with a small constant that is there anyway can stand in for the number
                    p = next((q for q in main.lets if name(q) in g.made and 0 < (fixed(plus(q, p, -1)) or 0) < 1 << TOP - 1), p)
                    path.shifted += ((a, p[0]),) if 0 in p else ()
                sums.append(p)
                v = g.value(p) if v is None else g.node("or", v, g.value(p))
            path.tests.append(Test(JNEI, g.node("imm", RSH, v, TOP), 0, True, slow, [most(p, (1 << TOP) - 1) for p in sums], [(p, 0, U64) for p in sums]))
        if self.tail:
            path.encode(self.tail[0], self.tail[3], exact=True)
            self.asks(path).late = when == "last"
        self.store(path, main)
        path.early = path.graph.early
        if when == "store":
            old = self.atoms.get("load", path.early) if path.early is not True else {}
            change = plus(dict(main.final).get(path.early, {}), old, -1)
            if not self.lone(change) or self.atoms.what[alone(change)][1] in dict(main.final):
                raise Leave  # nothing to gain, or no simple way to undo it
            path.undo = path.early, self.atoms.what[alone(change)][1]
        path.guard()
        return path

    def asks(self, path):
        """The test of the ``if`` at the end."""
        return next(t for t in path.tests if t.label == self.tail[3])

    @staticmethod
    def store(path, part):
        path.stores = [(off, path.graph.value(p) if fixed(p) is None or not imm(fixed(p)) else None, fixed(p)) for off, p in part.final]

    # --- division ---
    def divide(self, path, part, q, limit=None):
        """Tell the graph how to make quotient q. ``limit``: divide the plain product, for a first operand up to this."""
        a, b, c, wide = part.divisions[q]
        high = limit or path.known.upper(a), path.known.upper(b), path.known.upper(c)
        path.divided[q] = a, b, c, (*high[:2], U64) if limit else high
        final = part.final

        def top(g, p, most):
            """floor(p / 2^24), straight from memory if p is there."""
            if self.lone(p) and most < 1 << CUT + 32:
                return g.node("part", self.atoms.what[alone(p)][1] + CUT // 8)
            return g.node("imm", RSH, g.value(p), CUT)

        def make(g):
            if limit:
                return g.node("div", g.node("mul", g.value(b), g.value(a)), g.value(c))
            x = top(g, b, high[1])
            if not wide:
                return g.node("small", g.value(a), g.value(b), g.value(c), x, high)
            k = c.get(0, 0)
            rest = plus(c, whole(k), -1)
            if k >> CUT and imm((k >> CUT) + 2) and g.simple(rest):
                off = next((o for o, p in final if p == rest), None)
                if g.early and off is not None and high[2] < 1 << CUT + 32:  # store it now, and let the read skip the low bits
                    g.early = off
                    z = g.node("again", off + CUT // 8, g.value(rest))
                else:
                    z = g.node("imm", RSH, g.value(rest), CUT)
                z = g.node("imm", ADDI, z, (k >> CUT) + 2)
            else:
                z = g.node("imm", ADDI, g.node("imm", RSH, g.value(c), CUT), 1)
            return g.node("wide", g.value(a), g.value(b), g.value(c), x, z, high)
        path.graph.makers = {**path.graph.makers, q: make}

    # --- the part behind the ``if`` ---
    def rare(self, path, order):
        """The code behind the ``if``, from the registers at its test. What is left of the main tests comes first. Then
        every condition in there fails with its own error code, so they keep the order of the source."""
        label, part, graph = self.tail[3], self.inside, path.graph.copy()
        at = next(k for k, i in enumerate(order.order) if order.todo[i][0] == "test" and order.todo[i][1].label == label)
        passed = [order.todo[i][1] for i in order.order[:at] if order.todo[i][0] == "test"]
        inside = plus(whole(-1), self.tail[0], -1)
        new = Path(self, path.known.more([inside]), graph)
        new.tests, new.divided, new.shifted = [t for t in path.tests if t.label != label and t not in passed], dict(path.divided), path.shifted
        # Only these values cost nothing: what is in a register now, or is needed here anyway.
        now = {order.node_of(k) for k in order.states[label]}
        anyway = now | {v for t in path.tests if t.label != label for v in order.inputs(("test", t))} | {v for _, v, _ in path.stores}
        stack = list(anyway - {None})
        while stack:
            more = set(graph.inputs(stack.pop())) - anyway
            anyway |= more
            stack += more
        graph.made = {k: v for k, v in graph.made.items() if v in anyway and (v in now or graph.nodes[v][0] not in ("small", "wide", "div"))}
        graph.have = graph.have + [p for p in part.lets if fixed(p) is None]
        steps = []  # (condition, its test)
        for p, why in part.need:
            for q in [q for q in part.divisions if q in p and q not in new.divided]:
                self.reach(new, part.divisions[q])
                self.divide(new, part, q)
                a, b, c, _ = part.divisions[q]
                new.known = new.known.more([{q: 1, **whole(-(new.known.lower(a) * new.known.lower(b) // max(new.known.upper(c), 1)))}])
                new.graph.value({q: 1})
            if new.known.sure(p):
                steps.append((p, None))
                continue
            if why in ("fits", "send"):
                raise Leave
            new.encode(p, self.gen.error(why), exact=True)
            steps.append((p, next(t for t in new.tests if p in t.shows and t.label == self.gen.error(why))))
            steps[-1][1].late = True
            new.known = new.known.more([p])
        self.store(new, part)
        # The same check as for the main path, but here the order of the conditions counts too.
        known, ready, left = new.learn([t for t in path.tests if t.label != label])
        if left or not new.in_range(self.asks(path).fits, known, ready):
            raise Leave
        known = known.more([inside])
        restarts = [t for t in new.tests if t.label == self.slow]
        if not new.settles(self.main, restarts, known, ready):
            raise Leave
        known, ready, _ = new.learn(restarts, known, ready)
        for p, t in steps:
            if t and not new.in_range(t.fits, known, ready):
                raise Leave
            known, ready, _ = new.learn([], known.more(t.shows if t else []), ready)
            if not known.sure(p) or not ready.issuperset(set(p) - {0}):
                raise Leave
        if not new.settles(part, [], known, ready):
            raise Leave
        new.guard(passed, path)
        follow = Order(self, new, order.states[label])
        if not follow.run(None):
            raise Leave
        return follow

    def reach(self, path, division):
        """Limit what this division needs, before anything is written."""
        a, b, c, wide = division

        def fits(known):
            return known.upper(c) <= U64 and in_reach(wide, known.upper(a), known.upper(b), known.upper(c))
        if fits(path.known):
            return
        for _, p in self.main.final:
            large = any(a in q and q.get(0, 0) > FEW for a in p if a for q in self.main.lets)  # as in ``versions``
            if fixed(p) is None and not large and fits(path.known.more([most(p, FEW)])):
                path.known = path.known.more([most(p, FEW)])
                path.tests.append(ask(path.graph, ">", p, whole(FEW), self.slow, [most(p, FEW)]))
                return
        raise Leave

    # --- writing it out ---
    def emit(self):
        started = phase_timing.start()
        try:
            self._emit()
        finally:
            phase_timing.stop("emit.tight", started)

    def _emit(self):
        asm = self.gen.asm
        for left, right in self.same:
            if isinstance(right, tuple):
                asm.op(LDX, 3, 1, right[1])
            for off in left:
                asm.op(LDX, 2, 1, off)
                if isinstance(right, tuple):
                    asm.jmp(JNE, 2, 3, self.slow)
                elif imm(right):
                    asm.jmp(JNEI, 2, 0, self.slow, right)
                else:
                    self.gen.constant(3, right)
                    asm.jmp(JNE, 2, 3, self.slow)
        later = []
        for n, (order, rare) in enumerate(self.codes):
            if n:
                asm.label(self.after_split)
            names = {"undo": asm.fresh("undo"), self.tail and self.tail[3]: asm.fresh("rare")}
            order.emit(asm, later, names)
            if rare:
                def write(rare=rare, label=names[self.tail[3]]):
                    asm.label(label)
                    rare.emit(asm, later, {})
                later.append(write)
        for write in later:
            write()
