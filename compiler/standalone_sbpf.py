"""Register-resident lowering for standalone programs (raw standalone ABI).

A standalone program has one instruction, one mut account of this program with
one u64 field, and u64 arguments. The serialized input has no discriminators:
one account with 8 data bytes, and the arguments as little-endian u64 words.

Arguments, locals and intermediate values stay in registers r0 and r2-r9.
Checked arithmetic (overflow, underflow, division by zero) returns error 2,
except where interval analysis proves the check can never fail. The lowering
does not depend on program names or on particular input values.
"""
from __future__ import annotations

import struct

from . import ast_nodes as A
from .errors import CompileError
from .program import ERR_ACCOUNT, ERR_ARITHMETIC, Assign, Field, IfStmt, Require
from .sbpf_finance_amm import CallAsm
from .sbpf_finance_wide import (ADD, ADDI, DIV, EXIT, JA, JEQI, JNE, JNEI, LDX, LDXB, MOD, MOV, MOVI, MUL, STX, SUB,
                                elf)

LDXW = 0x61
AND, OR, XOR = 0x5f, 0x4f, 0xaf
ANDI, ORI, XORI = 0x57, 0x47, 0xa7
MULI, DIVI, MODI, SUBI = 0x27, 0x37, 0x97, 0x17
RSHI, LSHI = 0x77, 0x67
JEQ, JGT, JGE, JLT, JLE = 0x1d, 0x2d, 0x3d, 0xad, 0xbd
JGTI, JGEI, JLTI, JLEI = 0x25, 0x35, 0xa5, 0xb5
JUMP_REG = {"==": JEQ, "!=": JNE, ">": JGT, ">=": JGE, "<": JLT, "<=": JLE}
JUMP_IMM = {"==": JEQI, "!=": JNEI, ">": JGTI, ">=": JGEI, "<": JLTI, "<=": JLEI}
INVERSE = {"==": "!=", "!=": "==", ">": "<=", "<=": ">", "<": ">=", ">=": "<"}
SWAP = {"==": "==", "!=": "!=", ">": "<", "<": ">", ">=": "<=", "<=": ">="}
U64 = (1 << 64) - 1
IMM_MIN, IMM_MAX = -(1 << 31), (1 << 31) - 1
POOL = (2, 3, 4, 5, 6, 7, 8, 9, 0)
# dup=0xff, signer=1, writable=1, executable=0 as one little-endian word at input offset 8.
FLAGS_WORD = 0x000101FF


def _fits_imm(v):
    return isinstance(v, int) and IMM_MIN <= v <= IMM_MAX


def _pow2(v):
    return isinstance(v, int) and v > 0 and v & (v - 1) == 0


class Val:
    __slots__ = ("reg", "lo", "hi", "owned", "name", "cached")

    def __init__(self, reg, lo, hi, owned, name=None, cached=False):
        self.reg, self.lo, self.hi, self.owned, self.name, self.cached = reg, lo, hi, owned, name, cached


