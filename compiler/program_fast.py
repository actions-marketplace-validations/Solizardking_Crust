"""Straight-line code for the instructions a program marks ``fast``. Used by ``crust program --optimize``.

The ordinary code asks one question at a time and reads memory again for each. A ``fast`` instruction gets a
second copy in front of the ordinary code:

- The account layout is checked once for all fast instructions, and the flags of an account in one read.
- Values stay in registers. A value is read or computed once and dropped after its last use.
- ``muldiv`` guesses the quotient from the top bits and corrects it with one 64-bit remainder. That is exact
  for the ranges checked first.
- Anything unusual, such as a wrong account or numbers outside those ranges, starts over in the ordinary code.
  This only happens before the first write.

Instructions this pass does not understand keep only their ordinary code. Nothing here has to be trusted:
``verify/program.py`` proves the final bytes against the source.
"""
from dataclasses import dataclass

from . import ast_nodes as A
from .program import (ERR_ACCOUNT, ERR_ARITHMETIC, ERR_FUNDS, SIGNS, WRITES, Assign, Field, IfStmt, Require, Send, data_size)
from .sbpf_finance_wide import ADD, ADDI, DIV, EXIT, JNE, JNEI, LDX, LDXB, MOD, MOV, MOVI, MUL, ST, STX, SUB

LDXH, LDDW, RSH, LSH, DIVI, MODI = 0x69, 0x18, 0x77, 0x67, 0x37, 0x97
JUMP = {"==": 0x1d, "!=": 0x5d, ">": 0x2d, ">=": 0x3d, "<": 0xad, "<=": 0xbd}
NOT = {"==": "!=", "!=": "==", ">": "<=", "<=": ">", "<": ">=", ">=": "<"}
FLIP = {"==": "==", "!=": "!=", ">": "<", "<": ">", ">=": "<=", "<=": ">="}
HEADER, SPARE, LAMPORTS, U64 = 88, 10240 + 8, 72, (1 << 64) - 1
KINDS = {"read", "mut", "signer", "payer", "wallet"}
SMALL, WIDE, CUT = 1 << 37, 1 << 50, 23  # the ranges in which the short division is exact
REGISTERS = (2, 3, 4, 5, 6, 7, 8, 9, 0)  # r0 last: it starts at zero, which is also the result for success


class Leave(Exception):
    """Something this pass does not handle. The ordinary code is used instead."""


@dataclass(frozen=True)
class Core:
    """Where a short division sits. The prover uses these as hints only."""
    start: int
    wrap: int   # four instructions that compute a * b - x * c, wrapping
    end: int
    wide: bool  # False: a <= c < 2^37 and b < 2^50. True: b <= c < 2^50 and a < 2^37
    regs: tuple  # a, b, c, and the scratch registers x and z. The quotient replaces a


def imm(value):
    return -(1 << 31) <= value < 1 << 31


def emit_core(asm, wide, a, b, c, x, z):
    """a = floor(a * b / c). See ``Core`` for when this is exact."""
    start = len(asm.rows)
    asm.op(MOV, x, b)
    asm.op(RSH, x, i=CUT)
    asm.op(MUL, x, a)
    if wide:
        asm.op(MOV, z, c)
        asm.op(RSH, z, i=CUT)
        asm.op(ADDI, z, i=1)
        asm.op(DIV, x, z)
    else:
        asm.op(DIV, x, c)
        asm.op(LSH, x, i=CUT)
    wrap = len(asm.rows)
    asm.op(MUL, a, b)
    asm.op(MOV, z, x)
    asm.op(MUL, z, c)
    asm.op(SUB, a, z)
    asm.op(DIV, a, c)
    asm.op(ADD, a, x)
    return Core(start, wrap, len(asm.rows), wide, (a, b, c, x, z))


# --- which instruction is this? ------------------------------------------

