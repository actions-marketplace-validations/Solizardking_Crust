"""Prove one x402 release ELF against ``chains/demos/x402_release.crust``.

The engine executes the shipped sBPF bytes symbolically. Every account field,
flag, length, lamport balance, rent epoch, instruction byte, the clock and the
program id are free variables. At each exit Z3 looks for an input on which the
bytes and the release specification disagree. ``unsat`` on every path means
there is no such input in this model.

The specification has two parts:

* the rules ``releaseError``, ``feeOf`` and ``recipientOf``, evaluated from the
  Crust source by ``evaluate`` below. That evaluator shares only the parser with
  the compiler, not the lowering;
* the adapter contract in ``specification``: which accounts are acceptable,
  which facts feed the rules, which bytes change, and the exact two SPL Token
  transfers.

What a proof covers
    exit code on every path; on success, every input byte (changed and
    unchanged), and the program id, accounts, data and signer seeds of each
    transfer; on rejection, that no transfer was attempted.

What is assumed, not proved
    the sBPF semantics in this file, the loader, the serialized input layout,
    that runtime calls behave as described in ``Machine.syscall``, that a failed
    transfer aborts the transaction, and the SPL Token program itself.
"""
from __future__ import annotations

import hashlib
import json
import struct
import time

import z3

from compiler import ast_nodes as A
from compiler import sbpf_x402_release as X
from compiler.anchor_idl import account_discriminator, instruction_discriminator
from compiler.sbpf_finance_wide import elf

SCHEMA = "crust/x402-release-proof/v1"
MASK = (1 << 64) - 1
INPUT = 0x4_0000_0000
STACK_TOP = 0x2_0000_0000 + 0x1000
STACK_BOTTOM = 0x2_0000_0000
HEADER = 120
INVALID = "invalid"


class Unproved(Exception):
    """The engine met something it does not model. Never reported as a proof."""


# -- terms -------------------------------------------------------------------
def bv(x, width=64):
    return z3.BitVecVal(x, width) if isinstance(x, int) else x


def norm(e):
    if isinstance(e, int):
        return e & MASK
    e = z3.simplify(e)
    return e.as_long() if z3.is_bv_value(e) else e


def split_bytes(value, count):
    """Little-endian bytes of an int or a bit-vector."""
    if isinstance(value, int):
        return [(value >> (8 * k)) & 0xff for k in range(count)]
    return [z3.simplify(z3.Extract(8 * k + 7, 8 * k, value)) for k in range(count)]


def join_bytes(parts):
    if all(isinstance(p, int) for p in parts):
        return sum(p << (8 * k) for k, p in enumerate(parts))
    word = z3.Concat(*[bv(p, 8) for p in reversed(parts)]) if len(parts) > 1 else bv(parts[0], 8)
    if word.size() < 64:
        word = z3.ZeroExt(64 - word.size(), word)
    return norm(word)


def same(left, right):
    """Z3 condition that two byte lists are equal."""
    if len(left) != len(right):
        return z3.BoolVal(False)
    return z3.And(*[bv(a, 8) == bv(b, 8) for a, b in zip(left, right)])


def hard(term):
    """A quotient, a remainder, or a product of two unknowns."""
    kind = term.decl().kind()
    if kind == z3.Z3_OP_BMUL:                   # Z3 also writes -x as a constant multiple
        return sum(not z3.is_bv_value(c) for c in term.children()) > 1
    return kind in (z3.Z3_OP_BUDIV, z3.Z3_OP_BUDIV_I, z3.Z3_OP_BUREM, z3.Z3_OP_BUREM_I)


class Abstraction:
    """Replace products and quotients by unconstrained variables.

    Equal terms get the same variable and nothing else is assumed about them, so
    every real input is still represented. If a claim is impossible after the
    replacement it is impossible for the real arithmetic too. The converse does
    not hold, so a ``sat`` answer here is never reported as a counterexample.
    """

    def __init__(self):
        self.names = {}

    def __call__(self, term):
        term = z3.simplify(term)
        pairs, seen, stack = [], set(), [term]
        while stack:
            t = stack.pop()
            if t.get_id() in seen:
                continue
            seen.add(t.get_id())
            if z3.is_bv(t) and hard(t):
                if t.get_id() not in self.names:
                    self.names[t.get_id()] = (t, z3.BitVec(f"product{len(self.names)}", t.size()))
                pairs.append(self.names[t.get_id()])
            else:
                stack.extend(t.children())
        return z3.substitute(term, *pairs) if pairs else term


