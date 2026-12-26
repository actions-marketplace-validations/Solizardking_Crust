"""Steps, their order, and registers: the second half of ``program_tight``.

``Graph`` turns sums and quotients into values that one instruction makes from others. ``Order`` searches for an order of
all steps in which a value is overwritten by its last use, so that nothing has to be moved or read twice.
"""
from dataclasses import dataclass

from . import phase_timing
from .program_fast import JUMP, RSH, U64, Leave, imm
from .sbpf_finance_wide import ADD, ADDI, DIV, EXIT, JA, LDX, MOV, MUL, ST, STX, SUB

LDXW, OR, LSH, DIVI = 0x61, 0x4f, 0x67, 0x37
CUT = 24  # the guess of a short division leaves out this many low bits: whole bytes, so memory can supply the rest
REGISTERS = (2, 3, 4, 5, 6, 7, 8, 9)
EFFORT, BREADTH = 500, 40  # how far the search for one order goes


# --- sums ----------------------------------------------------------------
# {atom number: factor}; 0 is the constant term. An atom is a value read from memory, or a quotient.

def plus(p, q, k=1):
    out = dict(p)
    for a, c in q.items():
        c = out.get(a, 0) + k * c
        if c:
            out[a] = c
        else:
            out.pop(a, None)
    return out


def whole(k):
    return {0: k} if k else {}


def fixed(p):
    """The value of a constant sum, else None."""
    return p.get(0, 0) if not p or len(p) == 1 and 0 in p else None


def name(p):
    return tuple(sorted(p.items()))


def alone(p):
    """The atom, if p is just one atom."""
    return next(iter(p)) if len(p) == 1 and 0 not in p and next(iter(p.values())) == 1 else None


class Atoms:
    """("load", offset), ("div", sum, constant) or ("quotient", a, b, c, wide), numbered so that parts come first."""

    def __init__(self):
        self.what, self.number, self.lows = [None], {}, {}

    def get(self, *key):
        if key not in self.number:
            self.number[key] = len(self.what)
            self.what.append(key)
        return {self.number[key]: 1}

    def sums(self, a):
        """The sums that atom a is made from."""
        kind, *made = self.what[a]
        return [] if kind == "load" else [dict(m) for m in (made[:1] if kind == "div" else made[:3])]

    def loads(self, p):
        """The values in memory that p is made from, not looking inside a quotient."""
        out = set()
        for a in p:
            if a:
                kind = self.what[a][0]
                out |= {a} if kind == "load" else self.loads(self.sums(a)[0]) if kind == "div" else set()
        return out


# --- values --------------------------------------------------------------

