"""Prove a Crust ``program``: the compiled bytes, and the rules its author wrote.

Two steps, both for every possible input:

1. **Bytes.** The compiled ELF does exactly what the source says: same result,
   same error code, same account data. The meaning of the source is defined
   here, not in the compiler, so a compiler bug fails this step.
2. **Rules.** Each ``ensure`` and ``always`` holds whenever the instruction
   succeeds. ``always`` is assumed for the accounts an instruction receives and
   proved again for what it leaves, so it holds from creation onwards.
   ``once`` is about any number of calls: see ``prove_once``.

Rules use ordinary whole numbers: nothing in them wraps or overflows.
A broken rule comes back with an example input, which is replayed on the
compiled bytes before it is reported.
"""
import hashlib
import random
import struct
import time

import z3

from compiler import ast_nodes as A
from compiler.program import (ERR_ACCOUNT, ERR_ARITHMETIC, ERR_FUNDS, ERR_NO_MATCH, ERR_USED, MARK_RENT, SIGNS,
                              SYSTEM_SIZES, TOKEN_FIELDS, TOKENS, WRITES, Assign, Field, IfStmt, Instruction, Mark,
                              Require, Send, authority_name, data_size, layouts, network_sizes)
from compiler.program_sbpf import compile_program
from compiler.program_order import Short
from compiler.version import toolchain

from .exact import MAX, TOKEN_PROGRAM, W, Input, Machine, Sym, Unproved, _poly, compared_words, explore, named
from .programs import (LIMITS, Accept, Account, Divider, Reject, _is_floor, _lemma, _need, amm_lemmas, compare, same32)


class Stop(Exception):
    """The instruction fails with this error code."""

    def __init__(self, code):
        self.code = code


class _Return(Exception):
    def __init__(self, value):
        self.value = value