def header(ins, writable_signers=frozenset()):
    """[(code to load r2, expected value)] in the order that never reads past an account that was not checked.

    The flags are compared as one word, so an account with unusual ones, such as a program, takes the ordinary code.
    ``writable_signers``: offsets where a signer is expected to be writable too, to share the test with another instruction."""
    tests, at = [(((LDX, 2, 1, 0, 0),), len(ins.accounts))], 8
    for _, kind, typ in ins.accounts:
        size = data_size(ins, kind, typ)
        if kind == "payer" or kind == "signer" and at in writable_signers:
            tests.append((((LDX, 2, 1, at, 0),), 0x101ff))  # not a duplicate, signed and writable
        elif kind in SIGNS:
            tests.append((((LDXH, 2, 1, at, 0),), 0x1ff))
        elif kind in WRITES:
            tests.append((((LDX, 2, 1, at, 0),), 0x100ff))
        else:
            tests.append((((LDXB, 2, 1, at, 0),), 255))
        tests.append((((LDX, 2, 1, at + 80, 0),), size))
        at += HEADER + (size + 7 & ~7) + SPARE
    tests.append((((LDX, 2, 1, at, 0),), ins.size))
    tests.append((((LDX, 2, 1, at + 8, 0),), ins.tag))
    return tests


def dispatch(gen, plans, depth, fail):
    """Test what the plans share once, then branch where they differ."""
    asm, groups = gen.asm, []
    for plan in plans:
        load = plan.tests[depth][0]
        same = next((g for g in groups if g[0] == load), None)
        if same:
            same[1].append(plan)
        else:
            groups.append((load, [plan]))
    for n, (load, members) in enumerate(groups):
        after = asm.fresh("other") if n + 1 < len(groups) else fail
        for row in load:
            asm.op(row[0], row[1], row[2], row[3], row[4])
        # The larger group has more questions to come, so it can afford to be asked about last.
        values = [p.tests[depth][1] for p in members]
        values = sorted(dict.fromkeys(values), key=values.count)
        for k, value in enumerate(values):
            miss = asm.fresh("differs") if k + 1 < len(values) else after
            if imm(value):
                asm.jmp(JNEI, 2, 0, miss, value)
            else:
                gen.constant(3, value)
                asm.jmp(JNE, 2, 3, miss)
            chosen = [p for p in members if p.tests[depth][1] == value]
            if depth + 1 == len(chosen[0].tests):
                chosen[0].emit()
            else:
                dispatch(gen, chosen, depth + 1, after)
            if miss is not after:
                asm.label(miss)
        if after is not fail:
            asm.label(after)


# --- the body, first as values and then as registers ---------------------