class Graph:
    """Values as nodes, each made by one instruction from others.

    ("load", offset), ("part", offset) for four bytes, ("const", value) and ("again", offset, node) for four bytes that
    were just stored; ("imm", code, node, constant); ("add" | "sub" | "mul" | "div" | "or", node, node);
    ("small", a, b, c, x, most) and ("wide", a, b, c, x, z, most), see ``Short``.
    """

    def __init__(self, atoms, have=(), turn=0):
        self.atoms, self.nodes, self.known, self.made, self.turn = atoms, [], {}, {}, turn
        self.have = [dict(h) for h in dict.fromkeys(map(name, have)) if fixed(dict(h)) is None]
        self.busy, self.makers, self.early = set(), {}, None

    def copy(self):
        g = Graph(self.atoms, (), self.turn)
        g.nodes, g.known, g.made, g.have = list(self.nodes), dict(self.known), dict(self.made), self.have
        g.makers, g.early = self.makers, self.early
        return g

    def node(self, *key):
        if key not in self.known:
            self.known[key] = len(self.nodes)
            self.nodes.append(key)
        return self.known[key]

    def simple(self, p):
        return alone(p) is not None or name(p) in self.made or p in self.have

    def value(self, p):
        """The node for a sum."""
        key = name(p)
        if key not in self.made:
            if key in self.busy:
                raise Leave  # it would need itself
            self.busy.add(key)
            try:
                self.made[key] = self.make(p)
            finally:
                self.busy.discard(key)
        return self.made[key]

    def make(self, p):
        k, a = fixed(p), alone(p)
        if k is not None:
            return self.node("const", k)
        if a is not None:
            kind, *made = self.atoms.what[a]
            if kind == "load":
                return self.node("load", made[0])
            return self.node("imm", DIVI, self.value(dict(made[0])), made[1]) if kind == "div" else self.makers[a](self)
        how, h, d = self.best(p, {})[1]
        if how != "const":
            return self.node(how, self.value(h), self.value(d))
        if imm(d):
            return self.node("imm", ADDI, self.value(h), d)
        return self.node("add", self.node("const", d % (U64 + 1)), self.value(h))

    def price(self, p, seen):
        """About how many new instructions it takes to make p."""
        key = name(p)
        if key in self.made:
            return 0
        if key in self.busy or len(self.busy) > 5:
            return 99
        if key not in seen:
            a = alone(p)
            self.busy.add(key)
            if fixed(p) is not None:
                seen[key] = 1
            elif a is None:
                seen[key] = self.best(p, seen)[0]
            else:
                kind = self.atoms.what[a][0]
                seen[key] = 1 if kind == "load" else 1 + self.price(self.atoms.sums(a)[0], seen) if kind == "div" else 12
            self.busy.discard(key)
        return seen[key]

    def best(self, p, seen):
        """(price, (how, one part, the other)) for a sum."""
        ways = []

        def way(how, h, d):
            cost = 1 + self.price(h, seen) + (self.price(d, seen) if how != "const" else 0 if imm(d) else 1)
            ways.append((cost, len(ways), how, h, d))
        single = [((a, 1),) for a in p if a and p[a] == 1]
        for key in dict.fromkeys([*self.made, *map(name, self.have), *single]):
            h = dict(key)
            if key in self.busy or h == p or fixed(h) is not None:
                continue
            d = plus(p, h, -1)
            if fixed(d) is not None:
                way("const", h, fixed(d))
            elif self.simple(d):
                way("add", h, d)
            elif self.simple(plus({}, d, -1)):
                way("sub", h, plus({}, d, -1))
        terms = sorted(((a, c) for a, c in p.items() if a), key=lambda t: (t[1] > 0, t[0]))  # what is taken away goes last
        k = p.get(0, 0)
        if k and terms and (len(terms) > 1 or terms[0][1] == 1):
            way("const", plus(p, whole(k), -1), k)
        elif len(terms) > 1:
            at = self.turn % len(terms)
            for a, c in terms[at:] + terms[:at]:
                left = plus(p, {a: 1}, -1 if c > 0 else 1)
                if any(v > 0 for b, v in left.items() if b):
                    way("add" if c > 0 else "sub", left, {a: 1})
                    break
        if not ways:
            raise Leave
        cost, _, *how = min(ways, key=lambda w: w[:2])
        return cost, how

    def leaf(self, v):
        return self.nodes[v][0] in ("load", "part", "const")

    def inputs(self, v):
        kind, *rest = self.nodes[v]
        if kind in ("load", "part", "const", "again"):
            return ()
        return (rest[1],) if kind == "imm" else rest[:4] if kind == "small" else rest[:5] if kind == "wide" else rest

    def spoiled(self, v):
        """The inputs whose registers are overwritten. The first one receives the result."""
        kind, *rest = self.nodes[v]
        if kind in ("load", "part", "const", "again"):
            return ()
        return (rest[1],) if kind == "imm" else (rest[0], rest[3]) if kind == "small" else (rest[0], *rest[3:5]) if kind == "wide" else rest[:1]


# --- the order -----------------------------------------------------------

