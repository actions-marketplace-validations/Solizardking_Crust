"""Prove that an ``sbpf-wide-expr`` ELF computes its Crust source, for every input.

The engine executes the emitted bytes symbolically over the integers. All ten instruction words,
the account fields and the program id are free. At every exit Z3 looks for an input on which the
bytes and the source disagree; ``unsat`` on every path means there is none in this model.

The source is evaluated from its syntax tree by ``Spec`` below, which shares only the parser with
the compiler. Products and quotients of two unknowns are uninterpreted. Six facts about them are
given to Z3, and Lean proves each one: ``fact_mul_comm`` in ``native/SwapRoute.lean`` and the other
``fact_*`` in ``native/RaydiumQuote.lean``.

Assumed, not proved: the sBPF semantics in this file, the loader, the serialized input layout, and
the contract of the 128-bit ``muldiv`` subroutine: r0 = floor(r6 * r7 / r8), or r5 != 0 when r8 is
zero or the quotient exceeds u64. The engine does check that the subroutine writes only its own
stack frame. Its arithmetic is tested against big integers, not proved.
"""
from __future__ import annotations

import hashlib
import struct
import time

import z3

from compiler import ast_nodes as A
from compiler.parser import parse_source
from compiler.sbpf_finance_wide import IX, OUT, elf

SCHEMA = "crust/wide-expr-proof/v1"
MAX = (1 << 64) - 1
HEADER = 120
JUMPS = {0x1d: "eq", 0x15: "eq", 0x5d: "ne", 0x55: "ne", 0x2d: "gt", 0x25: "gt", 0x3d: "ge", 0x35: "ge",
         0xad: "lt", 0xa5: "lt", 0xbd: "le", 0xb5: "le"}
ALU = {0x0: "add", 0x1: "sub", 0x2: "mul", 0x3: "div", 0x9: "mod", 0xb: "mov"}


class Unproved(Exception):
    """The engine met something it does not model. Never reported as a proof."""


def integer(x):
    return z3.IntVal(x) if isinstance(x, int) else x


def literal(x):
    return x if isinstance(x, int) else x.as_long() if z3.is_int_value(x) else None


class Terms:
    """Products, quotients and remainders of naturals, with the facts Z3 is given about them."""

    def __init__(self, solver):
        I = z3.IntSort()
        self.solver, self.seen = solver, set()
        self.M, self.D, self.R, self.L = (z3.Function(n, *([I] * k)) for n, k in
                                          (("product", 3), ("quotient", 3), ("remainder", 3), ("low64", 2)))

    def given(self, tag, *facts):
        if tag not in self.seen:
            self.seen.add(tag)
            self.solver.add(*facts)

    def mul(self, a, b):
        ka, kb = literal(a), literal(b)
        if ka is not None and kb is not None:
            return z3.IntVal(ka * kb)
        if ka is not None or kb is not None:
            return z3.simplify(integer(a) * integer(b))
        a, b = sorted((a, b), key=lambda t: t.sexpr())
        n = self.M(a, b)
        # fact_product_fits: for b > 0, a <= MAX / b exactly when a * b <= MAX.
        # fact_mul_comm: sorting orders equal spellings, but two spellings of one number still need it.
        self.given(("mul", n.sexpr()), n >= 0, n == self.M(b, a), z3.Implies(z3.Or(a == 0, b == 0), n == 0),
                   z3.Implies(b > 0, (a <= self.div(MAX, b)) == (n <= MAX)),
                   z3.Implies(a > 0, (b <= self.div(MAX, a)) == (n <= MAX)))
        return n

    def div(self, n, d):
        if literal(d):
            return integer(n) / integer(d)
        q, r = self.D(integer(n), integer(d)), self.R(integer(n), integer(d))
        # fact_quotient_le: 0 <= n / d <= n and n % d < d, for d > 0.
        # fact_quotient_lt: a remainder means n / d < n.
        self.given(("div", q.sexpr()), z3.Implies(integer(d) > 0, z3.And(
            q >= 0, q <= integer(n), r >= 0, r < integer(d), z3.Implies(r > 0, q < integer(n)))))
        return q

    def mod(self, n, d):
        if literal(d):
            return integer(n) % integer(d)
        self.div(n, d)
        return self.R(integer(n), integer(d))

    def low(self, n):
        """The low 64 bits of a natural."""
        t = self.L(n)
        self.given(("low", t.sexpr()), t >= 0, t <= MAX, z3.Implies(n <= MAX, t == n))
        return t

    def helper(self, a, b, d):
        """floor(a * b / d), with the exactness test the compiler uses to round up."""
        n = self.mul(a, b)
        q, r = self.div(n, d), self.mod(n, d)
        # fact_low_exact: for 0 < d <= MAX, q * d and n agree in their low 64 bits exactly when
        # the remainder is zero.
        self.given(("exact", q.sexpr()), z3.Implies(integer(d) > 0, (self.low(self.mul(q, d)) == self.low(n))
                                                    == (r == 0)))
        return q