# -- the serialized input ----------------------------------------------------
class Inputs:
    """Symbolic account records and instruction data, one variable per field."""

    FIELDS = {
        X.ESCROW: (("disc", 8), ("sender", 32), ("recipient", 32), ("arbiter", 32), ("mint", 32),
                   ("amount", 8), ("fee_bps", 2), ("nonce", 8), ("hash", 32), ("status", 1),
                   ("created_at", 8), ("expires_at", 8), ("released_at", 8)),
        X.STATE: (("disc", 8), ("authority", 32), ("total_escrows", 8), ("total_volume", 8),
                  ("fee_rate", 2)),
        X.NONCE: (("disc", 8), ("nonce", 8), ("hash", 32), ("used", 1)),
    }
    TOKEN_FIELDS = (("mint", 32), ("owner", 32), ("amount", 8), ("rest", 93))

    def __init__(self):
        self.fixed, self.tail, self.field = {}, {}, {}
        self.count = z3.BitVec("account_count", 64)
        self._put(self.fixed, 0, "count", self.count, 8)
        for index, size in enumerate(X.DATA_LEN):
            at = X.STARTS[index]
            for name, off, width in (("dup", 0, 1), ("signer", 1, 1), ("writable", 2, 1),
                                     ("executable", 3, 1), ("pad", 4, 4), ("key", X.KEY, 32),
                                     ("program", X.OWNER, 32), ("lamports", X.LAMPORTS, 8),
                                     ("len", X.LEN, 8)):
                self._field(self.fixed, index, name, at + off, width)
            if size is None:
                continue
            fields = self.FIELDS.get(index, self.TOKEN_FIELDS if size == 165 else ())
            off = at + X.DATA
            for name, width in fields:
                self._field(self.fixed, index, "data." + name, off, width)
                off += width
            assert off == at + X.DATA + size
            self._field(self.fixed, index, "rent_epoch",
                        at + X.DATA + X.align8(size) + X.MAX_PERMITTED_DATA_INCREASE, 8)
        # The token program's data length is free, so everything after it sits at
        # a symbolic address. That tail is a second region with its own offsets.
        length = self.get(X.TOKEN, "len")
        self.tail_base = z3.simplify(
            z3.BitVecVal(INPUT + X.STARTS[X.TOKEN] + X.DATA + X.MAX_PERMITTED_DATA_INCREASE + 8, 64)
            + ((length + 7) & z3.BitVecVal(MASK - 7, 64)))
        for name, off, width in (("ix_len", 0, 8), ("tag", X.IX_TAG, 8), ("ix_hash", X.IX_HASH, 32),
                                 ("program_id", X.IX_PROGRAM, 32)):
            self._field(self.tail, "ix", name, off, width)
        self.now = z3.BitVec("clock.unix_timestamp", 64)

    def _put(self, region, off, name, var, width):
        for k, byte in enumerate(split_bytes(var, width)):
            region[off + k] = byte

    def _field(self, region, index, name, off, width):
        var = z3.BitVec(f"{index}.{name}", 8 * width)
        self.field[index, name] = var
        self._put(region, off, name, var, width)

    def get(self, index, name):
        return self.field[index, name]

    def u64(self, index, name):
        var = self.get(index, name)
        return var if var.size() == 64 else z3.ZeroExt(64 - var.size(), var)

    def canonical_prefix(self, index):
        """What must already hold before record ``index`` may be located."""
        facts = [self.count == len(X.DATA_LEN)]
        for i in range(index):
            facts += [self.get(i, "dup") == 255, self.get(i, "len") == X.DATA_LEN[i]]
        return z3.And(*facts)

    def canonical_tail(self):
        return z3.And(self.canonical_prefix(X.TOKEN), self.get(X.TOKEN, "dup") == 255,
                      z3.ULE(self.get(X.TOKEN, "len"), X.MAX_DATA_LEN))


# -- the machine -------------------------------------------------------------
class State:
    def __init__(self, inputs):
        self.reg = [0] * 11
        self.reg[1], self.reg[10] = INPUT, STACK_TOP
        self.fixed, self.tail, self.stack = dict(inputs.fixed), dict(inputs.tail), {}
        self.pc, self.steps = 0, 0
        self.located, self.pdas, self.calls = -1, [], []

    def fork(self):
        s = State.__new__(State)
        s.reg = list(self.reg)
        s.fixed, s.tail, s.stack = dict(self.fixed), dict(self.tail), dict(self.stack)
        s.pc, s.steps, s.located = self.pc, self.steps, self.located
        s.pdas, s.calls = list(self.pdas), list(self.calls)
        return s


ALU = {0x0f: "add", 0x1f: "sub", 0x2f: "mul", 0x3f: "div", 0x4f: "or", 0x5f: "and",
       0x6f: "lsh", 0x7f: "rsh", 0x9f: "mod", 0xaf: "xor"}
JMP = {0x1d: "eq", 0x5d: "ne", 0x2d: "gt", 0x3d: "ge", 0xad: "lt", 0xbd: "le"}
LOADS = {0x71: 1, 0x69: 2, 0x61: 4, 0x79: 8}
STORES = {0x73: 1, 0x7b: 8, 0x72: 1, 0x7a: 8}