class Order:
    """An order of the steps of one ``program_tight.Path``, and the registers for it."""

    def __init__(self, plan, path, start=None):
        self.plan, self.path, self.graph = plan, path, path.graph
        held = {self.node_of(k): r for k, r in (start or {}).items()}
        self.held = {v: r for v, r in held.items() if v is not None}
        self.steps()

    def inputs(self, step):
        if step[0] == "make":
            return self.graph.inputs(step[1])
        if step[0] == "test":
            t = step[1]
            return ([t.a] if t.inside else [t.a, t.b]) + ([t.near[1]] if t.near else [])
        return [] if step[2] is None else [step[2]]

    def steps(self):
        """Fills ``todo`` with ("make", node), ("test", test) and ("store", offset, node or None, constant), and ``before``
        with what has to come before each of them."""
        g, path, slow = self.graph, self.path, self.plan.slow
        wanted = set()
        stack = [v for t in path.tests for v in self.inputs(("test", t))] + [v for _, v, _ in path.stores if v is not None]
        while stack:
            v = stack.pop()
            if v not in wanted:
                wanted.add(v)
                if v not in self.held:
                    stack += g.inputs(v)
        steps = ([("make", v) for v in sorted(wanted) if not g.leaf(v) and v not in self.held]
                 + [("test", t) for t in path.tests] + [("store", *s) for s in path.stores])
        n, at = len(steps), {s[1]: i for i, s in enumerate(steps) if s[0] == "make"}
        tests = [i for i, s in enumerate(steps) if s[0] == "test"]
        before = [sum(1 << at[v] for v in set(self.inputs(s)) if v in at) for s in steps]
        exits = {slow, self.plan.after_split, self.plan.tail and self.plan.tail[3]}
        for i, s in enumerate(steps):
            if s[0] == "store":  # what it replaces has to be read before
                old = {g.known.get(("load", s[1])), g.known.get(("part", s[1] + CUT // 8))} - {None}
                before[i] |= sum(1 << j for j, t in enumerate(steps) if j != i and old & set(self.inputs(t)))
                if s[1] != path.early:  # nothing is written until every check that restarts has passed, except what can be undone
                    before[i] |= sum(1 << j for j in tests if steps[j][1].label in exits)
            elif s[0] == "make" and g.nodes[s[1]][0] == "again":
                before[i] |= next(1 << j for j, t in enumerate(steps) if t[:2] == ("store", path.early))
            elif s[0] == "make" and g.nodes[s[1]][0] in ("div", "small", "wide"):  # the divisor is not zero
                if path.guards.get(s[1]) is None:
                    raise Leave
                before[i] |= sum(1 << j for j in tests if steps[j][1] in path.guards[s[1]])
            elif s[0] == "test" and s[1].late:
                before[i] |= sum(1 << j for j in tests if j != i and not (steps[j][1].late and j > i))
        done, grew = 0, True
        while grew:
            more = done | sum(1 << i for i in range(n) if not before[i] & ~done and not done >> i & 1)
            grew, done = more != done, more
        if done != (1 << n) - 1:
            raise Leave  # two values change places, for example
        self.todo, self.before = steps, before

    def least(self):
        """The size without a single move or repeated read."""
        g = self.graph
        leaves = {v for s in self.todo for v in self.inputs(s) if g.leaf(v) and v not in self.held}
        return len(leaves) + sum({"small": 9, "wide": 8}.get(g.nodes[s[1]][0], 1) if s[0] == "make" else 1 for s in self.todo)

    # the same value in another graph, by what it computes
    def key_of(self, v):
        kind, *rest = self.graph.nodes[v]
        inputs = set(self.graph.inputs(v))
        if kind == "imm":
            return kind, rest[0], self.key_of(rest[1]), rest[2]
        return (kind, *(self.key_of(r) if inputs and isinstance(r, int) else r for r in rest))

    def node_of(self, key):
        kind, *rest = key
        if kind in ("load", "part", "const"):
            return self.graph.known.get(key)
        inner = [self.node_of(k) if isinstance(k, tuple) and k and isinstance(k[0], str) else k for k in rest]
        return None if None in inner else self.graph.known.get((kind, *inner))

    # search
    def run(self, split):
        """Find an order. ``split``: what the test with this label needs is shared with another path, so it comes first."""
        started = phase_timing.start()
        try:
            return self._run(split)
        finally:
            phase_timing.stop("order.run", started)

    def _run(self, split):
        n = len(self.todo)

        def lead(steps):
            """These steps, and what they need, come before all others."""
            first, more = 0, steps
            while more != first:
                first = more
                for i in range(n):
                    if first >> i & 1:
                        more |= self.before[i]
            self.before = [b if first >> i & 1 else b | first for i, b in enumerate(self.before)]
        rare = self.plan.tail and self.plan.tail[3]
        asks = {s[1].label: 1 << i for i, s in enumerate(self.todo) if s[0] == "test"}
        if split:
            lead(asks[split])
        if self.path.when in ("first", "divided") and rare in asks:
            lead(asks[rare] | sum(1 << i for i, s in enumerate(self.todo) if self.path.when == "divided" and s[0] == "make"
                                  and self.graph.nodes[s[1]][0] in ("div", "small", "wide")))
        self.users = {}
        for i, s in enumerate(self.todo):
            for v in self.inputs(s):
                self.users[v] = self.users.get(v, 0) | 1 << i
        held = frozenset(v for v in self.held if v in self.users)
        self.order = self.dive(held) or self.sweep(held)
        return self.assign() if self.order else None

    def moves(self, done, inside):
        """[(moves and repeated reads, registers gained, reads, step, registers in use after it)], best first. A check or
        a store that costs nothing now is never worse now, so then it is the only one."""
        out = []
        for i, s in enumerate(self.todo):
            if done >> i & 1 or self.before[i] & ~done:
                continue
            got = self.perform(i, done, inside)
            if got:
                after, cost, loads = got
                if s[0] != "make" and not cost and not loads:
                    return [(0, 0, 0, i, after)]
                out.append((cost, len(after) - len(inside), loads, i, after))
        return sorted(out, key=lambda m: m[:4])

    def dive(self, held):
        """The first order found that wastes nothing, going back a little where that fails."""
        full, seen = (1 << len(self.todo)) - 1, set()

        def search(done, inside, order):
            if done == full:
                return order
            if (done, inside) in seen or len(seen) > EFFORT:
                return None
            seen.add((done, inside))
            for cost, _, _, i, after in self.moves(done, inside):
                found = None if cost else search(done | 1 << i, after, (*order, i))
                if found:
                    return found
            return None
        return search(0, held, ())

    def sweep(self, held):
        """The order that wastes least, among the most promising ones after every step."""
        states = {(0, held): (0, ())}
        for _ in self.todo:
            grown = {}
            for (done, inside), (extra, order) in states.items():
                for cost, _, _, i, after in self.moves(done, inside):
                    key, new = (done | 1 << i, after), (extra + cost, (*order, i))
                    if key not in grown or new < grown[key]:
                        grown[key] = new
            states = dict(sorted(grown.items(), key=lambda g: (g[1][0], len(g[0][1]), g[1][1]))[:BREADTH])
        return min(states.values())[1] if states else None

    def perform(self, i, done, inside):
        """(registers in use after step i, moves and repeated reads it costs, reads) or None if it does not fit."""
        g, s, later = self.graph, self.todo[i], ~(done | 1 << i)
        inputs = set(self.inputs(s))
        loads = [v for v in inputs if v not in inside]
        now, cost = inputs.union(inside), sum(1 for v in loads if self.users[v] & done or v in self.held)
        room = s[0] == "test" and bool(s[1].near)
        if s[0] == "make":
            for v in self.target(s[1], later):
                if self.users.get(v, 0) & later:
                    room += 1
                    if g.leaf(v):
                        now.discard(v)  # read it again later
                    else:
                        cost += 1
            room += g.nodes[s[1]][0] in ("small", "again")
        while len(now) + room > len(REGISTERS):
            out = next((v for v in sorted(now) if g.leaf(v) and v not in inputs), None)
            if out is None:
                return None
            now.discard(out)
        after = {v for v in now if self.users.get(v, 0) & later}
        if s[0] == "make" and self.users.get(s[1], 0) & later:
            after.add(s[1])
        return frozenset(after), cost, len(loads)

    def target(self, v, later):
        """The inputs that step v overwrites; for a sum, whichever is not needed again."""
        kind, *rest = self.graph.nodes[v]
        if kind in ("add", "or", "mul") and self.users[rest[0]] & later and not self.users[rest[1]] & later:
            return rest[1],
        return self.graph.spoiled(v)

    # registers
    def assign(self):
        """``rows`` for the chosen order: (code, dst, src, offset, immediate), ("const", dst, value), ("label", name),
        ("jump", code, dst, src, immediate, label) or ("short", wide, registers, most)."""
        g, rows, done, stored, fresh = self.graph, [], 0, False, self.plan.gen.asm.fresh
        where = dict(self.held)  # {node, or ("copy", node): register}
        self.states, self.near = {}, []

        def needed(v, later):
            return self.users.get(v, 0) & later

        def take(later, keep):
            free = [r for r in REGISTERS if r not in where.values()]
            if free:
                return free[0]
            dead = [v for v in where if v not in keep and not needed(v, later)]
            return where.pop(dead[0] if dead else next(v for v in sorted(w for w in where if isinstance(w, int)) if g.leaf(v) and v not in keep))

        for i in self.order:
            s, now, later = self.todo[i], ~done, ~(done | 1 << i)
            keep = set(self.inputs(s))
            for v in self.inputs(s):
                if v not in where:
                    r, (kind, k) = take(now, keep), g.nodes[v]
                    rows.append(("const", r, k) if kind == "const" else (LDX if kind == "load" else LDXW, r, 1, k, 0))
                    where[v] = r
            if s[0] == "test":
                t = s[1]
                fail = "undo" if stored and t.label == self.plan.slow else t.label
                if t.near:
                    busy = {r for v, r in where.items() if needed(v, now)}
                    free = next((r for r in REGISTERS if r not in busy), None)
                    if free is None:
                        return None
                    where, close, back = {v: r for v, r in where.items() if r != free}, fresh("near"), fresh("back")
                    rows += [("jump", t.code, where[t.a], 0, t.b, close), ("label", back)]
                    self.near.append((close, back, free, t.near[0], where[t.near[1]], fail))
                else:
                    rows.append(("jump", t.code, where[t.a], 0 if t.inside else where[t.b], t.b if t.inside else 0, fail))
                self.states[t.label] = {self.key_of(v): r for v, r in where.items()}
            elif s[0] == "store":
                _, off, v, k = s
                stored = stored or off == self.path.early
                rows.append((ST, 1, 0, off, k) if v is None else (STX, 1, where[v], off, 0))
            elif g.nodes[s[1]][0] == "again":
                where[s[1]] = take(now, keep)
                rows.append((LDXW, where[s[1]], 1, g.nodes[s[1]][1], 0))
            else:
                self.compute(s[1], rows, where, keep, later, needed, take)
            done |= 1 << i
        self.rows = rows
        return self

    def compute(self, v, rows, where, keep, later, needed, take):
        """One instruction, or a short division. Copies an input first if something still needs it."""
        g = self.graph
        kind, *rest = g.nodes[v]
        spoiled, regs = self.target(v, later), {w: where[w] for w in self.graph.inputs(v)}
        for w in spoiled:
            if needed(w, later) and not g.leaf(w):
                regs[w] = take(later, keep)
                rows.append((MOV, regs[w], where[w], 0, 0))
            else:
                del where[w]
            where["copy", w] = regs[w]
            keep.add(("copy", w))
        d = regs[spoiled[0]]
        if kind == "imm":
            code, _, k = rest
            if code == DIVI and k & k - 1 == 0:
                code, k = RSH, k.bit_length() - 1
            rows.append((code, d, 0, 0, k))
        elif kind in ("small", "wide"):
            z = regs[rest[4]] if kind == "wide" else take(later, keep)
            rows.append(("short", kind == "wide", (*(regs[w] for w in rest[:4]), z), rest[-1]))
        else:
            other = rest[1] if rest[0] == spoiled[0] else rest[0]
            rows.append(({"add": ADD, "sub": SUB, "mul": MUL, "div": DIV, "or": OR}[kind], d, regs[other], 0, 0))
        for w in spoiled:
            where.pop(("copy", w), None)
        where[v] = d

    def size(self, until=None):
        """Instructions, counting a short division as all of its own. ``until``: only up to the jump to this label."""
        n = 0
        for r in self.rows:
            n += 9 - r[1] if r[0] == "short" else r[0] != "label"
            if until and r[0] == "jump" and r[5] == until:
                break
        return n

    def emit(self, asm, later, rename):
        """Write the rows. Code that seldom runs is added to ``later``. ``rename`` gives labels their final names."""
        gen = self.plan.gen
        for r in self.rows:
            if r[0] == "const":
                gen.constant(r[1], r[2])
            elif r[0] == "jump":
                asm.jmp(r[1], r[2], r[3], rename.get(r[5], r[5]), r[4])
            elif r[0] == "label":
                asm.label(r[1])
            elif r[0] == "short":
                gen.cores.append(emit_short(asm, *r[1:]))
            else:
                asm.op(*r)
        asm.op(EXIT)

        def rest():
            for label, back, free, limit, value, fail in self.near:
                asm.label(label)
                gen.constant(free, limit)
                asm.jmp(JUMP["<="], value, free, back)
                asm.jmp(JA, 0, 0, rename.get(fail, fail))
            if self.path.undo:  # put the old value back before the ordinary code reads it
                off, change = self.path.undo
                asm.label(rename["undo"])
                asm.op(LDX, 2, 1, off)
                asm.op(LDX, 3, 1, change)
                asm.op(SUB, 2, 3)
                asm.op(STX, 1, 2, off)
                asm.jmp(JA, 0, 0, self.plan.slow)
        later.append(rest)


# --- the short division --------------------------------------------------

@dataclass(frozen=True)
class Short:
    """Where a short division sits, and the ranges it needs. The prover uses these as hints only.

    Registers: a, b, c, then x, which holds floor(b / 2^24) at the start, then z. ``wide`` needs b <= c and
    a z with c < 2^24 * z <= c + 2^25. Otherwise a <= c, and z is scratch. The quotient replaces a.
    """
    start: int
    wrap: int   # four instructions that compute a * b - x * c, wrapping
    end: int
    wide: bool
    regs: tuple
    most: tuple  # largest a, b and c


def in_reach(wide, a, b, c):
    """Is the short division exact for all numbers up to these?"""
    return a * (b >> CUT) <= U64 and ((3 * a + 2 << CUT) + c <= U64 if wide else a + c << CUT <= U64)


def emit_short(asm, wide, regs, most):
    """a = floor(a * b / c), given x = floor(b / 2^24). See ``Short``."""
    a, b, c, x, z = regs
    start = len(asm.rows)
    asm.op(MUL, x, a)
    asm.op(DIV, x, z if wide else c)
    if not wide:
        asm.op(LSH, x, i=CUT)
    wrap = len(asm.rows)
    asm.op(MUL, a, b)
    asm.op(MOV, z, x)
    asm.op(MUL, z, c)
    asm.op(SUB, a, z)
    asm.op(DIV, a, c)
    asm.op(ADD, a, x)
    return Short(start, wrap, len(asm.rows), wide, regs, most)