class Meaning:
    """What an instruction means: runs the source on integers or on unknowns."""

    def __init__(self, program, ins, src):
        self.program, self.ins, self.src = program, ins, src
        self.at, self.types, end = {}, {}, 8
        for name, kind, typ in ins.accounts:
            self.at[name] = Account(src, end, data_size(ins, kind, typ))
            self.types[name], end = typ, self.at[name].end
        self.ix, self.writes = end, {}
        self.checked = True

    def matches(self):
        """Is this the instruction being called? The lengths fix where everything else is."""
        if self.src.word(0) != len(self.ins.accounts):
            return False
        if not all(self.at[n].unique() and self.at[n].sized() for n, _, _ in self.ins.accounts):
            return False
        return self.src.word(self.ix) == self.ins.size and self.src.word(self.ix + 8) == self.ins.tag

    def check_accounts(self):
        for name, kind, typ in self.ins.accounts:
            a = self.at[name]
            zero = {"payer": a.owner(), "system": a.key()}.get(kind)  # owned by, or being, the system program
            ok = ((kind not in SIGNS or a.signer()) and (kind not in WRITES or a.writable())
                  and (zero is None or all(self.src.word(zero + k) == 0 for k in range(0, 32, 8)))
                  and (typ is None or (self.owned(a, typ)
                                       and self.src.word(a.data) == (0 if kind == "new" else typ.tag))))
            if not ok:
                raise Stop(ERR_ACCOUNT)
            if kind in (*TOKENS, "mint", "token_program"):
                if self.key(a.key() if kind == "token_program" else a.owner()) != TOKEN_PROGRAM:
                    raise Stop(ERR_ACCOUNT)
            # A fixed mint: no mint authority (bytes 0 to 3), initialized (45), no freeze authority (46 to 49).
            if kind == "mint" and not (self.src.word(a.data) % (1 << 32) == 0 and self.src.word(a.data + 40) // (1 << 40) == 1
                                       and self.src.word(a.data + 48) % (1 << 16) == 0):
                raise Stop(ERR_ACCOUNT)
            # Byte 108 is the account's state, 1 for usable. The next four are set for wrapped SOL.
            if kind in TOKENS and self.src.word(a.data + 104) // (1 << 32) != 1:
                raise Stop(ERR_ACCOUNT)
        for name, holder in self.ins.holders.items():
            if self.key(self.at[name].data + 32) != self.holder_key(holder):
                raise Stop(ERR_ACCOUNT)
        for name, kind, _ in self.ins.accounts:
            if kind == "authority" and self.key(self.at[name].key()) != self.holder_key(name[:-len(authority_name(""))]):
                raise Stop(ERR_ACCOUNT)

    def owned(self, a, typ):
        """Does the account belong to this program, or to the one its declaration names?"""
        if typ.owner:
            return self.key(a.owner()) == struct.unpack("<4Q", typ.owner)
        return same32(self.src, a.owner(), self.ix + 8 + self.ins.size)

    def key(self, at):
        return tuple(self.src.word(at + k) for k in range(0, 32, 8))

    def holder_key(self, holder):
        """Who holds the tokens: a wallet itself, or the address derived from a program account."""
        a = self.at[holder]
        if self.types[holder] is None:
            return self.key(a.key())
        return tuple(self.src.pda([self.key(a.key())], self.key(a.owner()))[:4])

    def mark_key(self, s):
        """The address that stands for this ID: derived from the account, the instruction and the ID."""
        a, value = self.at[s.account], self.arguments()[s.arg]
        return tuple(self.src.pda([self.key(a.key()), (self.src.word(self.ix + 8),), value if isinstance(value, tuple) else (value,)],
                                  self.key(a.owner()))[:4])

    def run(self):
        """Execute the body. Fills ``writes`` and records the locals each rule can see."""
        for name, kind, typ in self.ins.accounts:
            if kind == "new":
                self.writes[self.at[name].data] = typ.tag
                self.writes.update({self.at[name].data + k: 0 for k in range(8, typ.size, 8)})
        env, self.scopes = self.arguments(), {0: self.arguments()}
        if self.ins.outside:
            self.move(None, "account", env["sent"])
        for i, s in enumerate(self.ins.body):
            self.statement(s, env)
            self.scopes[i + 1] = dict(env)

    def arguments(self):
        env = {"U64_MAX": MAX}
        for name, typ in self.ins.args:
            at = self.ix + 8 + self.ins.arg_offset(name)
            env[name] = self.read(at, typ, old=True)
        env.update({n: self.read(self.at[n].key(), "key", old=True) 
                    for n, kind, typ in self.ins.accounts if not typ and kind not in TOKENS})
        return env

    def read(self, at, typ, old=False):
        word = lambda k: self.src.word(k) if old or k not in self.writes else self.writes[k]
        return tuple(word(at + k) for k in range(0, 32, 8)) if typ == "key" else word(at)

    def field(self, account, name, old=False):
        a, typ = self.at[account], self.types[account]
        if name == "address":
            return self.read(a.key(), "key", old=True)
        if name in ("lamports", "available"):
            held = self.read(a.at + 72, "u64", old)
            return held if name == "lamports" else held - typ.reserve if held >= typ.reserve else 0
        if name in ("supply", "decimals") and typ is None:  # a mint: bytes 36 to 43, and byte 44
            low, high = self.src.word(a.data + 32), self.src.word(a.data + 40)
            return low // (1 << 32) + high % (1 << 32) * (1 << 32) if name == "supply" else high // (1 << 32) % 256
        if typ is None:
            typ, off = TOKEN_FIELDS[name]
            return self.read(a.data + off, typ, old)
        return self.read(a.data + typ.offset(name), dict(typ.fields)[name], old)

    # --- statements ---
    def statement(self, s, env):
        if isinstance(s, A.Let):
            env[s.name] = self.value(s.expr, env)
        elif isinstance(s, Require):
            if not self.value(s.expr, env):
                raise Stop(s.code)
        elif isinstance(s, Assign):
            value, typ = self.value(s.expr, env), self.types[s.target.account]
            at = self.at[s.target.account].data + typ.offset(s.target.name)
            for k, word in enumerate(value if isinstance(value, tuple) else (value,)):
                self.writes[at + 8 * k] = word
        elif isinstance(s, Mark):
            mark = self.at[s.name]
            if self.key(mark.key()) != self.mark_key(s):
                raise Stop(ERR_ACCOUNT)
            if self.key(mark.owner()) != (0, 0, 0, 0):
                raise Stop(ERR_USED)
            self.statement(Send(amount=A.IntLit(value=MARK_RENT), source=s.payer, target=s.name), env)
            self.writes.update({mark.owner() + k: self.src.word(self.ix + 8 + self.ins.size + k) for k in range(0, 32, 8)})
        elif isinstance(s, Send) and s.source in self.ins.holders:
            amount, old = self.value(s.amount, env), {n: self.field(n, "amount") for n in (s.source, s.target)}
            if self.field(s.source, "mint") != self.field(s.target, "mint"):
                raise Stop(ERR_ACCOUNT)
            if old[s.source] < amount:
                raise Stop(ERR_FUNDS)
            if old[s.target] + amount > MAX:
                raise Stop(ERR_ARITHMETIC)
            self.writes[self.at[s.source].data + 64] = old[s.source] - amount
            self.writes[self.at[s.target].data + 64] = old[s.target] + amount
        elif isinstance(s, Send):
            held = self.field(s.source, "lamports")
            if s.amount is None:
                self.move(s.source, s.target, held)
                self.writes.update({self.at[s.source].data + k: 0 for k in range(0, self.types[s.source].size, 8)})
                return
            amount, keep = self.value(s.amount, env), self.types[s.source]
            if held - (keep.reserve if keep else 0) < amount:
                raise Stop(ERR_FUNDS)
            self.move(s.source, s.target, amount)
        elif isinstance(s, IfStmt):
            inner = dict(env)
            for t in s.then if self.value(s.cond, env) else s.otherwise:
                self.statement(t, inner)

    def move(self, source, target, amount):
        total = self.field(target, "lamports") + amount
        if total > MAX:
            raise Stop(ERR_ARITHMETIC)
        if source:
            self.writes[self.at[source].at + 72] = self.field(source, "lamports") - amount
        self.writes[self.at[target].at + 72] = total

    # --- expressions; conditions come back as True or False, splitting the case if needed ---
    def number(self, value):
        """In code a result must fit u64. In rules it is just a number."""
        if self.checked and not (value >= 0 and value <= MAX):
            raise Stop(ERR_ARITHMETIC)
        return value

    def value(self, n, env, old=False):
        if isinstance(n, A.ByteArray):
            items = []
            for expr in n.items:
                v = self.value(expr, env, old)
                if not (0 <= v <= 255):
                    raise Stop(ERR_ARITHMETIC)
                items.append(v)
            return tuple(items)
        if isinstance(n, A.ByteIndex):
            items = self.value(n.array, env, old)
            index = self.value(n.index, env, old)
            for i, item in enumerate(items):
                if index == i:
                    return item
            raise Stop(ERR_ARITHMETIC)
        if isinstance(n, (A.IntLit, A.BoolLit)):
            return n.value
        if isinstance(n, A.Ident):
            return env[n.name](old) if callable(env[n.name]) else env[n.name]
        if isinstance(n, Field):
            return self.field(n.account, n.name, old)
        if isinstance(n, A.Unary):
            if n.op == "~":
                return (~self.value(n.expr, env, old)) & MAX
            return not self.value(n.expr, env, old)
        if isinstance(n, A.BinOp):
            return self.binary(n, env, old)
        if isinstance(n, A.Compare):
            left = self.value(n.first, env, old)
            for op, right in n.ops:
                right = self.value(right, env, old)
                if not self.compare(op, left, right):
                    return False
                left = right
            return True
        if isinstance(n, A.If):
            if self.value(n.cond, env, old):
                return self.block(n.then, env, old)
            if isinstance(n.otherwise, A.Block):
                return self.block(n.otherwise, env, old)
            return None if n.otherwise is None else self.value(n.otherwise, env, old)
        if isinstance(n, A.Match):
            value = self.value(n.scrut, env, old)
            for pattern, arm in n.arms:
                if pattern.kind == "binding":
                    return self.value(arm, {**env, pattern.name: value}, old)
                if pattern.kind == "wildcard" or value == pattern.value:
                    return self.value(arm, env, old)
        if isinstance(n, A.Call):
            return self.call(n, env, old)
        raise Unproved(f"unsupported expression {type(n).__name__}")

    @staticmethod
    def compare(op, a, b):
        if isinstance(a, tuple):
            same = all(x == y for x, y in zip(a, b))
            return same if op == "==" else not same
        return bool({"==": lambda: a == b, "!=": lambda: a != b, "<": lambda: a < b, "<=": lambda: a <= b,
                     ">": lambda: a > b, ">=": lambda: a >= b}[op]())

    def binary(self, n, env, old):
        if n.op in ("&&", "||"):
            left = self.value(n.left, env, old)
            return left if left == (n.op == "||") else self.value(n.right, env, old)
        a, b = self.value(n.left, env, old), self.value(n.right, env, old)
        if n.op in "/%":
            return self.divide(a, b)[n.op == "%"]
        if n.op in ("&", "|", "^"):
            return {"&": lambda: a & b, "|": lambda: a | b, "^": lambda: a ^ b}[n.op]()
        return self.number(a + b if n.op == "+" else a - b if n.op == "-" else a * b)

    def divide(self, a, b):
        if not self.checked and not (a >= 0 and b > 0):
            raise Unproved("a rule divides by zero or by a negative number")
        if b == 0:
            raise Stop(ERR_ARITHMETIC)
        q = a // b
        return q, a - q * b

    def call(self, n, env, old):
        if n.name == "old":
            return self.value(n.args[0], env, True)
        if n.name == "trap":
            raise Stop(ERR_ARITHMETIC)
        args = [self.value(a, env, old) for a in n.args]
        if n.name == "assert":
            if not args[0]:
                raise Stop(ERR_ARITHMETIC)
            return True
        if n.name == "muldiv":
            return self.number(self.divide(args[0] * args[1], args[2])[0])
        fn = self.program.functions[n.name]
        try:
            return self.block(fn.body, {"U64_MAX": MAX, **{p: v for (p, _), v in zip(fn.params, args)}}, old)
        except _Return as result:
            return result.value

    def block(self, block, env, old):
        env = dict(env)
        for s in block.stmts:
            if isinstance(s, A.Return):
                raise _Return(self.value(s.expr, env, old))
            value = self.value(s.expr, env, old)
            if isinstance(s, A.Let):
                env[s.name] = value
        return None if block.tail is None else self.value(block.tail, env, old)

    # --- rules ---
    def rule(self, expr, env):
        self.checked = False
        try:
            return bool(self.value(expr, env))
        except Stop:
            raise Unproved("a rule calls trap() or assert()") from None
        finally:
            self.checked = True

    def account_rule(self, name, rule, before=False):
        """An ``always`` rule about one account, before or after the instruction."""
        fields = [*dict(self.types[name].fields), "lamports", "available"]
        if not before and self.writes.get(self.at[name].data) == 0:
            return True  # the account was closed
        env = {"U64_MAX": MAX, **{f: (lambda old, f=f: self.field(name, f, old or before)) for f in fields}}
        return self.rule(rule.expr, env)