def is_zero(term):
    """``term == 0`` as a condition on its parts.

    An OR is zero when both sides are, and an XOR is zero when its sides are
    equal. The program compares 32-byte keys by OR-ing XORs, so this turns those
    chains back into equalities.
    """
    if isinstance(term, int):
        return z3.BoolVal(term == 0)
    kind = term.decl().kind()
    if kind == z3.Z3_OP_BOR:
        return z3.And(*[is_zero(c) for c in term.children()])
    if kind == z3.Z3_OP_BXOR and term.num_args() == 2:
        return z3.simplify(term.arg(0) == term.arg(1))
    if kind == z3.Z3_OP_ITE:
        return z3.simplify(z3.If(term.arg(0), is_zero(term.arg(1)), is_zero(term.arg(2))))
    return z3.simplify(term == 0)


def negated(term):
    """``x`` when ``term`` is ``0 - x`` as built by ``alu``, else ``None``."""
    if not isinstance(term, int) and term.decl().kind() == z3.Z3_OP_BNEG:
        return term.arg(0)
    return None


def check_identities():
    """Prove the two rewrites used by ``alu`` and ``is_zero`` for all inputs."""
    x, y = z3.BitVecs("x y", 64)
    one, zero = z3.BitVecVal(1, 64), z3.BitVecVal(0, 64)
    for claim in (z3.LShR(x | -x, 63) == z3.If(x == 0, zero, one),
                  ((x | y) == 0) == z3.And(x == 0, y == 0),
                  ((x ^ y) == 0) == (x == y)):
        solver = z3.Solver()
        solver.add(z3.Not(claim))
        if solver.check() != z3.unsat:
            raise Unproved("a rewrite identity was not confirmed")


def alu(name, a, b):
    if name in ("or", "xor") and not (isinstance(a, int) and isinstance(b, int)):
        # Keep these unsimplified so ``is_zero`` can still see their shape.
        if isinstance(b, int) and b == 0:
            return a
        if isinstance(a, int) and a == 0:
            return b
        if name == "xor" and not isinstance(a, int) and a.decl().kind() == z3.Z3_OP_ITE:
            return norm(bv(a) ^ bv(b))
        return bv(a) | bv(b) if name == "or" else bv(a) ^ bv(b)
    if name == "sub" and isinstance(a, int) and a == 0 and not isinstance(b, int):
        return -b
    if name == "rsh" and isinstance(b, int) and b == 63 and not isinstance(a, int) \
            and a.decl().kind() == z3.Z3_OP_BOR and a.num_args() == 2:
        x = negated(a.arg(1))
        if x is not None and x.eq(a.arg(0)):    # (x | -x) >> 63
            return z3.If(is_zero(x), z3.BitVecVal(0, 64), z3.BitVecVal(1, 64))
    if isinstance(a, int) and isinstance(b, int):
        return {"add": a + b, "sub": a - b, "mul": a * b, "or": a | b, "and": a & b, "xor": a ^ b,
                "lsh": a << (b & 63), "rsh": a >> (b & 63), "div": a // b if b else 0,
                "mod": a % b if b else 0}[name] & MASK
    a, b = bv(a), bv(b)
    return norm({"add": lambda: a + b, "sub": lambda: a - b, "mul": lambda: a * b,
                 "or": lambda: a | b, "and": lambda: a & b, "xor": lambda: a ^ b,
                 "lsh": lambda: a << (b & 63), "rsh": lambda: z3.LShR(a, b & 63),
                 "div": lambda: z3.UDiv(a, b), "mod": lambda: z3.URem(a, b)}[name]())


def compare(name, a, b):
    if isinstance(a, int) and isinstance(b, int):
        return {"eq": a == b, "ne": a != b, "gt": a > b, "ge": a >= b, "lt": a < b, "le": a <= b}[name]
    if name in ("eq", "ne") and isinstance(b, int) and b == 0:
        cond = z3.simplify(is_zero(a) if name == "eq" else z3.Not(is_zero(a)))
        return True if z3.is_true(cond) else False if z3.is_false(cond) else cond
    a, b = bv(a), bv(b)
    cond = z3.simplify({"eq": lambda: a == b, "ne": lambda: a != b, "gt": lambda: z3.UGT(a, b),
                        "ge": lambda: z3.UGE(a, b), "lt": lambda: z3.ULT(a, b),
                        "le": lambda: z3.ULE(a, b)}[name]())
    return True if z3.is_true(cond) else False if z3.is_false(cond) else cond