class Spec:
    """The checked meaning of the source: a value, and the condition that nothing traps."""

    def __init__(self, terms, words, source):
        fn = parse_source(source).items[0]
        self.t, self.env, self.ok = terms, {n: words[i] for i, (n, _) in enumerate(fn.params)}, []
        self.lets = []                           # each let's value, and the conditions up to it
        for stmt in fn.body.stmts:
            self.env[stmt.name] = self.eval(stmt.expr)
            self.lets.append((self.env[stmt.name], list(self.ok)))
        self.value = self.eval(fn.body.tail)
        self.name = fn.name

    def eval(self, node):
        t = self.t
        if isinstance(node, A.IntLit):
            return z3.IntVal(node.value)
        if isinstance(node, A.Ident):
            return self.env[node.name] if node.name in self.env else z3.IntVal(MAX)
        if isinstance(node, A.Call):
            a, b, d = map(self.eval, node.args)
            n = t.mul(a, b)
            value = t.helper(a, b, d)
            if node.name == "ceildiv":           # fact_ceil: equal to (n + d - 1) / d
                value = value + z3.If(t.mod(n, d) == 0, 0, 1)
            self.ok += [d > 0, value <= MAX]
            return value
        a, b = self.eval(node.left), self.eval(node.right)
        if node.op in "/%":
            self.ok.append(b > 0)
            return t.div(a, b) if node.op == "/" else t.mod(a, b)
        value = {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: t.mul(a, b)}[node.op]()
        self.ok += [value >= 0, value <= MAX]
        return value


class State:
    def __init__(self, reg, stack, out, pc, conds, cut=0):
        self.reg, self.stack, self.out, self.pc, self.conds = reg, stack, out, pc, conds
        self.cut = cut                           # how many cut points are behind this path

    def fork(self, pc, cond):
        return State(list(self.reg), dict(self.stack), self.out, pc, self.conds + [cond], self.cut)


def helper_is_contained(code, start):
    """The subroutine at ``start`` runs to the end of the program and stores only to its own frame."""
    for pc, (op, regs, off, _) in enumerate(code[start:], start):
        dst, cls = regs & 15, op & 7
        if cls in (2, 3) and not (dst == 10 and -64 <= off < 0):
            raise Unproved("the muldiv subroutine writes outside its frame")
        if cls == 1 and regs >> 4 != 10 or op == 0x85 or cls in (4, 7) and dst in (1, 10):
            raise Unproved("the muldiv subroutine reads memory, calls, or changes r1 or r10")
        if cls in (5, 6) and op != 0x95 and not start <= pc + 1 + off < len(code):
            raise Unproved("the muldiv subroutine jumps out")