def standalone_meaning(program, src):
    """Raw standalone ABI: one account, 8 data bytes, arguments without discriminators.

    Layout failures, a missing signer or writable flag, a duplicate marker other
    than 0xff, an executable account, and an owner other than the program id
    return error 1. The result word is the first 8 bytes of account data.
    """
    ins = program.instructions[0]
    if src.word(0) != 1:
        return Reject(ERR_ACCOUNT)
    flags = src.word(8) % (1 << 32)
    if flags != 0x000101FF:
        return Reject(ERR_ACCOUNT)
    if src.word(88) != 8:
        return Reject(ERR_ACCOUNT)
    ix_len_at = 8 + 88 + 8 + 10240 + 8
    ix = ix_len_at + 8
    ix_size = 8 * len(ins.args)
    if src.word(ix_len_at) != ix_size:
        return Reject(ERR_ACCOUNT)
    program_id = ix + ix_size
    if not all(src.word(48 + k) == src.word(program_id + k) for k in range(0, 32, 8)):
        return Reject(ERR_ACCOUNT)
    m = Meaning(program, ins, src)
    env = {"U64_MAX": MAX}
    for i, (name, typ) in enumerate(ins.args):
        env[name] = src.word(ix + 8 * i)
    try:
        for st in ins.body:
            standalone_statement(m, st, env)
    except Stop as stop:
        return Reject(stop.code)
    return Accept(m.writes)


def standalone_statement(m, s, env):
    if isinstance(s, Require):
        if not m.value(s.expr, env):
            raise Stop(s.code)
    elif isinstance(s, Assign):
        m.writes[96] = m.value(s.expr, env)
    elif isinstance(s, A.Let):
        env[s.name] = m.value(s.expr, env)
    elif isinstance(s, IfStmt):
        body = s.then if m.value(s.cond, env) else s.otherwise
        for t in body or ():
            standalone_statement(m, t, env)
    else:
        raise Unproved("standalone specification does not cover this statement")


def meaning(program, src, sizes=SYSTEM_SIZES):
    """The whole program as a specification, over the given account layouts."""
    if getattr(program, "standalone", False):
        return standalone_meaning(program, src)
    for ins in (layout for i in program.instructions for layout in layouts(i, sizes)):
        m = Meaning(program, ins, src)
        if m.matches():
            try:
                m.check_accounts()
                m.run()
                return Accept(m.writes)
            except Stop as stop:
                return Reject(stop.code)
    return Reject(ERR_NO_MATCH)


def _mentions(node, *names):
    if isinstance(node, (A.Call, A.Ident)) and node.name in names:
        return True
    items = vars(node).values() if isinstance(node, A.Node) else node if isinstance(node, (list, tuple)) else ()
    return any(_mentions(i, *names) for i in items)


def _mentions_old(node):
    return _mentions(node, "old")


def _anyone_sends(typ):
    """Anyone can add SOL to any account at any time, without calling the program."""
    return Instruction(name="anyone sends SOL to it", accounts=[("account", "mut", typ)], args=[("sent", "u64")],
                       outside=True)


# --- step 1: the bytes ---------------------------------------------------

def _divide_step(d):
    """Use the lemma about the shared division routine instead of re-running it."""
    def step(m):
        a, b, k = m.reg[6:9]
        for r in range(2, 10):
            m.reg[r] = None
        q = 0 if k == 0 else a * b // k
        fits = k != 0 and q <= MAX
        m.reg[0], m.reg[5] = (q, 0) if fits else (None, 1)
        return d.exits[0 if fits else 1]
    return step