class Machine:
    def __init__(self, image, inputs, timeout_ms, max_steps=20_000):
        # Accept only the exact container that sbpf_finance_wide.elf writes: one
        # executable segment, entered at its first instruction. Any other entry
        # point, mapping or section data could make the runtime execute
        # something other than what is checked here.
        text = image[HEADER:]
        if not text or len(text) % 8 or image != elf(text):
            raise Unproved("unexpected ELF header or layout")
        self.code = [struct.unpack_from("<BBhi", text, 8 * k) for k in range(len(text) // 8)]
        self.inputs, self.max_steps, self.timeout_ms = inputs, max_steps, timeout_ms
        self.solver, self.easy = z3.Solver(), z3.Solver()   # exact and abstracted facts
        self.easy.set("timeout", timeout_ms)
        self.abstract = Abstraction()

    def check(self, *extra, timeout=None):
        self.solver.set("timeout", timeout or self.timeout_ms)
        return self.solver.check(*extra)

    def refuted(self, claim):
        """True when ``claim`` cannot hold here, using abstracted arithmetic."""
        return self.easy.check(self.abstract(claim)) == z3.unsat

    def assume(self, cond):
        self.solver.add(cond)
        self.easy.add(self.abstract(cond))

    def push(self):
        self.solver.push(); self.easy.push()

    def pop(self):
        self.solver.pop(); self.easy.pop()

    def possible(self, cond):
        """Undecided counts as possible: an infeasible path is only extra work."""
        return not self.refuted(cond)

    def refute(self, claim):
        """Decide ``claim`` on this path: unsat, or the exact solver's answer."""
        return z3.unsat if self.refuted(claim) else self.check(claim)

    # -- memory --------------------------------------------------------------
    def region(self, s, addr, size, write=False):
        if isinstance(addr, int):
            if STACK_BOTTOM <= addr and addr + size <= STACK_TOP:
                return s.stack, addr
            off = addr - INPUT
            if off < 0 or off + size > X.STARTS[X.TOKEN] + X.DATA:
                raise Unproved(f"address {addr:#x} is outside the modelled regions")
            index = max((i for i, at in enumerate(X.STARTS) if at <= off), default=-1)
            if index > s.located:
                if self.refute(z3.Not(self.inputs.canonical_prefix(index))) != z3.unsat:
                    raise Unproved(f"account {index} is read before its position is established")
                s.located = index
            return s.fixed, off
        delta = norm(addr - self.inputs.tail_base)
        if not isinstance(delta, int) or delta + size > 80:
            raise Unproved("unsupported symbolic address")
        if s.located < len(X.DATA_LEN):
            if self.refute(z3.Not(self.inputs.canonical_tail())) != z3.unsat:
                raise Unproved("instruction data is read before its position is established")
            s.located = len(X.DATA_LEN)
        if write:
            raise Unproved("write to the instruction region")
        return s.tail, delta

    def read_bytes(self, s, addr, size):
        region, off = self.region(s, addr, size)
        try:
            return [region[off + k] for k in range(size)]
        except KeyError:
            raise Unproved(f"read of unwritten or unmodelled memory at {addr}") from None

    def read(self, s, addr, size):
        return join_bytes(self.read_bytes(s, addr, size))

    def write_bytes(self, s, addr, parts):
        region, off = self.region(s, addr, len(parts), write=True)
        for k, byte in enumerate(parts):
            if region is s.fixed and off + k not in region:
                raise Unproved("write outside the modelled account fields")
            region[off + k] = byte

    def number(self, s, addr, size=8):
        value = self.read(s, addr, size)
        if not isinstance(value, int):
            raise Unproved("a runtime-call structure field is not concrete")
        return value

    def seeds(self, s, addr, count):
        return [self.read_bytes(s, self.read(s, addr + 16 * k, 8), self.number(s, addr + 16 * k + 8))
                for k in range(count)]

    # -- runtime calls -------------------------------------------------------
    def syscall(self, s, number):
        r = s.reg
        wanted = {X.GET_CLOCK: (1,), X.FIND_PDA: (1, 2, 4, 5), X.INVOKE_SIGNED: (1, 2, 3, 4, 5)}
        if any(not isinstance(r[k], int) for k in wanted.get(number, ())) or isinstance(r[3], str) \
                and number == X.FIND_PDA:
            raise Unproved("a runtime call has an argument that is not concrete")
        if number == X.GET_CLOCK:
            # Writes the 40-byte Clock and returns 0. Only the timestamp is named.
            clock = [z3.BitVec(f"clock.{k}", 8) for k in range(32)] + split_bytes(self.inputs.now, 8)
            self.write_bytes(s, r[1], clock)
            r[0] = 0
        elif number == X.FIND_PDA:
            # Returns some address and bump for these seeds, or a nonzero code.
            n = len(s.pdas)
            address, bump = z3.BitVec(f"pda{n}.address", 256), z3.BitVec(f"pda{n}.bump", 8)
            failed = z3.BitVec(f"pda{n}.failed", 64)
            s.pdas.append(dict(seeds=self.seeds(s, r[1], r[2]), program=self.read_bytes(s, r[3], 32),
                               address=address, bump=bump, failed=failed))
            self.write_bytes(s, r[4], split_bytes(address, 32))
            self.write_bytes(s, r[5], [bump])
            r[0] = failed
        elif number == X.INVOKE_SIGNED:
            # Records the call and returns 0: a failed inner call never returns.
            ix = r[1]
            metas, count = self.read(s, ix + 8, 8), self.number(s, ix + 16)
            data, size = self.read(s, ix + 24, 8), self.number(s, ix + 32)
            accounts = []
            for k in range(count):
                at = metas + 16 * k
                accounts.append((self.read_bytes(s, self.read(s, at, 8), 32),
                                 self.read_bytes(s, at + 8, 1)[0], self.read_bytes(s, at + 9, 1)[0]))
            infos = []
            for k in range(r[3]):
                at = r[2] + 56 * k
                infos.append(dict(
                    pointers=tuple(self.read(s, at + off, 8) for off in (0, 8, 24, 32)),
                    len=self.read(s, at + 16, 8), rent_epoch=self.read(s, at + 40, 8),
                    flags=self.read_bytes(s, at + 48, 3)))
            signers = [self.seeds(s, self.read(s, r[4] + 16 * k, 8), self.number(s, r[4] + 16 * k + 8))
                       for k in range(r[5])]
            s.calls.append(dict(program=self.read_bytes(s, self.read(s, ix, 8), 32), accounts=accounts,
                                data=self.read_bytes(s, data, size), infos=infos, signers=signers))
            r[0] = 0
        else:
            raise Unproved(f"unmodelled runtime call {number:#x}")
        r[1:6] = [INVALID] * 5

    # -- execution -----------------------------------------------------------
    def run(self, s, on_exit):
        while True:
            s.steps += 1
            if s.steps > self.max_steps:
                raise Unproved("a path exceeded the step bound")
            if not 0 <= s.pc < len(self.code):
                raise Unproved("execution left the program text")
            op, regs, off, imm = self.code[s.pc]
            dst, src = regs & 15, regs >> 4
            R, wide = s.reg, imm & MASK
            used = []
            if op in LOADS or (op & 8 and op & 7 in (5, 7)):
                used.append(src)
            if op in STORES:
                used += [dst, src] if op & 1 else [dst]
            elif op & 7 in (5, 7) and op not in (0x05, 0x85, 0x95, 0xb7, 0xbf):
                used.append(dst)
            if any(isinstance(R[k], str) for k in used):
                raise Unproved("a clobbered register is read")
            if op == 0x18:
                R[dst] = (imm & 0xffffffff) | ((self.code[s.pc + 1][3] & 0xffffffff) << 32)
                s.pc += 2
                continue
            if op == 0xb7:
                R[dst] = wide
            elif op == 0xbf:
                R[dst] = R[src]
            elif op in ALU or (op & 15 == 7 and op | 8 in ALU):
                name, rhs = ALU[op | 8], R[src] if op & 8 else wide
                if name in ("div", "mod"):
                    zero = compare("eq", rhs, 0)
                    if zero is True or (zero is not False and self.refute(zero) != z3.unsat):
                        raise Unproved("a division by zero is not excluded")
                R[dst] = alu(name, R[dst], rhs)
            elif op in LOADS:
                R[dst] = self.read(s, alu("add", R[src], off & MASK), LOADS[op])
            elif op in STORES:
                value = R[src] if op & 1 else wide
                self.write_bytes(s, alu("add", R[dst], off & MASK), split_bytes(value, STORES[op]))
            elif op == 0x05:
                s.pc += off
            elif op in JMP or (op & 15 == 5 and op | 8 in JMP):
                cond = compare(JMP[op | 8], R[dst], R[src] if op & 8 else wide)
                if not isinstance(cond, bool):
                    yes, no = self.possible(cond), self.possible(z3.Not(cond))
                    if yes and no:
                        other = s.fork()
                        other.pc += off + 1
                        self.push()
                        self.assume(cond)
                        self.run(other, on_exit)
                        self.pop()
                        self.assume(z3.Not(cond))
                        cond = False
                    else:
                        self.assume(cond if yes else z3.Not(cond))
                        cond = yes
                if cond:
                    s.pc += off
            elif op == 0x85 and src == 0:
                self.syscall(s, imm & 0xffffffff)
            elif op == 0x95:
                on_exit(s)
                return
            else:
                raise Unproved(f"opcode {op:#x} at {s.pc} is not modelled")
            s.pc += 1


# -- the specification -------------------------------------------------------
def evaluate(functions, name, args):
    """Evaluate a Crust function on Z3 terms. Returns ``(value, trapped)``.

    ``trapped`` holds exactly when Crust's checked u64 arithmetic would trap.
    This follows the source directly and shares nothing with the lowering.
    """
    no = z3.BoolVal(False)

    def ev(node, env):
        if isinstance(node, A.IntLit):
            return z3.BitVecVal(node.value, 64), no
        if isinstance(node, A.BoolLit):
            return z3.BoolVal(bool(node.value)), no
        if isinstance(node, A.Ident):
            return env[node.name], no
        if isinstance(node, A.Unary):
            value, trap = ev(node.expr, env)
            return z3.Not(value), trap
        if isinstance(node, A.BinOp) and node.op in ("&&", "||"):
            (a, ta), (b, tb) = ev(node.left, env), ev(node.right, env)
            if node.op == "&&":
                return z3.And(a, b), z3.Or(ta, z3.And(a, tb))
            return z3.Or(a, b), z3.Or(ta, z3.And(z3.Not(a), tb))
        if isinstance(node, A.BinOp):
            (a, ta), (b, tb) = ev(node.left, env), ev(node.right, env)
            top = z3.BitVecVal(MASK, 64)
            value, trap = {
                "+": lambda: (a + b, z3.ULT(a + b, a)),
                "-": lambda: (a - b, z3.UGT(b, a)),
                "*": lambda: (a * b, z3.And(b != 0, z3.UGT(a, z3.UDiv(top, b)))),
                "/": lambda: (z3.UDiv(a, b), b == 0),
                "%": lambda: (z3.URem(a, b), b == 0),
            }[node.op]()
            return value, z3.Or(ta, tb, trap)
        if isinstance(node, A.Compare) and len(node.ops) == 1:
            op, right = node.ops[0]
            (a, ta), (b, tb) = ev(node.first, env), ev(right, env)
            value = {"==": lambda: a == b, "!=": lambda: a != b, "<": lambda: z3.ULT(a, b),
                     "<=": lambda: z3.ULE(a, b), ">": lambda: z3.UGT(a, b),
                     ">=": lambda: z3.UGE(a, b)}[op]()
            return value, z3.Or(ta, tb)
        if isinstance(node, A.If):
            (c, tc), (a, ta), (b, tb) = ev(node.cond, env), body(node.then, env), body(node.otherwise, env)
            return z3.If(c, a, b), z3.Or(tc, z3.If(c, ta, tb))
        if isinstance(node, A.Call):
            pairs = [ev(arg, env) for arg in node.args]
            value, trap = apply(node.name, [p[0] for p in pairs])
            return value, z3.Or(trap, *[p[1] for p in pairs])
        raise Unproved(f"the specification evaluator does not support {type(node).__name__}")

    def body(block, env):
        if isinstance(block, A.If):
            return ev(block, env)
        env, traps = dict(env), []
        for stmt in block.stmts:
            env[stmt.name], trap = ev(stmt.expr, env)
            traps.append(trap)
        value, trap = ev(block.tail, env)
        return value, z3.Or(trap, *traps)

    def apply(fn_name, values):
        fn = functions[fn_name]
        return body(fn.body, {p: v for (p, _), v in zip(fn.params, values)})

    return apply(name, args)


def equal(left, right):
    """Equality of two fields, stated on 64-bit words like the program's loads."""
    return z3.And(*[z3.Extract(hi, max(hi - 63, 0), left) == z3.Extract(hi, max(hi - 63, 0), right)
                    for hi in range(63, left.size() + 63, 64) for hi in [min(hi, left.size() - 1)]])


def constant(raw):
    return z3.BitVecVal(int.from_bytes(bytes(raw), "little"), 8 * len(raw))


def specification(functions, inputs):
    """The adapter contract and the source rules, over the symbolic inputs."""
    g, u = inputs.get, inputs.u64
    program = g("ix", "program_id")
    escrow = lambda name: g(X.ESCROW, "data." + name)
    layout = z3.And(
        inputs.canonical_tail(), g("ix", "ix_len") == X.IX_LEN)
    bound = z3.And(
        g("ix", "tag") == constant(instruction_discriminator("release_escrow")),
        *[equal(g(i, "program"), program) for i in (X.ESCROW, X.STATE, X.NONCE)],
        escrow("disc") == constant(account_discriminator("Escrow")),
        g(X.STATE, "data.disc") == constant(account_discriminator("SettlementState")),
        g(X.NONCE, "data.disc") == constant(account_discriminator("SettledNonce")),
        g(X.ESCROW, "writable") == 1, g(X.NONCE, "writable") == 1,
        equal(escrow("hash"), g("ix", "ix_hash")),
        g(X.NONCE, "data.nonce") == escrow("nonce"),
        equal(g(X.NONCE, "data.hash"), escrow("hash")),
        *[equal(g(i, "program"), constant(X.TOKEN_PROGRAM))
          for i in (X.ESCROW_TOKEN, X.RECIPIENT, X.TREASURY)],
        equal(g(X.TOKEN, "key"), constant(X.TOKEN_PROGRAM)),
        equal(g(X.ESCROW_TOKEN, "data.owner"), g(X.ESCROW, "key")),
        equal(g(X.TREASURY, "data.owner"), g(X.STATE, "data.authority")))
    amount, fee_bps = u(X.ESCROW, "data.amount"), u(X.ESCROW, "data.fee_bps")
    facts = {
        "status": u(X.ESCROW, "data.status"),
        "nonceUsed": g(X.NONCE, "data.used") != 0,
        "callerSigned": g(X.CALLER, "signer") != 0,
        "callerIsSender": equal(g(X.CALLER, "key"), escrow("sender")),
        "callerIsArbiter": equal(g(X.CALLER, "key"), escrow("arbiter")),
        "recipientOwnerOk": equal(g(X.RECIPIENT, "data.owner"), escrow("recipient")),
        "mintOk": z3.And(*[equal(g(i, "data.mint"), escrow("mint"))
                           for i in (X.ESCROW_TOKEN, X.RECIPIENT, X.TREASURY)]),
        "now": inputs.now, "expiresAt": u(X.ESCROW, "data.expires_at"),
        "amount": amount, "feeBps": fee_bps,
    }
    code, t0 = evaluate(functions, "releaseError", [facts[n] for n, _ in X.RELEASE_PARAMS])
    fee, t1 = evaluate(functions, "feeOf", [amount, fee_bps])
    recipient, t2 = evaluate(functions, "recipientOf", [amount, fee])
    rules = z3.If(t0, z3.BitVecVal(X.ERR_ARITHMETIC, 64),
                  z3.If(code != 0, code,
                        z3.If(z3.Or(t1, t2), z3.BitVecVal(X.ERR_ARITHMETIC, 64), z3.BitVecVal(0, 64))))
    return dict(accounts_ok=z3.And(layout, bound), rules=rules, fee=fee, recipient=recipient)


def expected_pdas(inputs):
    escrow = lambda name, n: split_bytes(inputs.get(X.ESCROW, "data." + name), n)
    return [
        (X.STATE, [list(X.STATE_SEED)]),
        (X.ESCROW, [list(X.ESCROW_SEED), escrow("sender", 32), escrow("nonce", 8)]),
    ]


def pda_condition(s, inputs):
    """``(well_formed, ok)`` for the derivations made on this path."""
    program = split_bytes(inputs.get("ix", "program_id"), 32)
    formed, ok = [], []
    for made, (index, seeds) in zip(s.pdas, expected_pdas(inputs)):
        formed += [z3.BoolVal(len(made["seeds"]) == len(seeds)), same(made["program"], program)]
        formed += [same(a, b) for a, b in zip(made["seeds"], seeds)]
        ok += [made["failed"] == 0, equal(made["address"], inputs.get(index, "key"))]
    return z3.And(*formed), z3.And(*ok)


def success_condition(s, inputs, spec):
    """Every input byte and both transfers, on an accepting exit."""
    if len(s.pdas) != 2 or len(s.calls) != 2:
        return z3.BoolVal(False)
    escrow, nonce = X.STARTS[X.ESCROW] + X.DATA, X.STARTS[X.NONCE] + X.DATA
    want = dict(inputs.fixed)
    want[escrow + X.E_STATUS] = X.RELEASED
    want[nonce + X.N_USED] = 1
    for k, byte in enumerate(split_bytes(inputs.now, 8)):
        want[escrow + X.E_RELEASED + k] = byte
    good = [z3.BoolVal(set(want) == set(s.fixed) and s.tail == inputs.tail)]
    good += [bv(s.fixed[k], 8) == bv(v, 8) for k, v in want.items()]
    key = lambda i: split_bytes(inputs.get(i, "key"), 32)
    signer = expected_pdas(inputs)[1][1] + [[s.pdas[1]["bump"]]]
    for call, target, amount in ((s.calls[0], X.RECIPIENT, spec["recipient"]),
                                 (s.calls[1], X.TREASURY, spec["fee"])):
        order = (X.ESCROW_TOKEN, target, X.ESCROW)
        flags = ((1, 0), (1, 0), (0, 1))            # (writable, signer)
        good += [same(call["program"], list(X.TOKEN_PROGRAM)),
                 same(call["data"], [3] + split_bytes(amount, 8)),
                 z3.BoolVal(len(call["accounts"]) == 3 and len(call["infos"]) == 3
                            and len(call["signers"]) == 1 and len(call["signers"][0]) == 4)]
        for (address, writable, signs), index, (w, g) in zip(call["accounts"], order, flags):
            good += [same(address, key(index)), bv(writable, 8) == w, bv(signs, 8) == g]
        for info, index in zip(call["infos"], order):
            at = INPUT + X.STARTS[index]
            good += [z3.BoolVal(info["pointers"] == (at + X.KEY, at + X.LAMPORTS, at + X.DATA, at + X.OWNER)),
                     bv(info["len"]) == X.DATA_LEN[index],
                     bv(info["rent_epoch"]) == inputs.get(index, "rent_epoch"),
                     same(info["flags"], [inputs.get(index, n) for n in ("signer", "writable", "executable")])]
        good += [same(a, b) for a, b in zip(call["signers"][0], signer)]
    return z3.And(*good)


def prove(image: bytes, source: str, timeout_ms: int = 120_000) -> dict:
    """Check ``image`` against the release rules in ``source``."""
    started = time.time()
    check_identities()
    functions = X.load_kernel(source)
    inputs = Inputs()
    spec = specification(functions, inputs)
    result = dict(status="proved", paths=0, accepting=0, rejecting=0, exit_codes={})

    def on_exit(s):
        r0 = bv(s.reg[0])
        formed, pda_ok = pda_condition(s, inputs)
        # Before both derivations have run, a rejection must already be justified
        # by the accounts, the rules, or a derivation that failed.
        late = z3.If(pda_ok, z3.BitVecVal(0, 64), z3.BitVecVal(X.ERR_ACCOUNTS, 64))
        want = z3.If(z3.Not(spec["accounts_ok"]), z3.BitVecVal(X.ERR_ACCOUNTS, 64),
                     z3.If(spec["rules"] != 0, spec["rules"], late))
        accepted = z3.simplify(r0 == 0)
        if not (z3.is_true(accepted) or z3.is_false(accepted)):
            code = z3.simplify(r0)
            raise Unproved(f"an exit has a symbolic code {code}")
        ok = z3.is_true(accepted)
        good = [formed, r0 == want]
        if ok:
            good.append(success_condition(s, inputs, spec))
        elif s.calls:
            good.append(z3.BoolVal(False))
        verdict = z3.unsat
        for part in good:
            verdict = machine.refute(z3.Not(part))
            if verdict == z3.unknown:
                raise Unproved(f"the solver timed out on an exit with code {norm(r0)}")
            if verdict == z3.sat:
                break
        code = str(norm(r0))
        result["paths"] += 1
        result["accepting" if ok else "rejecting"] += 1
        result["exit_codes"][code] = result["exit_codes"].get(code, 0) + 1
        if verdict == z3.sat:
            machine.check(z3.Not(part))
            model = machine.solver.model()
            value = lambda term: model.eval(term, model_completion=True).as_long()
            result["status"] = "counterexample"
            result["counterexample"] = dict(
                program_exit=value(r0), specification_exit=value(want),
                now=value(inputs.now),
                fields={f"{i}.{n}": hex(value(v)) for (i, n), v in inputs.field.items()})
            raise StopIteration

    try:
        machine = Machine(image, inputs, timeout_ms)
        machine.run(State(inputs), on_exit)
    except StopIteration:
        pass
    except Unproved as exc:
        result.update(status="unknown", reason=str(exc))
    if result["status"] == "proved" and not result["accepting"]:
        result.update(status="unknown", reason="no accepting path was found")
    result["exit_codes"] = dict(sorted(result["exit_codes"].items(), key=lambda kv: int(kv[0])))
    result["seconds"] = round(time.time() - started, 2)
    return result


def receipt(image: bytes, source: str, timeout_ms: int = 120_000) -> dict:
    result = prove(image, source, timeout_ms)
    return {
        "schema": SCHEMA,
        "claim": ("no modelled input exists on which these ELF bytes and the release specification "
                  "disagree" if result["status"] == "proved" else None),
        "elf_bytes": len(image),
        "elf_sha256": hashlib.sha256(image).hexdigest(),
        "source_sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
        "solver": f"z3 {z3.get_version_string()}",
        "result": result,
        "covers": [
            "release_escrow only",
            "the exit code on every path",
            "every account byte after an accepted release",
            "the program, accounts, data and signer seeds of both SPL Token transfers",
        ],
        "assumes": [
            "the sBPF and runtime-call semantics in verify/x402_release.py",
            "the loader and the aligned account serialization",
            "a failed token transfer aborts the transaction",
            "the SPL Token program moves exactly the requested amount",
        ],
        "not_covered": [
            "initialize, create_escrow, refund_escrow and record_payment",
            "compute units",
            "signature verification and consensus",
        ],
    }


if __name__ == "__main__":
    import sys
    from pathlib import Path
    out = receipt(Path(sys.argv[1]).read_bytes(), Path(sys.argv[2]).read_text(encoding="utf-8"))
    print(json.dumps(out, indent=2))
    sys.exit(0 if out["result"]["status"] == "proved" else 1)