def prove(source, image, timeout_ms=20_000, cuts=()):
    """Prove that ``image`` is ``source``, or raise Unproved.

    Paths multiply when a source divides often. ``cuts`` lists (instruction, stack slot), one per
    let, from ``compile_wide_expr(source, cuts=...)``. They are hints and are not trusted: every
    path that reaches a cut must hold exactly the source's values there. One path then continues,
    knowing only those values. Cuts are passed in order, so they cannot hide a loop."""
    started, text = time.monotonic(), image[HEADER:]
    if not text or len(text) % 8 or image != elf(text):
        raise Unproved("unexpected ELF header or layout")
    code = [struct.unpack_from("<BBhi", text, 8 * k) for k in range(len(text) // 8)]
    solver = z3.Solver()
    solver.set("timeout", timeout_ms)
    terms, memory = Terms(solver), {}

    def field(off, size=8):
        if (off, size) not in memory:
            memory[off, size] = v = z3.Int(f"in{off}_{size}")
            solver.add(v >= 0, v < 1 << 8 * size)
        return memory[off, size]
    words = [field(IX + 8 + 8 * i) for i in range(10)]
    spec = Spec(terms, words, source)
    account = z3.And(field(0) == 1, field(10, 1) == 1, field(88) == 48, field(IX) == 80,
                     *[field(48 + j) == field(IX + 88 + j) for j in range(0, 32, 8)])
    valid = z3.And(account, *spec.ok)
    INPUT, FRAME = "input", "frame"

    def ask(state, *claims):
        return solver.check(*state.conds, *claims)

    def settle(state, claim, what):
        result = ask(state, claim)
        if result == z3.sat:
            model = solver.model()
            raise Unproved(f"{what}; candidate words "
                           f"{[model.eval(w, model_completion=True).as_long() for w in words]}")
        if result != z3.unsat:
            raise Unproved(f"undecided: {what}")

    def branch(state, ways):
        """Continue on one possible way and queue the others; None when none is possible."""
        live = []
        for cond, change in ways:
            if ask(state, cond) != z3.unsat:         # undecided counts as possible
                live.append(state.fork(change.pop("pc", state.pc), cond))
                for k, v in change.items():
                    live[-1].reg[k] = v
        todo.extend(live[1:])
        return live[0] if live else None

    if cuts and len(cuts) != len(spec.lets):
        raise Unproved("expected one cut for each let")
    at_cut, reached = {pc: k for k, (pc, _) in enumerate(cuts, 1)}, set()

    def arrive(state, k):
        """Check a path against the source at cut k, then queue the one path that stands for all."""
        if k <= state.cut or state.out is not None or (state.reg[1], state.reg[10]) != (INPUT, FRAME):
            raise Unproved("a cut is reached out of order or in an unexpected state")
        ok, held = spec.lets[k - 1][1], {}
        for (_, slot), (term, _) in zip(cuts[:k], spec.lets):
            if slot not in state.stack:
                raise Unproved("a let was not stored before its cut")
            held[slot] = term
        settle(state, z3.Not(z3.And(account, *ok, *[state.stack[a] == v for a, v in held.items()])),
               f"the values at cut {k} differ from the source")
        if k not in reached:
            reached.add(k)
            reg = [None] * 11
            reg[1], reg[10] = INPUT, FRAME
            todo.append(State(reg, held, None, cuts[k - 1][0], [account, *ok], k))

    counts = {"accepting": 0, "rejecting": 0}
    helper, fresh = None, 0
    todo = [State([None] * 11, {}, None, 0, [])]
    todo[0].reg[1], todo[0].reg[10] = INPUT, FRAME
    while todo:
        s = todo.pop()
        for _ in range(4000):
            if s is None:
                break
            if at_cut.get(s.pc, s.cut) != s.cut:
                arrive(s, at_cut[s.pc])
                counts["at_cuts"] = counts.get("at_cuts", 0) + 1
                break
            if not 0 <= s.pc < len(code):
                raise Unproved("execution left the program")
            op, regs, off, imm = code[s.pc]
            dst, src, cls = regs & 15, regs >> 4, op & 7
            s.pc += 1

            def value(k):
                v = s.reg[k]
                if v is None or isinstance(v, str):
                    raise Unproved(f"r{k} is not a known number at {s.pc - 1}")
                return v
            constant = integer(imm & MAX)
            if op == 0x95:
                code_out = literal(z3.simplify(integer(value(0))))
                if code_out == 0:
                    if s.out is None:
                        raise Unproved("accepts without writing the result")
                    settle(s, z3.Not(z3.And(valid, s.out == spec.value)), "accepted, but the source differs")
                    counts["accepting"] += 1
                elif code_out == 1:
                    if s.out is not None:
                        raise Unproved("rejects after writing the result")
                    settle(s, valid, "rejected, but the source accepts")
                    counts["rejecting"] += 1
                else:
                    raise Unproved("unexpected exit code")
                break
            if op == 0x85:
                target = s.pc + imm
                if src != 1 or helper not in (None, target):
                    raise Unproved("unexpected call")
                if helper is None:
                    helper_is_contained(code, target)
                    helper = target
                a, b, d = value(6), value(7), value(8)
                q, fresh = terms.helper(a, b, d), fresh + 1
                unknown = z3.Int(f"unspecified{fresh}")
                solver.add(unknown >= 0, unknown <= MAX)
                s.reg[2] = s.reg[3] = s.reg[4] = None
                good = z3.And(d > 0, q <= MAX)
                s = branch(s, [(good, {0: q, 5: z3.IntVal(0)}), (z3.Not(good), {0: unknown, 5: z3.IntVal(1)})])
            elif op == 0x18:
                s.reg[dst] = integer((imm & 0xffffffff) | (code[s.pc][3] & 0xffffffff) << 32)
                s.pc += 1
            elif op in (0x79, 0x71):
                size = 8 if op == 0x79 else 1
                if s.reg[src] == INPUT:
                    if off >= IX:
                        settle(s, z3.Not(z3.And(field(0) == 1, field(88) == 48)),
                               "instruction data is read before its position is established")
                    s.reg[dst] = field(off, size)
                elif s.reg[src] == FRAME and size == 8 and off in s.stack:
                    s.reg[dst] = s.stack[off]
                else:
                    raise Unproved("load from unmodelled memory")
            elif op == 0x7b:
                if s.reg[dst] == FRAME and -512 <= off < 0 and off % 8 == 0:
                    s.stack[off] = value(src)
                elif s.reg[dst] == INPUT and off == OUT and s.out is None:
                    s.out = value(src)
                else:
                    raise Unproved("store to unmodelled memory")
            elif op == 0x05:
                s.pc += off
            elif op in JUMPS:
                a, b = value(dst), value(src) if op & 8 else constant
                cond = {"eq": a == b, "ne": a != b, "gt": a > b, "ge": a >= b, "lt": a < b, "le": a <= b}[JUMPS[op]]
                s = branch(s, [(cond, {"pc": s.pc + off}), (z3.Not(cond), {})])
            elif cls == 7 and op >> 4 in ALU:
                name, b = ALU[op >> 4], (s.reg[src] if op & 8 else constant)
                if name == "mov":
                    s.reg[dst] = b
                    continue
                a, b = value(dst), value(src) if op & 8 else constant
                if name in ("div", "mod"):
                    settle(s, b == 0, "a division by zero is reachable")
                    s.reg[dst] = (terms.div if name == "div" else terms.mod)(a, b)
                elif name == "mul":
                    n = terms.mul(a, b)
                    s.reg[dst] = n if ask(s, n > MAX) == z3.unsat else terms.low(n)
                else:                            # split on wrapping, so each path has plain sums
                    total = z3.simplify(a + b if name == "add" else a - b)
                    wraps = total > MAX if name == "add" else total < 0
                    s = branch(s, [(z3.Not(wraps), {dst: total}), (wraps, {
                        dst: z3.simplify(total - MAX - 1 if name == "add" else total + MAX + 1)})])
            else:
                raise Unproved(f"unsupported opcode {op:#x}")
        else:
            raise Unproved("too many steps on one path")
    if not counts["accepting"] or solver.check(valid) != z3.sat:
        raise Unproved("no accepting input")
    return {"schema": SCHEMA, "function": spec.name, "claim":
            "no modelled input exists on which these ELF bytes and the Crust source disagree",
            "elf_sha256": hashlib.sha256(image).hexdigest(), "elf_bytes": len(image),
            "source_sha256": hashlib.sha256(source.encode()).hexdigest(), "solver": "z3 " + z3.get_version_string(),
            "result": {"status": "proved", "paths": sum(counts.values()), **counts,
                       "seconds": round(time.monotonic() - started, 2)},
            "assumes": ["the sBPF semantics in verify/wide_expr.py", "the loader and the account serialization",
                        "the 128-bit muldiv subroutine returns the exact quotient or its failure flag"]}