def _check_divide_shell(build):
    """The few instructions around the proved division: entry test, flag and exit."""
    d, code = build.divider, Machine(build.elf, None).code
    if (code[d.entry] != (0x15, 8, d.overflow - d.entry - 1, 0) or d.start != d.entry + 1
            or d.exits != (d.done + 1, d.overflow + 1)
            or [code[i] for i in (d.done, d.exits[0], d.overflow, d.exits[1])]
            != [(0xb7, 5, 0, 0), (0x95, 0, 0, 0), (0xb7, 5, 0, 1), (0x95, 0, 0, 0)]):
        raise Unproved("the division routine does not have the expected shape")


SMALL, WIDE, CUT = 1 << 37, 1 << 50, 23  # as in compiler/program_fast.py
SHARE = 24  # the bits that a ``Short`` division leaves out of its guess


def _in_range(path, core, a, b, c):
    """The ranges in which the short division is exact. They have to hold before it, or the proof fails."""
    limits = ((c - b, WIDE - 1 - c, SMALL - 1 - a) if core.wide else (c - a, SMALL - 1 - c, WIDE - 1 - b)) + (c - 1,)
    _need(all(path.refuted(_poly(-1 - x)) for x in limits), "a short division outside its range")


def _core_lemma(build, core):
    """The short division at ``core`` leaves floor(a * b / c) in the register of a, and changes only x and z."""
    ra, rb, rc, rx, rz = core.regs
    code = Machine(build.elf, None).code
    # a *= b;  z = x;  z *= c;  a -= z.  Each wraps, so together they leave (a * b - x * c) mod 2^64.
    if [code[core.wrap + i] for i in range(4)] != [(0x2f, ra | rb << 4, 0, 0), (0xbf, rz | rx << 4, 0, 0),
                                                   (0x2f, rz | rc << 4, 0, 0), (0x1f, ra | rz << 4, 0, 0)]:
        raise Unproved("a short division does not have the expected shape")
    if len({*core.regs, 1, 10}) != 7:
        raise Unproved("a short division uses a register twice")

    def setup(path, R):
        R[ra], R[rb], R[rc] = a, b, c = path.fresh("a"), path.fresh("b"), path.fresh("c")
        low = WIDE if core.wide else SMALL
        for x in (low - 1 - c, c - 1) + ((SMALL - 1 - a, c - b) if core.wide else (WIDE - 1 - b, c - a)):
            path.assume(_poly(x))
        return a, b, c

    def goal(path, R, pc, ghost):
        a, b, c = ghost
        _need(_is_floor(path, R[ra], a * b, c), "wrong quotient")
        _need(path.equal(R[rb], b) and path.equal(R[rc], c), "an operand changed")

    def cuts(path):
        def wrap(m):
            R = m.reg
            a, b, c, x, top = R[ra], R[rb], R[rc], R[rx], 1 << CUT
            rest = a * b - x * c

            def both(u, v):
                """Two numbers shown not to be negative: neither is their product."""
                _need(path.refuted(_poly(-1 - u)) and path.refuted(_poly(-1 - v)), "a step of the argument fails")
                path.assume(_poly(u * v))
            if core.wide:  # with b = top * B + b0 and c = top * C + c0, the guess is x = floor(a * B / (C + 1)) <= a
                b0, c0 = b % top, c % top
                both(a, c // top - b // top)
                _need(path.refuted(_poly(x - a - 1)), "the guess is too large")
                path.assume(_poly(a - x))
                both(x, top - 1 - c0)
                both(a, top - 1 - b0)
                both(a, b0)
                both(x, c0)
            _need(path.refuted(_poly(-1 - rest)) and path.refuted(_poly(rest - W)), "the remainder does not fit")
            R[ra], R[rz] = rest, None
            return core.wrap + 4
        return {core.wrap: wrap}
    return _lemma(build.elf, core.start, (core.end,), setup, goal, cuts)


def _core_step(core):
    """Use the lemma about a short division instead of running it again."""
    ra, rb, rc, rx, rz = core.regs

    def step(m):
        R = m.reg
        a, b, c = R[ra], R[rb], R[rc]
        _in_range(m.input.path, core, a, b, c)
        R[ra], R[rx], R[rz] = a * b // c, None, None
        return core.end
    return step


def _short_ranges(core, a, b, c, x, z):
    """What has to hold before a ``Short`` division (compiler/program_order.py): each of these is at least zero."""
    top = 1 << SHARE
    out = [c - 1, b - x * top, x * top + top - 1 - b, *(most - v for most, v in zip(core.most, (a, b, c)))]
    return out + ([c - b, z * top - c - 1, c + 2 * top - z * top] if core.wide else [c - a])


def _short_lemma(build, core):
    """``core`` leaves floor(a * b / c) in the register of a, if x = floor(b / 2^24), and changes only x and z.

    With b = 2^24 * x + b0 the guess q is floor(a * x / c) * 2^24, or floor(a * x / z) if it is wide. It is never too
    large, and a * b - q * c fits 64 bits, so one more division settles the rest.
    """
    ra, rb, rc, rx, rz = core.regs
    code, top, most_a = Machine(build.elf, None).code, 1 << SHARE, core.most[0]
    if [code[core.wrap + i] for i in range(4)] != [(0x2f, ra | rb << 4, 0, 0), (0xbf, rz | rx << 4, 0, 0),
                                                   (0x2f, rz | rc << 4, 0, 0), (0x1f, ra | rz << 4, 0, 0)]:
        raise Unproved("a short division does not have the expected shape")
    if len({*core.regs, 1, 10}) != 7:
        raise Unproved("a short division uses a register twice")

    def both(path, u, v):
        """Two numbers shown not to be negative: neither is their product."""
        _need(path.refuted(_poly(-1 - u)) and path.refuted(_poly(-1 - v)), "a step of the argument fails")
        path.assume(_poly(u * v))

    def setup(path, R):
        a, x, b0, c = path.fresh("a"), path.fresh("x"), path.fresh("b0", top), path.fresh("c")
        b = x * top + b0
        z = path.fresh("z") if core.wide else None
        for p in _short_ranges(core, a, b, c, x, z):
            path.assume(_poly(p))
        both(path, most_a - a, x)
        both(path, a, top - 1 - b0)
        both(path, a, b0)
        R[ra], R[rb], R[rc], R[rx], R[rz] = a, b, c, x, z
        return a, b, c, x, b0, z

    def goal(path, R, pc, ghost):
        a, b, c, *_ = ghost
        _need(_is_floor(path, R[ra], a * b, c), "wrong quotient")
        _need(path.equal(R[rb], b) and path.equal(R[rc], c), "an operand changed")

    def cuts(path):
        def wrap(m):
            R = m.reg
            a, b, c, q, z = R[ra], R[rb], R[rc], R[rx], R[rz]
            if core.wide:
                x = b // top  # the same x as before
                both(path, a, z - x)
                _need(path.refuted(_poly(q - a - 1)), "the guess is too large")
                path.assume(_poly(a - q))
                both(path, q, z * top - c)
                both(path, q, c + 2 * top - z * top)
            rest = a * b - q * c
            _need(path.refuted(_poly(-1 - rest)) and path.refuted(_poly(rest - W)), "the remainder does not fit")
            R[ra], R[rz] = rest, None
            return core.wrap + 4
        return {core.wrap: wrap}
    return _lemma(build.elf, core.start, (core.end,), setup, goal, cuts)


def _short_step(core):
    """Use the lemma about a ``Short`` division instead of running it again."""
    ra, rb, rc, rx, rz = core.regs

    def step(m):
        R, path = m.reg, m.input.path
        a, b, c = R[ra], R[rb], R[rc]
        nonzero, *ranges = _short_ranges(core, a, b, c, R[rx], R[rz])
        for divisor in (nonzero, R[rz] - 1) if core.wide else (nonzero,):
            _need(path.refuted(_poly(-1 - divisor)), "a short division by zero")
        # The program may check a range afterwards. Until then a result outside the ranges could be any number.
        if all(p >= 0 for p in ranges):
            R[ra] = a * b // c
        else:
            name = named("any", core.start, *(frozenset(_poly(R[r]).items()) for r in core.regs))
            R[ra] = Sym(path, {(name,): 1}) if name in path.names else path.fresh(name)
        R[rx] = R[rz] = None
        return core.end
    return step


def prove_bytes(build, sizes=SYSTEM_SIZES):
    cuts, lemmas = {}, {}
    if build.divider:
        d = build.divider
        _check_divide_shell(build)
        lemmas = amm_lemmas(build.elf, Divider(None, d.start, d.split, d.normal, d.done, d.overflow))
        cuts = {d.entry: _divide_step(d)}
    for i, core in enumerate(build.cores):
        lemma, step = (_short_lemma, _short_step) if isinstance(core, Short) else (_core_lemma, _core_step)
        lemmas[f"short division {i + 1}"] = lemma(build, core)
        cuts[core.start] = step(core)

    cases = compared_words(build.elf)  # account flags: byte by byte in the source, all at once in fast instructions

    def check(path):
        machine = Machine(build.elf, Input(path, cases))
        want = meaning(build.program, machine.input, sizes)
        compare(path, machine, machine.run(cuts=cuts), want)
    return {**explore(check, light=True), **({"lemmas": lemmas} if lemmas else {})}


# --- step 2: the rules ---------------------------------------------------

def rules_of(program):
    """Every (instruction, label, line, check) to prove; ``check(m)`` runs after success."""
    for ins in program.instructions:
        for rule in ins.ensures:
            yield ins, f"ensure {rule.text}", rule.line, lambda m, r=rule: m.rule(r.expr, m.scopes[r.after])
        for name, kind, typ in ins.accounts:
            if kind in ("mut", "new"):
                for rule in typ.rules:
                    if kind == "mut" or not _mentions_old(rule.expr):
                        yield (ins, f"always {rule.text} ({name}: {typ.name})", rule.line,
                               lambda m, n=name, r=rule: m.account_rule(n, r))


    for typ in program.accounts.values():
        for rule in typ.rules:
            if _mentions(rule.expr, "lamports", "available"):
                yield (_anyone_sends(typ), f"always {rule.text} ({typ.name})", rule.line,
                       lambda m, r=rule: m.account_rule("account", r))


def _run_with_assumptions(m):
    """Run one instruction from any state its accounts can be in. False if it does not apply."""
    for name, kind, typ in m.ins.accounts:
        for rule in typ.rules if kind in ("mut", "read") else ():
            if not _mentions_old(rule.expr) and not m.account_rule(name, rule, before=True):
                return False
    try:
        if not m.ins.outside:
            m.check_accounts()
        m.run()
    except Stop:
        return False
    return True


def prove_rule(build, ins, check, sizes=SYSTEM_SIZES):
    """None if proved for every layout in ``sizes``, otherwise (reason, example or None)."""
    return next(filter(None, (_prove_rule(build, layout, check) for layout in layouts(ins, sizes))), None)


def _prove_rule(build, ins, check):
    broken, succeeded = [], []

    def visit(path):
        broken.clear()
        m = Meaning(build.program, ins, Input(path))
        if _run_with_assumptions(m):
            succeeded.append(1)
            if not check(m):
                broken.append(path)
                raise Unproved("broken")
    try:
        explore(visit, light=True)
        # A rule about an instruction that always fails would hold for the wrong reason.
        return None if succeeded else ("this instruction can never succeed", None)
    except Unproved as error:
        if not broken:
            return str(error), None
    example = find_example(build, ins, check, broken[0])
    return ("there is an input that breaks it", example) if example else (
        "could not be decided: no proof and no breaking input found", None)


# --- rules about any number of calls -------------------------------------

# The checked version of lean/Once.lean. tests/test_program.py runs Lean on it and compares.
ONCE_SHA256 = "8691e714d6f42c9b0f5a9a39b912557c707beadee47e10c7499e832209c41612"


class _After:
    """The input of the next call: the same accounts and data, as the last call left them."""

    def __init__(self, src, writes):
        self.src, self.writes, self.byte, self.pda = src, writes, src.byte, src.pda

    def word(self, off):
        return self.writes[off] if off in self.writes else self.src.word(off)


def _refuses_a_repeat(build, m):
    """Does the same call fail when it is sent again right away?"""
    again = _After(m.src, m.writes)
    if isinstance(m.src, Bytes):  # an example: ask the compiled program itself
        machine = Machine(build.elf, again)
        return machine.run()[0] != "exit" or machine.reg[0] != 0
    second = Meaning(build.program, m.ins, again)
    try:
        second.check_accounts()
        second.run()
    except Stop:
        return True
    return False


def prove_once(build, ins, rule, sizes=SYSTEM_SIZES):
    """No value of ``rule.arg`` is accepted twice for the same account. Returns the result's fields.

    One field of the account has to act as a counter. Z3 proves two facts about it:

    * this instruction only succeeds when  field before <= value < field after
    * nothing else lowers the field, or closes the account

    ``lean/Once.lean`` proves, for every program and any number of calls, that these two
    facts are enough. Other instructions cannot touch the account at all: its tag makes
    ``new`` and every other account type refuse it.
    """
    if ins.mark and (ins.mark.arg, ins.mark.account) == (rule.arg, rule.account):
        return prove_marked(build, ins, sizes)
    program, typ = build.program, next(t for n, _, t in ins.accounts if n == rule.account)
    tags = [t.tag for t in program.accounts.values()]
    if 0 in tags or len(set(tags)) != len(tags):
        return {"status": "not proved", "reason": "two account types cannot be told apart"}

    failure = prove_rule(build, ins, lambda m: _refuses_a_repeat(build, m), sizes)
    if failure and failure[1]:
        return {"status": "broken", "reason": "the same call works twice in a row", "example": failure[1]}

    def closed(m, name):
        return m.writes.get(m.at[name].data) == 0

    def counts(m, f):
        value = m.arguments()[rule.arg]
        return not closed(m, rule.account) and m.field(rule.account, f, True) <= value < m.field(rule.account, f)

    why = None
    for f in [n for n, t in typ.fields if t == "u64"]:
        if prove_rule(build, ins, lambda m: bool(counts(m, f)), sizes):
            continue
        facts = [f"{ins.name}: old({rule.account}.{f}) <= {rule.arg} < {rule.account}.{f}"]
        for other in program.instructions:
            for name, kind, t in other.accounts:
                if kind != "mut" or t is not typ or (other is ins and name == rule.account):
                    continue
                failure = prove_rule(build, other, lambda m: not closed(m, name), sizes)
                reason = f"{other.name} can close {name}, and a new {typ.name} at the same address would accept old values"
                if not failure:
                    failure = prove_rule(build, other, lambda m: bool(m.field(name, f) >= m.field(name, f, True)), sizes)
                    reason = f"{other.name} can lower {name}.{f}, and old values would work again"
                if failure:
                    if not failure[1]:
                        reason = f"could not show that {other.name} leaves {name}.{f} alone or raises it: {failure[0]}"
                    why = why or {"status": "not proved", "reason": reason, **({"example": failure[1]} if failure[1] else {})}
                    break
                facts.append(f"{other.name}: {name}.{f} >= old({name}.{f})")
            else:
                continue
            break
        else:
            return {"status": "proved", "counter": f, "facts": facts, "theorem": "Crust.Once.never_twice",
                    "theorem_sha256": ONCE_SHA256}
    return why or {"status": "not proved",
                   "reason": f"no field of {typ.name} counts past {rule.arg}; for example, "
                             f"'require {rule.arg} == {rule.account}.next;' and then add 1 to it"}


def prove_marked(build, ins, sizes=SYSTEM_SIZES):
    """The same promise, kept by ``mark``: one permanent empty account for each ID that was used.

    An ID counts as used once its address belongs to this program. Z3 proves:

    * this instruction only succeeds when the ID's address belonged to nobody, and claims it
      with enough SOL to keep the account alive
    * no instruction takes such an account away or lowers its SOL

    ``marked_never_twice`` in ``lean/Once.lean`` proves that this is enough. It needs only that the
    same ID always leads to the same address, not that different IDs lead to different ones.
    """
    s = ins.mark

    def ours(m):
        return m.key(m.ix + 8 + m.ins.size)

    def owner(m, name):
        return m.read(m.at[name].owner(), "key")

    def claims(m):
        mark = m.at[s.name]
        return (m.key(mark.key()) == m.mark_key(s) and m.key(mark.owner()) == (0, 0, 0, 0)
                and owner(m, s.name) == ours(m) and m.field(s.name, "lamports") >= MARK_RENT)

    failure = prove_rule(build, ins, claims, sizes)
    if failure:
        return {"status": "not proved", "reason": f"could not show that {rule_name(ins)} leaves a mark: {failure[0]}"}
    facts = [f"{ins.name}: the address for {s.arg} belonged to nobody before, and to this program after"]
    for other in build.program.instructions:
        # Every account of a declared type holds data, and a mark holds none, so only these could be one.
        for name, kind, typ in other.accounts:
            if typ or kind in TOKENS:
                continue
            # A wallet belongs to the system program, whose address is zero. Ours never is.
            failure = prove_rule(build, other, lambda m: ours(m) == (0, 0, 0, 0) or m.key(m.at[name].owner()) != ours(m) or (
                owner(m, name) == ours(m) and bool(m.field(name, "lamports") >= m.field(name, "lamports", True))), sizes)
            if failure:
                return {"status": "not proved",
                        "reason": f"could not show that {other.name} leaves marks alone ({name}): {failure[0]}"}
    facts.append("no instruction takes a mark away or lowers its SOL")
    return {"status": "proved", "counter": None, "facts": facts, "theorem": "Crust.Once.marked_never_twice",
            "theorem_sha256": ONCE_SHA256}


def rule_name(ins):
    return f"{ins.name} (mark {ins.mark.arg} per {ins.mark.account})"


class Bytes:
    """A concrete input. Words that were not given are zero."""

    def __init__(self, words):
        self.words = words

    def word(self, off):
        return self.words.get(off, 0)

    def byte(self, off):
        return self.word(off & ~7) >> 8 * (off & 7) & 255

    def pda(self, seed, program):
        address, bump = find_address(b"".join(struct.pack(f"<{len(p)}Q", *p) for p in seed), struct.pack("<4Q", *program))
        return [*struct.unpack("<4Q", address), bump]


def find_address(seed, program):
    """Solana's derived address for seeds joined together: the first hash that is not a point on the ed25519 curve."""
    p = 2**255 - 19
    d = -121665 * pow(121666, -1, p) % p
    for bump in range(255, -1, -1):
        digest = hashlib.sha256(seed + bytes([bump]) + program + b"ProgramDerivedAddress").digest()
        y = int.from_bytes(digest, "little") & (1 << 255) - 1
        square = (y * y - 1) * pow(d * y * y + 1, -1, p) % p
        if square and pow(square, (p - 1) // 2, p) != 1:
            return digest, bump
    raise ValueError("no derived address")


def complete(program, ins, words):
    """Fill in the parts of an input that make the instruction apply."""
    m = Meaning(program, ins, Bytes({}))
    raw = {0: len(ins.accounts), m.ix: ins.size, m.ix + 8: ins.tag, **words}
    owner = [int.from_bytes(bytes([7] * 8), "little")] * 4
    for i, (name, kind, typ) in enumerate(ins.accounts):
        a = m.at[name]
        raw[a.at] = 255 | (kind in SIGNS) << 8 | (kind in WRITES) << 16
        raw[a.at + 80] = a.data_len
        if kind == "token_program":
            raw.update({a.key() + 8 * k: w for k, w in enumerate(TOKEN_PROGRAM)})
        if kind in TOKENS:
            raw.update({a.owner() + 8 * k: w for k, w in enumerate(TOKEN_PROGRAM)})
            raw[a.data + 104] = raw.get(a.data + 104, 0) % (1 << 32) + (1 << 32)
        if kind == "mint":
            raw.update({a.owner() + 8 * k: w for k, w in enumerate(TOKEN_PROGRAM)})
            raw[a.data] = raw.get(a.data, 0) >> 32 << 32
            raw[a.data + 40] = raw.get(a.data + 40, 0) % (1 << 40) + (1 << 40)
            raw[a.data + 48] = raw.get(a.data + 48, 0) >> 16 << 16
        if kind not in ("system", "token_program") and not any(a.key() + k in words for k in range(0, 32, 8)):
            raw[a.key()] = i + 1
        if typ:
            raw[a.data] = 0 if kind == "new" else typ.tag
            for k in range(4):
                raw[m.ix + 8 + ins.size + 8 * k] = owner[k]
                raw[a.owner() + 8 * k] = struct.unpack("<4Q", typ.owner)[k] if typ.owner else owner[k]
    real = Meaning(program, ins, Bytes(raw))
    keys = {name: (real.at[name].data + 32, holder) for name, holder in ins.holders.items()}
    keys.update({n: (real.at[n].key(), n[:-len(authority_name(""))]) for n, kind, _ in ins.accounts if kind == "authority"})
    for at, holder in keys.values():
        raw.update({at + 8 * k: w for k, w in enumerate(real.holder_key(holder))})
    if ins.mark:
        raw.update({real.at[ins.mark.name].key() + 8 * k: w for k, w in enumerate(real.mark_key(ins.mark))})
    return raw


def breaks(build, ins, check, words):
    """Does the compiled program accept this input and break the rule?"""
    src = Bytes(complete(build.program, ins, words))
    m = Meaning(build.program, ins, src)
    if not _run_with_assumptions(m) or check(m):
        return None
    if ins.outside:
        return m
    machine = Machine(build.elf, src)
    kind, _ = machine.run()
    if kind != "exit" or machine.reg[0] != 0:
        return None
    return m if all(machine.final(k) == v for k, v in m.writes.items()) else None


def find_example(build, ins, check, path):
    for bound in (10, 10_000, MAX):
        solver, var = z3.Solver(), {}
        solver.set("timeout", 4000)

        def term(p):
            total = z3.IntVal(0)
            for m, c in p.items():
                t = z3.IntVal(c)
                for name in m:
                    if name not in var:
                        var[name] = z3.Int(name)
                        solver.add(var[name] >= 0, *([var[name] <= bound] if name.startswith("in") else []))
                    t = t * var[name]
                total = total + t
            return total
        for fact in path.facts:
            if any(fact):
                bounds = len(fact) == 2 and fact.get(()) == MAX
                if not bounds:
                    solver.add(term(fact) >= 0)
        if solver.check() == z3.sat:
            model = solver.model()
            words = {int(n[2:]): model.eval(v, True).as_long() for n, v in var.items() if n.startswith("in")}
            found = breaks(build, ins, check, words)
            if found:
                return describe(found)
    rng = random.Random(1)
    offsets = [int(n[2:]) for n in path.names if n.startswith("in")]
    for _ in range(3000):
        words = {o: rng.choice((0, 1, 2, 3, 999, (10 ** 3), MAX, rng.randrange(1 << rng.randrange(1, 65)))) for o in offsets}
        found = breaks(build, ins, check, words)
        if found:
            return describe(found)
    return None


def describe(m):
    """The breaking input and its effect, using the author's names."""
    show = lambda v: "0x" + b"".join(struct.pack("<Q", w) for w in v).hex() if isinstance(v, tuple) else v
    out = {"values": {n: show(m.scopes[0][n]) for n, _ in m.ins.args}, "before": {}, "after": {}}
    moves = {m.at[n].at + 72 for n, _, _ in m.ins.accounts} & set(m.writes)
    for name, kind, typ in m.ins.accounts:
        if kind in TOKENS:
            out["before"][f"{name}.amount"] = m.field(name, "amount", True)
            out["after"][f"{name}.amount"] = m.field(name, "amount")
        if moves and kind not in ("system", "token_program", "authority", "mark", *TOKENS):
            out["before"][f"{name}.lamports"] = m.field(name, "lamports", True)
            out["after"][f"{name}.lamports"] = m.field(name, "lamports")
        if typ:
            for f, _ in typ.fields:
                if kind != "new":
                    out["before"][f"{name}.{f}"] = show(m.field(name, f, True))
                if kind != "read":
                    out["after"][f"{name}.{f}"] = show(m.field(name, f))
    return out


def _rule_result(build, sizes, ins, label, line, check):
    result = {"instruction": ins.name, "rule": label, "line": line, "status": "proved"}
    failure = prove_rule(build, ins, check, sizes)
    if failure:
        reason, example = failure
        result.update(status="broken" if example else "not proved", reason=reason,
                      **({"example": example} if example else {}))
    return result


def _tasks(build, sizes):
    """Everything to prove, in the order the receipt lists it: the bytes, each rule, each ``once``."""
    def prove_the_bytes():
        try:
            return {"status": "proved", **prove_bytes(build, sizes)}
        except Unproved as error:
            return {"status": "not proved", "reason": str(error)}
    out = [prove_the_bytes]
    out += [lambda r=rule: _rule_result(build, sizes, *r) for rule in rules_of(build.program)]
    out += [lambda i=ins, r=rule: {"instruction": i.name, "rule": f"once {r.text}", "line": r.line,
             **prove_once(build, i, r, sizes)}
            for ins in build.program.instructions for rule in ins.once]
    return out


_worker = []


def _start_worker(build, network, elf_sha256):
    """Install the parent's compiled ``Build``. Workers do not compile again.

    The ELF pin is checked here and again before every task, so a worker proves
    the same bytes the parent compiled.
    """
    if hashlib.sha256(build.elf).hexdigest() != elf_sha256:
        raise Unproved("the worker received compiled bytes that do not match the pin")
    _worker[:] = [build.elf, *_tasks(build, network_sizes(network))]


def _run_task(task):
    index, elf_sha256 = task
    if hashlib.sha256(_worker[0]).hexdigest() != elf_sha256:
        raise Unproved("another process compiled the source to different bytes")
    return _worker[1 + index]()


def prove_program(source, build=None, network="both", jobs=1, optimize=False):
    """Compile and prove. ``status`` is "proved" only if the bytes and every rule are.

    The proof covers the layouts of the compile-time ``network`` target, and the
    receipt names it: a "devnet" proof says nothing about the mainnet layout.
    A ``build`` passed in must have been compiled for the same target.

    ``jobs`` processes share the work. The receipt is the same apart from the time it took.
    Compilation happens once in the parent; workers receive that ``Build`` and
    check ``elf_sha256`` before proving.
    """
    start = time.time()
    build = build or compile_program(source, network, optimize)
    tasks, elf_sha256 = _tasks(build, network_sizes(network)), hashlib.sha256(build.elf).hexdigest()
    if jobs > 1:
        import multiprocessing
        with multiprocessing.get_context("spawn").Pool(jobs, _start_worker, (build, network, elf_sha256)) as pool:
            done = pool.map(_run_task, [(i, elf_sha256) for i in range(len(tasks))], chunksize=1)
    else:
        done = [task() for task in tasks]
    row = {"schema": "crust/program-proof/v1", "program": build.program.name, "network": network,
           "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
           "elf_sha256": elf_sha256, "elf_bytes": len(build.elf),
           "toolchain": toolchain(), "bytes": done[0], "rules": done[1:],
           "limits": LIMITS_PROGRAM + [LIMIT_MARK] * any(i.mark for i in build.program.instructions)}
    if optimize:
        row["optimize"] = True
    ok = all(r["status"] == "proved" for r in done)
    row.update(status="proved" if ok else "not proved", seconds=round(time.time() - start, 1))
    return row


def check_receipt(source, receipt):
    """Prove the source again and list every way the result differs from the receipt. Empty means it holds.

    Nothing in the receipt is trusted. The toolchain and timings may differ; the bytes and verdicts may not.
    """
    if not isinstance(receipt, dict) or receipt.get("schema") != "crust/program-proof/v1":
        return ["this is not a crust/program-proof/v1 receipt"]
    network = receipt.get("network", "both")
    if network not in ("both", "devnet", "mainnet"):
        return [f"the receipt names an unknown network: {network!r}"]
    digest = hashlib.sha256(source.encode()).hexdigest()
    if receipt.get("source_sha256") != digest:
        return [f"source_sha256: the receipt is about {receipt.get('source_sha256')}, this file is {digest}"]
    if receipt.get("optimize", True) is not True:
        return ["the receipt has an unknown value for optimize"]
    fresh = prove_program(source, network=network, optimize="optimize" in receipt)
    wrong = [f"{key}: the receipt says {receipt.get(key)!r}, this run says {fresh[key]!r}"
             for key in ("program", "elf_sha256", "elf_bytes", "limits", "status") if receipt.get(key) != fresh[key]]
    try:
        verdicts = lambda row: [(r["instruction"], r["rule"], r["line"], r["status"]) for r in row["rules"]]
        if receipt["bytes"]["status"] != fresh["bytes"]["status"]:
            wrong.append("bytes: a different verdict")
        if verdicts(receipt) != verdicts(fresh):
            wrong.append("rules: different rules or verdicts")
    except (KeyError, TypeError):
        wrong.append("the receipt is missing its verdicts")
    if fresh["status"] != "proved":
        wrong.append("this program is not proved")
    return wrong


def report(row, filename="program"):
    """The result in plain text."""
    out = [f"{'proved' if row['bytes']['status'] == 'proved' else 'NOT PROVED':10}  the compiled bytes do what the source says"
           + (f": {row['bytes']['reason']}" if "reason" in row["bytes"] else "")]
    for r in row["rules"]:
        out.append(f"{'proved' if r['status'] == 'proved' else r['status'].upper():10}  {r['instruction']}: {r['rule']}")
        if r["status"] == "proved":
            continue
        out.append(f"            {filename}:{r['line']}: {r['reason']}")
        for title, values in r.get("example", {}).items():
            if values:
                out.append(f"            {title}: " + ", ".join(f"{k} = {short(v)}" for k, v in values.items()))
    if not row["rules"]:
        out.append("            no rules written: add 'ensure', 'always' or 'once' to say what must hold")
    done = sum(r["status"] == "proved" for r in row["rules"])
    out.append(f"{row['program']}: {row['status'].upper()}. {done} of {len(row['rules'])} rules, "
               f"{row['elf_bytes']} bytes, {row['seconds']} s")
    return "\n".join(out)


def short(value):
    """Keys are long, and an example rarely turns on more than their first bytes."""
    return f"{value[:10]}…" if isinstance(value, str) and len(value) > 12 else value


LIMITS_PROGRAM = [
    "Proves the compiled instructions against the meaning of the source, and the rules written in it.",
    "A rule you did not write is not checked.",
    "A 'once' rule holds for as long as the account exists. Lean checks the step from single calls to any number of "
    "calls; that the two proved facts are the ones the theorem asks for is read off by hand.",
    *LIMITS[1:],
]
# Added only for a program that uses 'mark', so every other receipt stays the same.
LIMIT_MARK = ("A 'once' rule kept by 'mark' holds for good: Solana keeps an account that is rent-exempt, and only this "
              "program could change one it owns.")