class StandaloneGen:
    def __init__(self, program):
        self.program = program
        self.asm = CallAsm()
        self.errors = {}
        self.free = list(POOL)
        self.names = {}
        self.pinned = set()
        self.bounds = {}
        self.r0_dirty = False
        self.live_after = set()
        self.reads_left = {}
        self.cache = []
        self.cache_refs = {}
        self.name_refs = {}
        self.nest = 0
        self.live_out = set()
        self.rels = set()
        self.expr_rels = []

    def alloc(self):
        if not self.free:
            raise CompileError("this standalone program needs more registers than sBPF has")
        r = self.free.pop(0)
        if r == 0:
            self.r0_dirty = True
        return r

    def hold_name(self, val):
        if val is not None and val.name and not val.owned and not val.cached:
            self.name_refs[val.reg] = self.name_refs.get(val.reg, 0) + 1

    def drop_name(self, val):
        if val is None or not val.name or val.owned or val.cached:
            return
        n = self.name_refs.get(val.reg, 0)
        if n > 1:
            self.name_refs[val.reg] = n - 1
        else:
            self.name_refs.pop(val.reg, None)

    def named_exclusive(self, val):
        """True when this named value is the only outstanding holder of its register."""
        return bool(val.name) and self.name_refs.get(val.reg, 0) <= 1

    def release(self, val, keep=None):
        if val is None:
            return
        # Drop the named hold even when the result reused this register: the
        # enclosing operation is finished with the original named operand.
        self.drop_name(val)
        if keep is not None and val.reg == keep:
            return
        if val.cached:
            n = self.cache_refs.get(val.reg, 0)
            if n > 1:
                self.cache_refs[val.reg] = n - 1
            else:
                self.cache_refs.pop(val.reg, None)
            return
        if val.owned and val.reg not in self.pinned and val.reg not in self.free:
            self.free.append(val.reg)

    def error(self, code):
        return self.errors.setdefault(code, "error.%d" % code)

    def count_reads(self, node, out=None):
        out = {} if out is None else out
        if node is None:
            return out
        if isinstance(node, A.Ident):
            out[node.name] = out.get(node.name, 0) + 1
        if isinstance(node, (list, tuple)):
            for n in node:
                self.count_reads(n, out)
            return out
        for f in getattr(node, "__dataclass_fields__", {}):
            self.count_reads(getattr(node, f), out)
        return out

    def used(self, node, out=None):
        out = set() if out is None else out
        if node is None:
            return out
        if isinstance(node, A.Ident):
            out.add(node.name)
        if isinstance(node, (list, tuple)):
            for n in node:
                self.used(n, out)
            return out
        for f in getattr(node, "__dataclass_fields__", {}):
            self.used(getattr(node, f), out)
        return out

    def clobber(self, val, other):
        """Register that may hold this value's result: itself if it is a temporary,
        or a named register whose name is dead after this use."""
        if val.cached:
            if self.cache_refs.get(val.reg, 0) <= 1 and not self.contains_cached(other, val.reg):
                self.cache = [(n, v) for n, v in self.cache if v.reg != val.reg]
                self.pinned.discard(val.reg)
                self.cache_refs.pop(val.reg, None)
                val.cached = False
                val.owned = True
                return val.reg
            r = self.alloc()
            self.asm.op(MOV, r, val.reg)
            return r
        if val.owned:
            return val.reg
        if (val.name and self.named_exclusive(val) and self.reads_left.get(val.name, 0) == 0
                and val.name not in self.used(other) and val.name not in self.live_after):
            return val.reg
        r = self.alloc()
        self.asm.op(MOV, r, val.reg)
        return r

    def build(self):
        p = self.program
        if len(p.instructions) != 1:
            raise CompileError("a standalone program has exactly one instruction")
        ins = p.instructions[0]
        if len(ins.accounts) != 1 or ins.accounts[0][1] != "mut" or not ins.accounts[0][2]:
            raise CompileError("a standalone instruction takes exactly one 'mut' account of this program", ins.line, ins.col)
        typ = ins.accounts[0][2]
        if len(typ.fields) != 1 or typ.fields[0][1] != "u64":
            raise CompileError("a standalone account has exactly one u64 field", ins.line, ins.col)
        if any(t != "u64" for _, t in ins.args):
            raise CompileError("standalone instruction arguments must be u64", ins.line, ins.col)
        if ins.ensures or ins.once:
            raise CompileError("standalone programs do not support ensure or once yet", ins.line, ins.col)
        if p.functions:
            raise CompileError("standalone programs do not support fn declarations yet", ins.line, ins.col)
        self.field = typ.fields[0][0]
        self.account = ins.accounts[0][0]
        n_args = len(ins.args)
        if n_args > 8:
            raise CompileError("a standalone instruction takes at most eight u64 arguments", ins.line, ins.col)
        size = 8
        ix_len_at = 8 + 88 + size + 10240 + 8
        ix = ix_len_at + 8
        ix_size = 8 * n_args
        program_id = ix + ix_size
        bad = self.error(ERR_ACCOUNT)
        a = self.asm
        a.op(LDX, 2, 1, 0)
        a.jmp(JNEI, 2, 0, bad, 1)
        # One word: duplicate marker 0xff, signer 1, writable 1, not executable.
        a.op(LDXW, 2, 1, 8)
        a.jmp(JNEI, 2, 0, bad, FLAGS_WORD)
        a.op(LDX, 2, 1, 88)
        a.jmp(JNEI, 2, 0, bad, size)
        a.op(LDX, 2, 1, ix_len_at)
        a.jmp(JNEI, 2, 0, bad, ix_size)
        for k in range(0, 32, 8):
            a.op(LDX, 2, 1, 48 + k)
            a.op(LDX, 3, 1, program_id + k)
            a.jmp(JNE, 2, 3, bad)
        for i, (name, _) in enumerate(ins.args):
            r = self.alloc()
            a.op(LDX, r, 1, ix + 8 * i)
            self.names[name] = r
            self.pinned.add(r)
            self.bounds[name] = (0, U64)
        self.statements(ins.body)
        if self.r0_dirty:
            a.op(MOVI, 0, i=0)
        a.op(EXIT)
        for code, label in sorted(self.errors.items()):
            a.label(label)
            a.op(MOVI, 0, i=code)
            a.op(EXIT)
        # A jump whose target is a bare exit is the exit itself.
        jump_at = {k: name for k, name in a.jumps}
        for k, name in list(jump_at.items()):
            if a.rows[k][0] == JA and a.labels.get(name) is not None and a.rows[a.labels[name]][0] == EXIT:
                a.rows[k] = (EXIT, 0, 0, 0, 0)
        return a.code()

    def _has_short_circuit(self, node):
        if node is None:
            return False
        if isinstance(node, A.BinOp) and node.op in ("&&", "||"):
            return True
        for f in getattr(node, "__dataclass_fields__", {}):
            v = getattr(node, f)
            if isinstance(v, (list, tuple)):
                if any(self._has_short_circuit(x) for x in v):
                    return True
            elif self._has_short_circuit(v):
                return True
        return False

    def _snap_state(self):
        return (list(self.cache), dict(self.cache_refs), set(self.pinned), list(self.free), dict(self.names),
                dict(self.name_refs))

    def _restore_state(self, snap):
        cache, cache_refs, pinned, free, names, name_refs = snap
        self.cache = list(cache)
        self.cache_refs = dict(cache_refs)
        self.pinned = set(pinned)
        self.free = list(free)
        self.names = dict(names)
        self.name_refs = dict(name_refs)

    def _join_state(self, base, *branch_caches):
        base_cache, _, _, _, base_names, _ = base
        surviving = []
        for node, val in base_cache:
            if all(any(bv.reg == val.reg and self.same(bn, node) for bn, bv in bc) for bc in branch_caches):
                surviving.append((node, val))
        self.cache = surviving
        self.cache_refs = {}
        self.name_refs = {}
        self.names = dict(base_names)
        self.pinned = set(self.names.values()) | {v.reg for _, v in surviving}
        self.free = [r for r in POOL if r not in self.pinned]

    def nested(self, body):
        self.nest += 1
        saved = self.live_out
        self.live_out = set(self.live_after)
        self.statements(body)
        self.live_out = saved
        self.nest -= 1

    def statements(self, body):
        for i, s in enumerate(body):
            self.live_after = set(self.live_out)
            self.reads_left = self.count_reads(s)
            if self.nest == 0:
                self.cache_clear()
            for later in body[i + 1:]:
                self.used(later, self.live_after)
            if isinstance(s, Require):
                self.branch(s.expr, self.error(s.code), False)
                self.learn(s.expr)
            elif isinstance(s, Assign):
                if not isinstance(s.target, Field) or s.target.account != self.account:
                    raise CompileError("a standalone instruction can only write its own account", s.line, s.col)
                if s.target.name != self.field:
                    raise CompileError("unknown field", s.line, s.col)
                val = self.expr(s.expr)
                self.asm.op(STX, 1, val.reg, 96)
                self.release(val)
            elif isinstance(s, A.Let):
                val = self.expr(s.expr)
                if not val.owned:
                    r = self.alloc()
                    self.asm.op(MOV, r, val.reg)
                    self.release(val, r)
                    val = Val(r, val.lo, val.hi, True)
                self.names[s.name] = val.reg
                self.pinned.add(val.reg)
                self.bounds[s.name] = (val.lo, val.hi)
            elif isinstance(s, IfStmt):
                saved = dict(self.bounds)
                saved_rels = set(self.rels)
                saved_expr_rels = list(self.expr_rels)
                short_circuit = self._has_short_circuit(s.cond)
                if short_circuit:
                    self.cache_clear()
                if s.otherwise:
                    other, end = self.asm.fresh("else"), self.asm.fresh("endif")
                    self.branch(s.cond, other, False)
                    if short_circuit:
                        self.cache_clear()
                    after_cond = self._snap_state()
                    self.learn(s.cond)
                    self.nested(s.then)
                    then_cache = list(self.cache)
                    self.asm.jmp(JA, 0, 0, end)
                    self.asm.label(other)
                    self._restore_state(after_cond)
                    self.bounds = dict(saved)
                    self.rels = set(saved_rels)
                    self.expr_rels = list(saved_expr_rels)
                    self.learn_false(s.cond)
                    self.nested(s.otherwise)
                    else_cache = list(self.cache)
                    self.asm.label(end)
                    self._join_state(after_cond, then_cache, else_cache)
                else:
                    end = self.asm.fresh("endif")
                    self.branch(s.cond, end, False)
                    if short_circuit:
                        self.cache_clear()
                    after_cond = self._snap_state()
                    self.learn(s.cond)
                    self.nested(s.then)
                    then_cache = list(self.cache)
                    self.asm.label(end)
                    self._join_state(after_cond, then_cache)
                self.bounds = saved
                self.rels = saved_rels
                self.expr_rels = saved_expr_rels
            else:
                raise CompileError("standalone programs do not support this statement (%s)" % type(s).__name__,
                                   getattr(s, "line", None), getattr(s, "col", None))

    def learn_false(self, cond):
        self.note_rel(cond, False)
        if isinstance(cond, A.Compare) and len(cond.ops) == 1:
            op, right = cond.ops[0]
            self.learn(A.Compare(first=cond.first, ops=[(INVERSE[op], right)], line=cond.line, col=cond.col))
        elif isinstance(cond, A.Unary):
            self.learn(cond.expr)

    def learn(self, cond):
        self.note_rel(cond, True)
        if isinstance(cond, A.Compare) and len(cond.ops) == 1:
            left, (op, right) = cond.first, cond.ops[0]
            if isinstance(left, A.Ident) and isinstance(right, A.IntLit) and left.name in self.bounds:
                lo, hi = self.bounds[left.name]
                c = right.value
                if op == ">":
                    lo = max(lo, c + 1)
                elif op == ">=":
                    lo = max(lo, c)
                elif op == "<":
                    hi = min(hi, c - 1)
                elif op == "<=":
                    hi = min(hi, c)
                elif op == "==":
                    lo, hi = max(lo, c), min(hi, c)
                if lo <= hi:
                    self.bounds[left.name] = (lo, hi)
        elif isinstance(cond, A.BinOp) and cond.op == "&&":
            self.learn(cond.left)
            self.learn(cond.right)

    def branch(self, node, label, when):
        if isinstance(node, A.Unary) and node.op == "!":
            self.branch(node.expr, label, not when)
        elif isinstance(node, A.BinOp) and node.op in ("&&", "||"):
            snap = self._snap_state()
            if when == (node.op == "||"):
                self.branch(node.left, label, when)
                self._restore_state(snap)
                self.branch(node.right, label, when)
                self._restore_state(snap)
            else:
                skip = self.asm.fresh("skip")
                self.branch(node.left, skip, not when)
                self._restore_state(snap)
                self.branch(node.right, label, when)
                self.asm.label(skip)
                self._restore_state(snap)
        elif isinstance(node, A.Compare):
            self.compare_branch(node, label, when)
        else:
            val = self.expr(node)
            self.asm.jmp(JNEI if when else JEQI, val.reg, 0, label, 0)
            self.release(val)

    def compare_branch(self, node, label, when):
        if len(node.ops) != 1:
            raise CompileError("standalone programs compare two values at a time", node.line, node.col)
        op, right = node.ops[0]
        left = node.first
        jump = op if when else INVERSE[op]
        if isinstance(left, A.IntLit) and not isinstance(right, A.IntLit):
            left, right = right, left
            jump = SWAP[jump]
        lv = self.expr(left)
        if isinstance(right, A.IntLit) and _fits_imm(right.value):
            self.asm.jmp(JUMP_IMM[jump], lv.reg, 0, label, right.value)
            self.release(lv)
            return
        rv = self.expr(right)
        self.asm.jmp(JUMP_REG[jump], lv.reg, rv.reg, label)
        self.release(rv)
        self.release(lv)

    def expr(self, node):
        hit = self.cache_lookup(node)
        if hit is not None:
            for name, n in self.count_reads(node).items():
                if name in self.reads_left:
                    self.reads_left[name] -= n
            return hit
        form = self.select_form(node)
        if form is not None:
            return self.emit_select(node, *form)
        if isinstance(node, A.IntLit):
            r = self.alloc()
            if _fits_imm(node.value):
                self.asm.op(MOVI, r, i=node.value)
            else:
                low, high = struct.unpack("<ii", struct.pack("<Q", node.value & U64))
                self.asm.op(0x18, r, i=low)
                self.asm.op(0, i=high)
            return Val(r, node.value, node.value, True)
        if isinstance(node, A.Ident):
            if node.name == "U64_MAX":
                r = self.alloc()
                self.asm.op(MOVI, r, i=-1)
                return Val(r, U64, U64, True)
            if node.name not in self.names:
                raise CompileError("unknown name %s" % node.name, node.line, node.col)
            lo, hi = self.bounds.get(node.name, (0, U64))
            if node.name in self.reads_left:
                self.reads_left[node.name] -= 1
            val = Val(self.names[node.name], lo, hi, False, node.name)
            self.hold_name(val)
            return val
        if isinstance(node, A.BinOp) and node.op not in ("&&", "||"):
            return self.binop(node)
        if isinstance(node, A.Unary) and node.op == "~":
            val = self.expr(node.expr)
            reg = self.clobber(val, None)
            self.asm.op(XORI, reg, i=-1)
            self.release(val, reg)
            return Val(reg, 0, U64, True)
        if isinstance(node, (A.Compare, A.Unary, A.BinOp)):
            r = self.alloc()
            end, false = self.asm.fresh("bool"), self.asm.fresh("false")
            self.branch(node, false, False)
            self.asm.op(MOVI, r, i=1)
            self.asm.jmp(JA, 0, 0, end)
            self.asm.label(false)
            self.asm.op(MOVI, r, i=0)
            self.asm.label(end)
            return Val(r, 0, 1, True)
        if isinstance(node, A.Call):
            raise CompileError("standalone programs do not support calls yet", node.line, node.col)
        raise CompileError("standalone programs do not support this expression (%s)" % type(node).__name__,
                           getattr(node, "line", None), getattr(node, "col", None))

    def own(self, val):
        if val.owned:
            return val.reg, True
        r = self.alloc()
        self.asm.op(MOV, r, val.reg)
        return r, True


    def quotient_not_above(self, left, right):
        """floor(left * q / d) <= left when 0 <= q <= d and d > 0, and left >= 0."""
        if not isinstance(right, A.BinOp) or right.op != "/":
            return False
        num, den = right.left, right.right
        if not isinstance(num, A.BinOp) or num.op != "*":
            return False
        for a, q in ((num.left, num.right), (num.right, num.left)):
            if self.same(a, left):
                qhi = self.bounds_of(q)[1]
                dlo, dhi = self.bounds_of(den)
                if dlo >= 1 and qhi <= dlo:
                    return True
        return False


    def expr_not_below(self, left, right):
        for a, op, b in self.expr_rels:
            if op in (">", ">=") and self.same(a, left) and self.same(b, right):
                return True
            if op in ("<", "<=") and self.same(a, right) and self.same(b, left):
                return True
        return False

    def not_below(self, left, right):
        """True when a learned comparison proves left >= right."""
        if self.quotient_not_above(left, right):
            return True
        if not (isinstance(left, A.Ident) and isinstance(right, A.Ident)):
            return self.expr_not_below(left, right)
        a, b = left.name, right.name
        if (a, ">=", b) in self.rels or (a, ">", b) in self.rels or (b, "<=", a) in self.rels or (b, "<", a) in self.rels:
            return True
        return self.expr_not_below(left, right)

    def note_rel(self, cond, truth=True):
        if isinstance(cond, A.Unary) and cond.op == "!":
            self.note_rel(cond.expr, not truth)
            return
        if isinstance(cond, A.BinOp) and cond.op == "&&" and truth:
            self.note_rel(cond.left, True)
            self.note_rel(cond.right, True)
            return
        if isinstance(cond, A.Compare) and len(cond.ops) == 1:
            left, (op, right) = cond.first, cond.ops[0]
            if not truth:
                op = INVERSE[op]
            if isinstance(left, A.Ident) and isinstance(right, A.Ident):
                self.rels.add((left.name, op, right.name))
            self.expr_rels.append((left, op, right))


    def bounds_of(self, node):
        if isinstance(node, A.IntLit):
            return node.value, node.value
        if isinstance(node, A.Ident):
            return self.bounds.get(node.name, (0, U64))
        return 0, U64

    def is_not(self, node, inner):
        return isinstance(node, A.Unary) and node.op == "~" and node.expr is inner or (
            isinstance(node, A.Unary) and node.op == "~" and self.same(node.expr, inner))

    def same(self, a, b):
        if type(a) is not type(b):
            return False
        if isinstance(a, A.Ident):
            return a.name == b.name
        if isinstance(a, A.IntLit):
            return a.value == b.value
        if isinstance(a, A.BinOp):
            return a.op == b.op and self.same(a.left, b.left) and self.same(a.right, b.right)
        if isinstance(a, A.Unary):
            return a.op == b.op and self.same(a.expr, b.expr)
        return False

    def masked_complement(self, node, mask, other=None):
        """True if node equals ~mask on every bit that can be set in mask and other."""
        if isinstance(node, A.Unary) and node.op == "~" and self.same(node.expr, mask):
            return True
        if isinstance(node, A.BinOp) and node.op == "^":
            k, m = node.left, node.right
            if isinstance(k, A.Ident) and isinstance(m, A.IntLit):
                k, m = m, k
            if isinstance(k, A.IntLit) and self.same(m, mask):
                width = k.value + 1
                if 0 <= k.value <= U64 and width & k.value == 0:
                    if self.bounds_of(mask)[1] > k.value:
                        return False
                    if k.value == U64:
                        return True
                    return other is not None and self.bounds_of(other)[1] <= k.value
        return False

    def select_form(self, node):
        """(a & m) | (b & ~m) == b ^ ((a ^ b) & m), when the complement is exact."""
        if not (isinstance(node, A.BinOp) and node.op == "|"):
            return None
        for left, right in ((node.left, node.right), (node.right, node.left)):
            if not (isinstance(left, A.BinOp) and left.op == "&" and isinstance(right, A.BinOp) and right.op == "&"):
                continue
            for a, m in ((left.left, left.right), (left.right, left.left)):
                for b, comp in ((right.left, right.right), (right.right, right.left)):
                    if self.masked_complement(comp, m, b):
                        return a, b, m
        return None


    def emit_select(self, node, a, b, m):
        av = self.expr(a)
        bv = self.expr(b)
        mv = self.expr(m)
        # Result lands in a's register when a is exclusively owned or dead afterwards.
        if av.owned or (
            av.cached
            and self.cache_refs.get(av.reg, 0) <= 1
            and not self.contains_cached(b, av.reg)
            and not self.contains_cached(m, av.reg)
        ) or (
            av.name
            and self.named_exclusive(av)
            and self.reads_left.get(av.name, 0) == 0
            and av.name not in self.used(b)
            and av.name not in self.used(m)
            and av.name not in self.live_after
        ):
            reg = av.reg
            if av.cached:
                self.cache = [(n, v) for n, v in self.cache if v.reg != reg]
                self.pinned.discard(reg)
                self.cache_refs.pop(reg, None)
                av.cached = False
                av.owned = True
        else:
            reg = self.alloc()
            self.asm.op(MOV, reg, av.reg)
        self.asm.op(XOR, reg, bv.reg)
        self.asm.op(AND, reg, mv.reg)
        self.asm.op(XOR, reg, bv.reg)
        self.release(mv, reg)
        self.release(bv, reg)
        self.release(av, reg)
        return Val(reg, 0, U64, True)



    def contains_cached(self, node, reg):
        if node is None:
            return False
        hit = None
        for cached_node, val in self.cache:
            if val.reg == reg and self.same(cached_node, node):
                return True
        if isinstance(node, (list, tuple)):
            return any(self.contains_cached(n, reg) for n in node)
        for f in getattr(node, "__dataclass_fields__", {}):
            if self.contains_cached(getattr(node, f), reg):
                return True
        return False

    def cache_lookup(self, node):
        if not isinstance(node, (A.BinOp, A.Unary)):
            return None
        for cached_node, val in self.cache:
            if self.same(cached_node, node):
                self.cache_refs[val.reg] = self.cache_refs.get(val.reg, 0) + 1
                return Val(val.reg, val.lo, val.hi, False, cached=True)
        return None

    def cache_store(self, node, val):
        if not isinstance(node, A.BinOp) or node.op in ("&&", "||"):
            return val
        if val.reg in self.pinned:
            return val
        self.pinned.add(val.reg)
        self.cache.append((node, Val(val.reg, val.lo, val.hi, True)))
        self.cache_refs[val.reg] = self.cache_refs.get(val.reg, 0) + 1
        return Val(val.reg, val.lo, val.hi, False, cached=True)

    def cache_clear(self):
        for _, val in self.cache:
            self.pinned.discard(val.reg)
            if val.reg not in self.free and val.reg not in self.names.values():
                self.free.append(val.reg)
        self.cache = []
        self.cache_refs = {}

    def binop(self, node):
        return self.cache_store(node, self.binop_uncached(node))

    def binop_uncached(self, node):
        op = node.op
        left, right = node.left, node.right
        if op == "*" and self.same(left, right):
            lv = self.expr(left)
            right_reads = self.count_reads(right)
            pending = (self.reads_left.get(lv.name, 0) - right_reads.get(lv.name, 0)) if lv.name else 0
            for n, k in right_reads.items():
                if n in self.reads_left:
                    self.reads_left[n] -= k
            if lv.name and (pending > 0 or lv.name in self.live_after or not self.named_exclusive(lv)):
                reg = self.alloc()
                self.asm.op(MOV, reg, lv.reg)
            elif lv.owned or (lv.cached and self.cache_refs.get(lv.reg, 0) <= 1):
                reg = lv.reg
                if lv.cached:
                    self.cache = [(n, v) for n, v in self.cache if v.reg != reg]
                    if reg not in self.names.values():
                        self.pinned.discard(reg)
                    self.cache_refs.pop(reg, None)
                    lv.cached = False
                    lv.owned = True
            elif lv.name and pending <= 0 and lv.name not in self.live_after and self.named_exclusive(lv):
                reg = lv.reg
            else:
                reg = self.alloc()
                self.asm.op(MOV, reg, lv.reg)
            self.cache = [(n, v) for n, v in self.cache if v.reg != reg]
            if reg == lv.reg and lv.cached and reg not in self.names.values():
                self.pinned.discard(reg)
            if lv.hi >= (1 << 32):
                bad = self.error(ERR_ARITHMETIC)
                if lv.lo >= (1 << 32):
                    self.asm.jmp(JA, 0, 0, bad)
                    self.release(lv, reg)
                    return Val(reg, 0, 0, True)
                scratch = self.alloc()
                self.asm.op(MOV, scratch, reg)
                self.asm.op(RSHI, scratch, i=32)
                self.asm.jmp(JNEI, scratch, 0, bad, 0)
                if scratch not in self.pinned and scratch not in self.free:
                    self.free.append(scratch)
            self.asm.op(MUL, reg, reg)
            self.release(lv, reg)
            lo_out = lv.lo * lv.lo if lv.lo < (1 << 32) else 0
            return Val(reg, lo_out, min(U64, lv.hi * lv.hi), True)
        if op in ("+", "*", "&", "|", "^") and isinstance(left, A.IntLit) and not isinstance(right, A.IntLit):
            left, right = right, left
        # Division or remainder by a power of two is a shift or mask, exactly.
        if op in ("/", "%") and isinstance(right, A.IntLit) and _pow2(right.value) and right.value < (1 << 31):
            lv = self.expr(left)
            reg = self.clobber(lv, right)
            self.release(lv, reg)
            if op == "/":
                self.asm.op(RSHI, reg, i=right.value.bit_length() - 1)
                return Val(reg, lv.lo // right.value, lv.hi // right.value, True)
            self.asm.op(ANDI, reg, i=right.value - 1)
            return Val(reg, 0, min(lv.hi, right.value - 1), True)
        lv = self.expr(left)
        reg = self.clobber(lv, right)
        bad = self.error(ERR_ARITHMETIC)
        llo, lhi = lv.lo, lv.hi
        if isinstance(right, A.IntLit) and (_fits_imm(right.value) or (op in ("&", "|", "^") and 0 <= right.value <= U64)):
            c = right.value
            self.release(lv, reg)
            if op in ("&", "|", "^") and not _fits_imm(c):
                # 32-bit immediate is sign-extended; large masks use a register.
                rv_reg = self.alloc()
                low, high = struct.unpack("<ii", struct.pack("<Q", c))
                self.asm.op(0x18, rv_reg, i=low)
                self.asm.op(0, i=high)
                self.asm.op({"&": AND, "|": OR, "^": XOR}[op], reg, rv_reg)
                self.free.append(rv_reg)
                return Val(reg, 0, U64, True)
            if op == "+":
                self.asm.op(ADDI, reg, i=c)
                if lhi + c > U64:
                    # wrapped if result < addend; only valid for c >= 0
                    if c >= 0:
                        self.asm.jmp(JLTI, reg, 0, bad, c)
                    else:
                        raise CompileError("standalone add of a negative constant is not supported", node.line, node.col)
                return Val(reg, llo + c, lhi + c, True)
            if op == "-":
                if llo < c:
                    self.asm.jmp(JLTI, reg, 0, bad, c)
                self.asm.op(SUBI, reg, i=c)
                return Val(reg, max(0, llo - c), max(0, lhi - c), True)
            if op == "*":
                if lhi * c > U64:
                    raise CompileError("standalone multiply by a constant that may overflow is not supported yet", node.line, node.col)
                self.asm.op(MULI, reg, i=c)
                return Val(reg, llo * c, lhi * c, True)
            if op == "&":
                self.asm.op(ANDI, reg, i=c)
                return Val(reg, 0, min(lhi, c) if c >= 0 else U64, True)
            if op == "|":
                self.asm.op(ORI, reg, i=c)
                return Val(reg, 0, U64, True)
            if op == "^":
                self.asm.op(XORI, reg, i=c)
                return Val(reg, 0, U64, True)
            if op in ("/", "%"):
                if c == 0:
                    self.asm.jmp(JA, 0, 0, bad)
                else:
                    self.asm.op(DIVI if op == "/" else MODI, reg, i=c)
                return Val(reg, 0, lhi, True)
        rv = self.expr(right)
        rlo, rhi = rv.lo, rv.hi
        if op == "+":
            self.asm.op(ADD, reg, rv.reg)
            if lhi + rhi > U64:
                self.asm.jmp(JLT, reg, rv.reg, bad)
            out = (llo + rlo, min(U64, lhi + rhi))
        elif op == "-":
            if llo < rhi and not self.not_below(left, right):
                self.asm.jmp(JLT, reg, rv.reg, bad)
            self.asm.op(SUB, reg, rv.reg)
            out = (max(0, llo - rhi), max(0, lhi - rlo))
        elif op == "*":
            if lhi * rhi > U64:
                scratch = self.alloc()
                self.asm.op(MOV, scratch, reg)
                self.asm.op(MUL, reg, rv.reg)
                zero = self.asm.fresh("mul")
                self.asm.jmp(JEQI, rv.reg, 0, zero, 0)
                d = self.alloc()
                self.asm.op(MOV, d, reg)
                self.asm.op(DIV, d, rv.reg)
                self.asm.jmp(JNE, d, scratch, bad)
                if d not in self.pinned and d not in self.free:
                    self.free.append(d)
                self.asm.label(zero)
                if scratch not in self.pinned and scratch not in self.free:
                    self.free.append(scratch)
            else:
                self.asm.op(MUL, reg, rv.reg)
            out = (llo * rlo, min(U64, lhi * rhi))
        elif op in ("/", "%"):
            if rlo < 1:
                self.asm.jmp(JEQI, rv.reg, 0, bad, 0)
            self.asm.op(DIV if op == "/" else MOD, reg, rv.reg)
            out = (0, lhi)
        elif op == "&":
            self.asm.op(AND, reg, rv.reg)
            out = (0, min(lhi, rhi))
        elif op == "|":
            self.asm.op(OR, reg, rv.reg)
            out = (0, U64)
        elif op == "^":
            self.asm.op(XOR, reg, rv.reg)
            out = (0, U64)
        else:
            raise CompileError("unsupported operator %s" % op, node.line, node.col)
        self.release(rv, reg)
        self.release(lv, reg)
        return Val(reg, out[0], out[1], True)


def compile_standalone(program):
    return elf(StandaloneGen(program).build())