class Plan:
    def __init__(self, gen, ins, slow, writable_signers=frozenset()):
        self.gen, self.ins, self.slow, self.tests = gen, ins, slow, header(ins, writable_signers)
        self.nodes, self.known, self.steps = [], {}, []
        self.memory, self.version, self.stored = {}, 0, False
        self.high, self.low, self.sums, self.at_least = {}, {}, [], set()
        self.after = None
        self.at, at = {}, 8
        for name, kind, typ in ins.accounts:
            if kind not in KINDS:
                raise Leave
            self.at[name] = at
            at += HEADER + (data_size(ins, kind, typ) + 7 & ~7) + SPARE
        self.ix = at + 8
        if self.ix + ins.size + 32 > 32767:
            raise Leave
        self.types = {n: t for n, _, t in ins.accounts}
        self.accounts()
        env = {n: ("key" if t == "key" else "u64", self.ix + ins.arg_offset(n)) for n, t in ins.args}
        env.update({n: ("key", self.at[n] + 8) for n, _, t in ins.accounts if not t})
        self.body(ins.body, {n: v if v[0] == "key" else self.load(v[1]) for n, v in env.items()})

    # values
    def node(self, *key):
        if key not in self.known:
            self.known[key] = len(self.nodes)
            self.nodes.append(key)
        return self.known[key]

    def const(self, value):
        return self.node("const", value)

    def load(self, off):
        if off not in self.memory:
            self.memory[off] = self.node("load", off)
        return self.memory[off]

    def constant(self, v):
        return self.nodes[v][1] if self.nodes[v][0] == "const" else None

    def upper(self, v):
        """No larger than this, from how it was computed and the checks so far."""
        op, *rest = self.nodes[v]
        best = self.high.get(v, U64)
        if op == "const":
            return rest[0]
        if op == "div" and self.constant(rest[1]):
            best = min(best, self.upper(rest[0]) // self.constant(rest[1]))
        if op == "sub":
            best = min(best, self.upper(rest[0]))
        if op == "add":
            best = min(best, self.upper(rest[0]) + self.upper(rest[1]))
        return best

    def lower(self, v):
        op, *rest = self.nodes[v]
        return rest[0] if op == "const" else self.lower(rest[0]) + self.lower(rest[1]) if op == "add" else 0

    def bound(self, v, most):
        """v <= most, and so is everything that was added up to make it."""
        self.high[v] = min(self.high.get(v, U64), most)
        if self.nodes[v][0] == "add":
            for part in self.nodes[v][1:]:
                self.bound(part, most)

    def parts(self, v):
        return [p for part in self.nodes[v][1:] for p in self.parts(part)] if self.nodes[v][0] == "add" else [v]

    def within(self, a, b):
        """a <= b because a is a share of b, or b is a sum that contains a."""
        op, *rest = self.nodes[a]
        return (a == b or (a, b) in self.at_least or op in ("div", "sub") and self.within(rest[0], b)
                or self.nodes[b][0] == "add" and any(self.within(a, p) for p in self.nodes[b][1:]))

    def fits(self, a, b):
        """a + b cannot overflow: the bounds are small, or a checked sum already contains both."""
        if self.upper(a) + self.upper(b) <= U64:
            return True
        for total in self.sums:
            rest = list(total)
            for p in self.parts(a):
                if p not in rest:
                    break
                rest.remove(p)
            else:
                if any(self.within(b, p) for p in rest):
                    return True
        return False

    def check(self, op, a, b, label):
        """Go to ``label`` if ``a op b``."""
        if op == "<" and self.within(b, a) or op == ">" and self.within(a, b):
            return
        x, y = self.constant(a), self.constant(b)
        if x is not None and y is not None:
            raise Leave
        if x is not None:
            op, a, b = FLIP[op], b, a
        if (op, a, b) == ("<", a, self.const(1)):
            op, b = "==", self.const(0)
        self.steps.append(("check", op, a, b, label))
        if op == "<":
            self.at_least.add((b, a))
        if op in (">", ">="):
            self.at_least.add((a, b))
        if op == "<=":
            self.at_least.add((b, a))
        if op in (">", ">=") and self.constant(b) is not None:
            self.bound(a, self.constant(b) - (op == ">="))

    def plus(self, a, b, label):
        if self.constant(a) is not None:
            a, b = b, a
        if self.nodes[a][0] == "sub" and self.nodes[a][2] == b:
            return self.nodes[a][1]
        safe = self.fits(a, b) or self.fits(b, a)
        total = self.node("add", a, b)
        if not safe:
            self.steps.append(("check", "<", total, b, label))
            self.sums.append(self.parts(total))
        return total

    def minus(self, a, b, label):
        op, *rest = self.nodes[a]
        if op == "add" and rest[1] == b:
            return rest[0]
        self.check("<", a, b, label)
        return self.node("sub", a, b)

    # source
    def value(self, n, env):
        bad = self.gen.error(ERR_ARITHMETIC)
        if isinstance(n, A.IntLit):
            return self.const(n.value)
        if isinstance(n, A.Ident):
            if n.name == "U64_MAX":
                return self.const(U64)
            if not isinstance(env[n.name], int):
                raise Leave
            return env[n.name]
        if isinstance(n, Field):
            if n.typ == "key" or self.types[n.account] is None and n.name != "lamports":
                raise Leave
            if n.name == "available":
                if self.stored:
                    raise Leave
                held, keep = self.load(self.at[n.account] + LAMPORTS), self.const(self.types[n.account].reserve)
                return self.minus(held, keep, self.slow)
            return self.load(self.place(n))
        if isinstance(n, A.BinOp) and n.op in ("+", "-", "/", "%"):
            a, b = self.value(n.left, env), self.value(n.right, env)
            if n.op == "+":
                return self.plus(a, b, bad)
            if n.op == "-":
                return self.minus(a, b, bad)
            k = self.constant(b)
            if not k or not imm(k) or self.constant(a) is not None:
                raise Leave
            if n.op == "/":  # x / 200 is x / 100 / 2
                for smaller in range(k // 2, 1, -1):
                    if k % smaller == 0 and ("div", a, self.known.get(("const", smaller))) in self.known:
                        return self.node("div", self.known["div", a, self.const(smaller)], self.const(k // smaller))
            return self.node("div" if n.op == "/" else "mod", a, b)
        if isinstance(n, A.Call):
            args = [self.value(a, env) for a in n.args]
            if n.name == "muldiv":
                return self.muldiv(*args)
            fn = self.gen.program.functions.get(n.name)
            if fn is None or fn.body.tail is None:
                raise Leave
            inner = {p: v for (p, _), v in zip(fn.params, args)}
            for s in fn.body.stmts:
                if not isinstance(s, A.Let):
                    raise Leave
                inner[s.name] = self.value(s.expr, inner)
            return self.value(fn.body.tail, inner)
        raise Leave

    def muldiv(self, a, b, c):
        """Out of range means the ordinary code, so this must come before the first write."""
        if self.stored or len({a, b, c}) != 3:
            raise Leave
        wide = self.lower(c) >= SMALL
        if wide != self.within(b, c) and (wide or self.within(b, c)):
            a, b = b, a  # the operand that is at most c goes first, or second if c is wide
        most = {a: SMALL, c: WIDE} if wide else {c: SMALL, b: WIDE}
        for v, limit in most.items():
            if self.upper(v) >= limit:
                self.check(">=", v, self.const(limit), self.slow)
        small = b if wide else a
        self.check(">", small, c, self.slow)
        if not self.lower(c):
            self.check("==", c, self.const(0), self.slow)
        q = self.node("wide" if wide else "small", a, b, c)
        self.high[q] = self.upper(a if wide else b)
        return q

    def place(self, n):
        at = self.at[n.account]
        return at + (LAMPORTS if n.name == "lamports" else 8 if n.name == "address" else HEADER + self.types[n.account].offset(n.name))

    def key(self, n, env):
        if isinstance(n, A.Ident):
            return env[n.name][1]
        if not isinstance(n, Field):
            raise Leave
        return self.place(n)

    def refuse(self, n, env, label):
        """Go to ``label`` unless the condition holds."""
        if isinstance(n, A.BinOp) and n.op == "&&":
            self.refuse(n.left, env, label)
            return self.refuse(n.right, env, label)
        if not isinstance(n, A.Compare):
            raise Leave
        if n.first.typ == "key":
            if [op for op, _ in n.ops] != ["=="]:
                raise Leave
            a, b = self.key(n.first, env), self.key(n.ops[0][1], env)
            for k in range(0, 32, 8):
                self.check("!=", self.load(a + k), self.load(b + k), label)
            return
        left = self.value(n.first, env)
        for op, right in n.ops:
            right = self.value(right, env)
            self.check(NOT[op], left, right, label)
            left = right

    def store(self, off, v):
        self.stored = True
        self.memory[off] = v
        self.steps.append(("store", off, v))

    def accounts(self):
        """What the header did not settle. Every failure here has the same code."""
        bad, program = self.gen.error(ERR_ACCOUNT), self.ix + self.ins.size
        zero = self.const(0)
        for name, kind, typ in self.ins.accounts:
            at = self.at[name]
            if kind == "payer":
                for k in range(0, 32, 8):
                    self.check("!=", self.load(at + 40 + k), zero, bad)
        typed = [(self.at[n], t) for n, _, t in self.ins.accounts if t]
        for at, typ in typed:
            self.check("!=", self.load(at + HEADER), self.const(typ.tag), bad)
        for k in range(0, 32, 8):
            for at, typ in typed:
                owner = self.const(int.from_bytes(typ.owner[k:k + 8], "little")) if typ.owner else self.load(program + k)
                self.check("!=", self.load(at + 40 + k), owner, bad)

    def body(self, statements, env):
        env = dict(env)
        for i, s in enumerate(statements):
            if isinstance(s, A.Let):
                env[s.name] = self.value(s.expr, env)
            elif isinstance(s, Require):
                self.refuse(s.expr, env, self.gen.error(s.code))
            elif isinstance(s, Assign):
                if s.target.typ == "key":
                    raise Leave
                self.store(self.place(s.target), self.value(s.expr, env))
            elif isinstance(s, Send) and s.amount is not None and self.types[s.source]:
                funds, held = self.gen.error(ERR_FUNDS), self.at[s.source] + LAMPORTS
                amount, keep = self.value(s.amount, env), self.const(self.types[s.source].reserve)
                left = self.minus(self.minus(self.load(held), keep, funds), amount, funds)
                self.sums.append([left, keep])
                target = self.at[s.target] + LAMPORTS
                total = self.plus(self.load(target), amount, self.gen.error(ERR_ARITHMETIC))
                self.store(held, self.node("add", left, keep))
                self.store(target, total)
            elif isinstance(s, IfStmt) and i == len(statements) - 1 and not s.otherwise:
                self.after = (s.then, self.gen.asm.fresh("rare"))
                c = s.cond
                if not isinstance(c, A.Compare) or len(c.ops) != 1 or c.first.typ == "key":
                    raise Leave
                (op, right), = c.ops
                self.check(op, self.value(c.first, env), self.value(right, env), self.after[1])
            else:
                raise Leave

    # registers
    def order(self):
        """Each value right before it is first needed. A write that a later one replaces is left out."""
        steps, seen, made = [], set(), set()
        for i, s in enumerate(self.steps):
            if s[:2] == ("check", "<") and self.nodes[s[2]][0] == "add" and s[3] == self.nodes[s[2]][2]:
                # The sum overflowed if it is below either operand. Ask about the one that is needed later anyway.
                a, b = self.nodes[s[2]][1:]
                done = made | {s[2]}
                later = {w for t in self.steps[i + 1:] for v in self.uses(t) for w in self.closure(v, done)}
                if a in later and b not in later:
                    s = (*s[:3], a, s[4])
            for v in self.uses(s):
                made |= self.closure(v, made)
            if s[0] != "store" or not any(t[:2] == s[:2] for t in self.steps[i + 1:]):
                steps.append(s)
        out = []

        def make(v):
            if v in seen:
                return
            for w in self.uses(("make", v)):
                make(w)
            seen.add(v)
            out.append(("make", v))
        def wants(v, target):
            return v == target or any(wants(w, target) for w in self.uses(("make", v)))
        for i, s in enumerate(steps):
            for v in self.uses(s):
                make(v)
            if s[0] == "store":  # read the old value first if something still needs it
                old = self.known.get(("load", s[1]))
                if old is not None and any(wants(v, old) for t in steps[i + 1:] for v in self.uses(t)):
                    make(old)
            out.append(s)
        return out

    def closure(self, v, made):
        """The values read to get v: itself, and what goes into it unless it is already there."""
        return {v} if v in made else {v}.union(*(self.closure(w, made) for w in self.uses(("make", v))))

    def uses(self, step):
        if step[0] == "make":
            op, *rest = self.nodes[step[1]]
            if op in ("const", "load"):
                return []
            if op in ("small", "wide"):
                return rest
            return rest[:1] if self.short(rest[1], op) else rest
        if step[0] == "check":
            return [step[2]] if self.short(step[3], "check") else list(step[2:4])
        if step[0] == "store":
            return [] if self.short(step[2], "store") else [step[2]]
        return []

    def short(self, v, op):
        """Can this value sit inside the instruction that uses it?"""
        k = self.constant(v)
        return k is not None and imm(k)

    def emit(self):
        gen, asm = self.gen, self.gen.asm
        todo = self.order()
        needed = {}
        for i, step in enumerate(todo):
            for v in self.uses(step):
                needed.setdefault(v, []).append(i)
        free, where, home, used = list(REGISTERS), {}, {}, set()
        overwritten = set()

        def next_use(v, i):
            return next((k for k in needed.get(v, ()) if k > i), None)

        def take(i, keep=()):
            if not free:
                def cost(v):  # reading memory again is cheaper than saving first; then the latest next use
                    op, *rest = self.nodes[v]
                    return v in home or op == "const" or op == "load" and rest[0] not in overwritten, next_use(v, i - 1) or len(todo)
                victim = max((v for v in where if v not in keep), key=cost)
                op, *rest = self.nodes[victim]
                again = op == "const" or op == "load" and rest[0] not in overwritten
                if next_use(victim, i - 1) is not None and not again and victim not in home:
                    self.slots = getattr(self, "slots", 0) + 1
                    home[victim] = -8 * self.slots
                    asm.op(STX, 10, where[victim], home[victim])
                free.append(where.pop(victim))
            reg = free.pop(0)
            used.add(reg)
            return reg

        def bring(v, i, keep=()):
            if v not in where:
                reg = take(i, keep)
                op, *rest = self.nodes[v]
                if v in home:
                    asm.op(LDX, reg, 10, home[v])
                elif op == "const":
                    gen.constant(reg, rest[0]) if imm(rest[0]) or rest[0] >= 0 else asm.op(MOVI, reg, i=rest[0])
                else:
                    asm.op(LDX, reg, 1, rest[0])
                where[v] = reg
            return where[v]

        def release(vs, i):
            for v in set(vs):
                if v in where and next_use(v, i) is None:
                    free.insert(0, where.pop(v))
            free.sort(key=REGISTERS.index)

        def own(v, i, keep):
            """A register holding v that may be overwritten."""
            reg = bring(v, i, keep)
            if next_use(v, i) is None:
                del where[v]
                return reg
            new = take(i, keep)
            asm.op(MOV, new, reg)
            return new

        for i, step in enumerate(todo):
            if step[0] == "make":
                v = step[1]
                op, *rest = self.nodes[v]
                if op in ("const", "load"):
                    bring(v, i, self.uses(todo[i + 1]) if i + 1 < len(todo) else ())
                    continue
                if op in ("small", "wide"):
                    keep = set(rest)
                    for w in rest:
                        bring(w, i, keep)
                    ra = own(rest[0], i, keep)
                    held = ("held", i)
                    x = take(i, keep)
                    z = take(i, keep)
                    gen.cores.append(emit_core(asm, op == "wide", ra, where[rest[1]], where[rest[2]], x, z))
                    free += [x, z]
                    where[v] = ra
                    release(rest, i)
                    continue
                a, b = rest
                inside = self.short(b, op)
                if op == "add" and not inside and next_use(a, i) is not None and next_use(b, i) is None:  # reuse the dead one
                    a, b = b, a
                keep = {a} if inside else {a, b}
                if not inside:
                    bring(b, i, keep)
                reg = own(a, i, keep)
                if inside:
                    k = self.constant(b)
                    code = {"add": ADDI, "sub": ADDI, "div": DIVI, "mod": MODI}[op]
                    if op == "div" and k & (k - 1) == 0:
                        code, k = RSH, k.bit_length() - 1
                    asm.op(code, reg, i=-k if op == "sub" else k)
                else:
                    asm.op({"add": ADD, "sub": SUB, "div": DIV, "mod": MOD}[op], reg, reg if a == b else where[b])
                where[v] = reg
                release(rest, i)
            elif step[0] == "check":
                _, op, a, b, label = step
                keep = set(self.uses(step))
                if self.short(b, "check"):
                    asm.jmp(JUMP[op] ^ 8, bring(a, i, keep), 0, label, self.constant(b))
                else:
                    ra, rb = bring(a, i, keep), bring(b, i, keep)
                    asm.jmp(JUMP[op], ra, rb, label)
                release(keep, i)
            elif step[0] == "store":
                _, off, v = step
                if self.short(v, "store"):
                    asm.op(ST, 1, 0, off, self.constant(v))
                else:
                    asm.op(STX, 1, bring(v, i, {v}), off)
                overwritten.add(off)  # so the old value can no longer be read back
                release(self.uses(step), i)
        if 0 in used:
            asm.op(MOVI, 0, i=0)
        asm.op(EXIT)
        if self.after:
            then, label = self.after
            asm.label(label)
            gen.rare(self.ins, then)
