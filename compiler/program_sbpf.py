"""Compile a Crust ``program`` to a Solana sBPF v3 ELF.

r1 always holds the input pointer. Expressions use r2 upwards with r0 as
scratch, locals live in the stack frame, and account fields are read and
written in place: a failing instruction returns an error and Solana discards
its writes. Functions are inlined. 128-bit ``muldiv`` is one shared routine.
"""
import struct
from dataclasses import dataclass

from . import ast_nodes as A
from . import phase_timing
from .errors import CompileError
from .program import (ERR_ACCOUNT, ERR_ARITHMETIC, ERR_FUNDS, ERR_NO_MATCH, ERR_USED, MARK_RENT, SIGNS, SYSTEM_SIZES,
                      TOKEN_FIELDS, TOKEN_PROGRAM_BYTES, TOKENS, WRITES, Assign, Field, IfStmt, Mark, Require, Send,
                      authority_name, data_size, layouts, network_sizes, parse_program)
from . import program_tight
from .program_fast import SMALL, WIDE, Leave, Plan, dispatch, emit_core
from .program_opt import optimize_body
from .sbpf_draft_amm import _emit_wide_product, emit_draft_divide
from .sbpf_finance_amm import CallAsm
from .sbpf_finance_wide import (ADD, ADDI, DIV, EXIT, JA, JEQI, JNE, JNEI, LDX, LDXB, MOD, MOV, MOVI, MUL, ST, STX,
                                SUB, elf)
XOR = 0xaf
XORI = 0xa7
from .sbpf_finance_wide import OR, AND

JUMP = {"==": 0x1d, "!=": 0x5d, ">": 0x2d, ">=": 0x3d, "<": 0xad, "<=": 0xbd}
NOT = {"==": "!=", "!=": "==", ">": "<=", "<=": ">", "<": ">=", ">=": "<"}
LAST, FRAME_SLOTS = 9, 500
HEADER, SPARE, LAMPORTS = 88, 10240 + 8, 72
INVOKE_SIGNED, FIND_PDA, CALL = 0xA22B9C85, 0x48504A38, 0x85
TOKEN_WORDS = struct.unpack("<4Q", TOKEN_PROGRAM_BYTES)


@dataclass(frozen=True)
class Divider:
    """Where the shared division routine sits. The prover uses these as hints only."""
    entry: int
    start: int
    split: int
    normal: int
    done: int
    overflow: int
    exits: tuple


@dataclass(frozen=True)
class Build:
    elf: bytes
    program: object
    divider: object
    cores: tuple = ()  # short divisions, see program_fast.Core


class _Gen:
    def __init__(self, program, sizes=SYSTEM_SIZES, optimize=False):
        self.optimize = optimize
        self.program, self.asm, self.uses_divide = program, CallAsm(), False
        self.sizes = sizes
        self.standalone = bool(getattr(program, 'standalone', False))
        self.errors, self.cores, self.quick = {}, [], False

    # --- small helpers ---
    def op(self, code, d=0, s=0, o=0, i=0):
        """Emit one instruction. An offset is 16 bits, so the fourth account on needs a pointer."""
        if o > 32767:
            load = code in (LDX, LDXB)
            base = d if load else LAST  # r9 is free whenever something is stored
            self.asm.op(MOV, base, s if load else d)
            self.asm.op(ADDI, base, i=o)
            d, s, o = (d, base, 0) if load else (base, s, 0)
        self.asm.op(code, d, s, o, i)

    def jmp(self, *args, **kw):
        self.asm.jmp(*args, **kw)

    def error(self, code):
        return self.errors.setdefault(code, f"error.{code}")

    def slot(self):
        self.slots += 1
        if self.slots > FRAME_SLOTS:
            raise CompileError("this instruction needs too much stack", self.ins.line, self.ins.col)
        return -8 * self.slots

    def constant(self, dst, value):
        if value < 1 << 31:
            self.op(MOVI, dst, i=value)
            return
        low, high = struct.unpack("<ii", struct.pack("<Q", value))
        self.op(0x18, dst, i=low)
        self.op(0, i=high)

    # --- whole program ---
    def build(self):
        if self.optimize:
            self.fast_paths()
        started = phase_timing.start()
        for ins in self.program.instructions:
            for layout in layouts(ins, self.sizes):
                self.instruction(layout)
        self.op(MOVI, 0, i=ERR_NO_MATCH)
        self.op(EXIT)
        for code, label in self.errors.items():
            self.asm.label(label)
            self.op(MOVI, 0, i=code)
            self.op(EXIT)
        divider = self.divide_routine() if self.uses_divide else None
        phase_timing.stop("emit.ordinary", started)
        return divider

    def fast_paths(self):
        started = phase_timing.start()
        plans, slow, payers = [], self.asm.fresh("slow"), set()
        for ins in self.program.instructions:
            for layout in layouts(ins, self.sizes) if ins.fast else ():
                at = 8
                for _, kind, typ in layout.accounts:
                    payers |= {at} if kind == "payer" else set()
                    at += HEADER + (data_size(layout, kind, typ) + 7 & ~7) + SPARE
        for ins in self.program.instructions:
            for layout in layouts(ins, self.sizes) if ins.fast else ():
                for pass_ in (program_tight.Plan, Plan):
                    try:
                        plans.append(pass_(self, layout, slow, payers))
                        break
                    except Leave:
                        pass
        if plans:
            emit_started = phase_timing.start()
            dispatch(self, plans, 0, slow)
            self.asm.label(slow)
            phase_timing.stop("emit.fast", emit_started)
        phase_timing.stop("fast_paths", started)

    def rare(self, ins, statements):
        """The end of a fast instruction that seldom runs: ordinary code, with everything in memory."""
        self.enter(ins)
        self.quick = True
        self.statements(statements, self.arguments(ins))
        self.quick = False
        self.op(MOVI, 0, i=0)
        self.op(EXIT)

    def enter(self, ins):
        self.ins, self.slots, self.at, at = ins, 0, {}, 8
        for name, kind, typ in ins.accounts:
            self.at[name] = at
            at += HEADER + (data_size(ins, kind, typ) + 7 & ~7) + SPARE
        self.ix = at + 8
        self.kinds = {n: kind for n, kind, _ in ins.accounts}
        self.types = {n: typ for n, _, typ in ins.accounts}

    def arguments(self, ins):
        env = {name: ("mem", 1, self.ix + ins.arg_offset(name) - (8 if self.standalone else 0)) for name, _ in ins.args}
        env.update({n: ("mem", 1, self.at[n] + 8) for n, kind, typ in ins.accounts if not typ and kind not in TOKENS})
        return env

    def data_len(self, ins, kind, typ):
        size = data_size(ins, kind, typ)
        return size - 8 if self.standalone and typ else size

    def field_shift(self):
        return -8 if self.standalone else 0

    def instruction(self, ins):
        if self.standalone:
            return self.standalone_instruction(ins)
        self.ins, self.slots = ins, 0
        other = self.asm.fresh("next")
        # Which instruction is this? Lengths first, because offsets depend on them.
        self.op(LDX, 2, 1, 0)
        self.jmp(JNEI, 2, 0, other, len(ins.accounts))
        at, self.at = 8, {}
        for name, kind, typ in ins.accounts:
            size = data_size(ins, kind, typ)
            self.at[name] = at
            self.op(LDXB, 2, 1, at)
            self.jmp(JNEI, 2, 0, other, 255)
            self.op(LDX, 2, 1, at + 80)
            self.jmp(JNEI, 2, 0, other, size)
            at += HEADER + (size + 7 & ~7) + SPARE
        self.ix = at + 8
        self.op(LDX, 2, 1, at)
        self.jmp(JNEI, 2, 0, other, ins.size)
        self.op(LDX, 2, 1, self.ix)
        self.constant(3, ins.tag)
        self.jmp(JNE, 2, 3, other)
        self.kinds = {n: kind for n, kind, _ in ins.accounts}
        self.types = {n: typ for n, _, typ in ins.accounts}
        self.account_checks(ins)
        env = self.arguments(ins)
        start, labels = len(self.asm.rows), len(self.asm.labels)
        self.statements(ins.body, env)
        if self.optimize and len(self.asm.labels) == labels:  # no label inside, so nothing jumps into it
            self.shorten(start)
        self.op(MOVI, 0, i=0)
        self.op(EXIT)
        self.asm.label(other)

    def shorten(self, start):
        asm = self.asm
        jumps = {k - start: name for k, name in asm.jumps if k >= start}
        rows, jumps = optimize_body(asm.rows[start:], jumps, set(self.errors.values()))
        asm.rows[start:] = rows
        asm.jumps = [(k, name) for k, name in asm.jumps if k < start] + [(start + k, name) for k, name in jumps.items()]

    def standalone_instruction(self, ins):
        """Raw standalone ABI: one account, no discriminators.

        One non-duplicate account: marker at +8, is_signer +9, is_writable +10, owner +40,
        data length +88, data +96. With 8 data bytes the instruction length is at +10352 and
        the instruction data starts at +10360; the program id follows it.
        Every layout failure returns error 1. Source require failures keep their own codes.
        """
        self.ins, self.slots = ins, 0
        if len(self.program.instructions) != 1:
            raise CompileError("a standalone program has exactly one instruction", ins.line, ins.col)
        if len(ins.accounts) != 1 or ins.accounts[0][1] != "mut" or not ins.accounts[0][2]:
            raise CompileError("a standalone instruction takes exactly one 'mut' account of this program", ins.line, ins.col)
        if any(typ != "u64" for _, typ in ins.args):
            raise CompileError("standalone instruction arguments must be u64", ins.line, ins.col)
        name, kind, typ = ins.accounts[0]
        if len(typ.fields) != 1 or typ.fields[0][1] != "u64":
            raise CompileError("a standalone account has exactly one u64 field", ins.line, ins.col)
        bad = self.error(ERR_ACCOUNT)
        size = self.data_len(ins, kind, typ)
        self.at = {name: 8}
        self.kinds = {name: kind}
        self.types = {name: typ}
        at = 8
        ix_len_at = at + HEADER + size + 10240 + 8
        self.ix = ix_len_at + 8
        ix_size = 8 * len(ins.args)
        program_id = self.ix + ix_size
        self.op(LDX, 2, 1, 0)
        self.jmp(JNEI, 2, 0, bad, 1)            # exactly one account
        self.op(LDXB, 2, 1, at)
        self.jmp(JNEI, 2, 0, bad, 255)          # not a duplicate
        self.op(LDXB, 2, 1, at + 1)
        self.jmp(JNEI, 2, 0, bad, 1)            # signer
        self.op(LDXB, 2, 1, at + 2)
        self.jmp(JNEI, 2, 0, bad, 1)            # writable
        self.op(LDX, 2, 1, at + 80)
        self.jmp(JNEI, 2, 0, bad, size)         # data length
        self.op(LDX, 2, 1, ix_len_at)
        self.jmp(JNEI, 2, 0, bad, ix_size)      # instruction length
        for k in range(0, 32, 8):               # owner == program id
            self.op(LDX, 2, 1, at + 40 + k)
            self.op(LDX, 3, 1, program_id + k)
            self.jmp(JNE, 2, 3, bad)
        env = self.arguments(ins)
        self.statements(ins.body, env)
        self.op(MOVI, 0, i=0)
        self.op(EXIT)

    def account_checks(self, ins):
        bad, program_id = self.error(ERR_ACCOUNT), self.ix + ins.size
        for name, kind, typ in ins.accounts:
            at = self.at[name]
            for off, needed in ((1, kind in SIGNS), (2, kind in WRITES)):
                if needed:
                    self.op(LDXB, 2, 1, at + off)
                    self.jmp(JNEI, 2, 0, bad, 1)
            if kind in ("payer", "system"):  # owned by the system program, or its own address: all zero
                for k in range(0, 32, 8):
                    self.op(LDX, 2, 1, at + (40 if kind == "payer" else 8) + k)
                    self.jmp(JNEI, 2, 0, bad, 0)
            if kind in (*TOKENS, "mint", "token_program"):  # owned by the token program, or its own address
                for k, word in enumerate(TOKEN_WORDS):
                    self.op(LDX, 2, 1, at + (8 if kind == "token_program" else 40) + 8 * k)
                    self.constant(3, word)
                    self.jmp(JNE, 2, 3, bad)
            if kind == "mint":
                self.fixed_mint(at + HEADER, bad)
            if kind in TOKENS:  # byte 108 is the state, 1 for usable; the next four mark wrapped SOL
                self.op(LDX, 2, 1, at + HEADER + 104)
                self.op(0x77, 2, i=32)
                self.jmp(JNEI, 2, 0, bad, 1)
            if not typ:
                continue
            for k in range(0, 32, 8):
                self.op(LDX, 2, 1, at + 40 + k)
                if typ.owner:
                    self.constant(3, int.from_bytes(typ.owner[k:k + 8], "little"))
                else:
                    self.op(LDX, 3, 1, program_id + k)
                self.jmp(JNE, 2, 3, bad)
            self.op(LDX, 2, 1, at + HEADER)
            if kind != "new":
                self.constant(3, typ.tag)
                self.jmp(JNE, 2, 3, bad)
                continue
            self.jmp(JNEI, 2, 0, bad, 0)
        self.authorities = {}
        for name, holder in ins.holders.items():
            base, off = 1, self.at[holder] + 8
            if self.types[holder]:
                if holder not in self.authorities:
                    self.find_authority(holder)
                base, off = 10, self.authorities[holder]
            self.same_key(1, self.at[name] + HEADER + 32, base, off)
        for holder, slot in self.authorities.items():
            if authority_name(holder) in self.at:
                self.same_key(1, self.at[authority_name(holder)] + 8, 10, slot)
        for name, kind, typ in ins.accounts:
            if kind == "new":
                self.constant(2, typ.tag)
                self.op(STX, 1, 2, self.at[name] + HEADER)
                for off in range(8, typ.size, 8):
                    self.op(ST, 1, 0, self.at[name] + HEADER + off, 0)

    def fixed_mint(self, data, bad):
        """An initialized SPL mint without a mint authority or a freeze authority."""
        self.op(LDX, 2, 1, data)  # bytes 0 to 3: 0 when there is no mint authority
        self.op(0x67, 2, i=32)
        self.jmp(JNEI, 2, 0, bad, 0)
        self.op(LDX, 2, 1, data + 40)  # byte 45 is 1 once initialized; 46 to 49 are 0 without a freeze authority
        self.op(0x77, 2, i=40)
        self.jmp(JNEI, 2, 0, bad, 1)
        self.op(LDX, 2, 1, data + 48)
        self.op(0x67, 2, i=48)
        self.jmp(JNEI, 2, 0, bad, 0)

    def mint_field(self, name, data, dst):
        """The supply is bytes 36 to 43 and the decimals byte 44, so neither starts at a whole word."""
        self.op(LDX, dst, 1, data + 40)
        if name == "decimals":
            self.op(0x67, dst, i=24)
            self.op(0x77, dst, i=56)
            return
        self.op(0x67, dst, i=32)
        self.op(LDX, 0, 1, data + 32)
        self.op(0x77, 0, i=32)
        self.op(ADD, dst, 0)

    def same_key(self, base, off, other, at):
        for k in range(0, 32, 8):
            self.op(LDX, 2, base, off + k)
            self.op(LDX, 3, other, at + k)
            self.jmp(JNE, 2, 3, self.error(ERR_ACCOUNT))

    def block(self, words):
        """Reserve consecutive stack words and return the offset of the first."""
        self.slots += words
        if self.slots > FRAME_SLOTS:
            raise CompileError("this instruction needs too much stack", self.ins.line, self.ins.col)
        return -8 * self.slots

    def pointer(self, slot, reg, off):
        self.op(MOV, 3, reg)
        self.op(ADDI, 3, i=off)
        self.op(STX, 10, 3, slot)

    def find_authority(self, holder):
        """The address derived from an account's address: only this program can sign for it.

        Leaves four words of address and then the one-byte bump on the stack.
        """
        self.authorities[holder] = self.derive(holder, [(self.at[holder] + 8, 32)])

    def derive(self, holder, parts):
        """Find the program address for these (offset in the input, length) parts, as Solana does."""
        slot = self.block(5 + 2 * len(parts))
        self.op(ST, 10, 0, slot + 32, 0)
        for i, (off, length) in enumerate(parts):
            self.pointer(slot + 40 + 16 * i, 1, off)
            self.op(ST, 10, 0, slot + 48 + 16 * i, length)
        self.op(MOV, 6, 1)
        for reg, base, off in ((1, 10, slot + 40), (3, 6, self.at[holder] + 40), (4, 10, slot), (5, 10, slot + 32)):
            self.op(MOV, reg, base)
            self.op(ADDI, reg, i=off)
        self.op(MOVI, 2, i=len(parts))
        self.op(CALL, i=FIND_PDA)
        self.op(MOV, 1, 6)
        return slot

    # --- statements ---
    def statements(self, body, env):
        env = dict(env)
        for s in body:
            if isinstance(s, A.Let):
                env[s.name] = self.local(s.expr, env, 2)
            elif isinstance(s, Require):
                self.jump(s.expr, env, 2, self.error(s.code), False)
            elif isinstance(s, Assign):
                self.assign(s, env)
            elif isinstance(s, Send):
                self.send(s, env)
            elif isinstance(s, Mark):
                self.mark(s, env)
            elif isinstance(s, IfStmt):
                other, end = self.asm.fresh("else"), self.asm.fresh("end")
                self.jump(s.cond, env, 2, other, False)
                self.statements(s.then, env)
                if s.otherwise:
                    self.jmp(JA, 0, 0, end)
                self.asm.label(other)
                if s.otherwise:
                    self.statements(s.otherwise, env)
                    self.asm.label(end)

    def send(self, s, env):
        """Move r2 lamports. A program account pays directly; a wallet pays through the system program."""
        if self.kinds[s.source] in TOKENS:
            return self.send_tokens(s, env)
        source, target = self.at[s.source], self.at[s.target]
        if s.amount is None:
            self.op(LDX, 3, 1, source + LAMPORTS)
            self.op(MOV, 2, 3)
        else:
            self.value(s.amount, env, 2)
            self.op(LDX, 3, 1, source + LAMPORTS)
            self.op(MOV, 4, 3)
            if self.types[s.source]:
                self.constant(5, self.types[s.source].reserve)
                self.jmp(JUMP["<"], 4, 5, self.error(ERR_FUNDS))
                self.op(SUB, 4, 5)
            self.jmp(JUMP["<"], 4, 2, self.error(ERR_FUNDS))
        self.op(LDX, 5, 1, target + LAMPORTS)
        self.op(ADD, 5, 2)
        self.jmp(JUMP["<"], 5, 2, self.error(ERR_ARITHMETIC))
        if not self.types[s.source]:
            # Data: the number 2 in four bytes, then the amount in eight.
            data = self.block(2)
            self.op(MOV, 3, 2)
            self.op(0x67, 3, i=32)
            self.op(ADDI, 3, i=2)
            self.op(STX, 10, 3, data)
            self.op(0x77, 2, i=32)
            self.op(STX, 10, 2, data + 8)
            return self.invoke("system_program", data, 12, ((s.source, True, True), (s.target, True, False)))
        self.op(SUB, 3, 2)
        self.op(STX, 1, 3, source + LAMPORTS)
        self.op(STX, 1, 5, target + LAMPORTS)
        if s.amount is None:
            for off in range(0, self.types[s.source].size, 8):
                self.op(ST, 1, 0, source + HEADER + off, 0)

    def mark(self, s, env):
        """Create the empty account that says this ID was used, at an address only this ID leads to.

        The account is funded first and then assigned to this program. Creating it in one call would
        fail if a stranger had already sent SOL to the address.
        """
        at, ins = self.at[s.name], self.ins
        parts = [(self.at[s.account] + 8, 32), (self.ix, 8),
                 (self.ix + ins.arg_offset(s.arg), 32 if dict(ins.args)[s.arg] == "key" else 8)]
        slot = self.derive(s.account, parts)
        self.same_key(1, at + 8, 10, slot)
        for k in range(0, 32, 8):  # still a plain address, owned by the system program
            self.op(LDX, 2, 1, at + 40 + k)
            self.jmp(JNEI, 2, 0, self.error(ERR_USED), 0)
        self.send(Send(amount=A.IntLit(value=MARK_RENT), source=s.payer, target=s.name), env)
        # Data: the number 1 in four bytes, then the new owner in 32.
        data = self.block(5)
        self.op(MOVI, 3, i=1)
        for k in range(0, 32, 8):
            self.op(LDX, 2, 1, self.ix + ins.size + k)
            self.op(MOV, 4, 2)
            self.op(0x67, 4, i=32)
            self.op(ADD, 4, 3)
            self.op(STX, 10, 4, data + k)
            self.op(MOV, 3, 2)
            self.op(0x77, 3, i=32)
        self.op(STX, 10, 3, data + 32)
        self.invoke("system_program", data, 36, ((s.name, True, True),), parts, slot)

    def send_tokens(self, s, env):
        """Move r2 tokens with the token program's Transfer."""
        source, target = self.at[s.source] + HEADER, self.at[s.target] + HEADER
        self.value(s.amount, env, 2)
        amount = self.block(1)
        self.op(STX, 10, 2, amount)
        self.same_key(1, source, 1, target)  # the same mint
        self.op(LDX, 2, 10, amount)
        self.op(LDX, 3, 1, source + 64)
        self.jmp(JUMP["<"], 3, 2, self.error(ERR_FUNDS))
        self.op(LDX, 3, 1, target + 64)
        self.op(ADD, 3, 2)
        self.jmp(JUMP["<"], 3, 2, self.error(ERR_ARITHMETIC))
        # Data: the number 3 in one byte, then the amount in eight.
        data = self.block(2)
        self.op(MOV, 3, 2)
        self.op(0x67, 3, i=8)
        self.op(ADDI, 3, i=3)
        self.op(STX, 10, 3, data)
        self.op(0x77, 2, i=56)
        self.op(STX, 10, 2, data + 8)
        holder = self.ins.holders[s.source]
        ours = self.authorities.get(holder)
        self.invoke("token_program", data, 9, ((s.source, True, False), (s.target, True, False),
                                               (authority_name(holder) if ours else holder, False, True)),
                    [(self.at[holder] + 8, 32)], ours)

    def invoke(self, program, data, size, accounts, parts=(), authority=None):
        """Call another program using Solana's C layout. ``authority`` signs with the address ``derive`` found."""
        n, last = len(accounts), 16 * max(len(parts), 1)
        call = self.block(5 + 2 * n + 7 * n + 4 + last // 8)
        metas = call + 40
        infos = metas + 16 * n
        seeds = infos + 56 * n
        self.pointer(call, 1, self.at[program] + 8)
        self.pointer(call + 8, 10, metas)
        self.op(ST, 10, 0, call + 16, n)
        self.pointer(call + 24, 10, data)
        self.op(ST, 10, 0, call + 32, size)
        for i, (name, writable, signs) in enumerate(accounts):
            at, length = self.at[name], data_size(self.ins, self.kinds[name], self.types[name])
            self.pointer(metas + 16 * i, 1, at + 8)
            self.op(ST, 10, 0, metas + 16 * i + 8, writable | signs << 8)
            info = infos + 56 * i
            self.pointer(info, 1, at + 8)
            self.pointer(info + 8, 1, at + LAMPORTS)
            self.op(ST, 10, 0, info + 16, length)
            self.pointer(info + 24, 1, at + HEADER)
            self.pointer(info + 32, 1, at + 40)
            self.op(LDX, 3, 1, at + HEADER + (length + 7 & ~7) + SPARE - 8)
            self.op(STX, 10, 3, info + 40)
            self.op(ST, 10, 0, info + 48, (signs and not authority) | writable << 8)
        if authority:  # seeds: the parts of the address, then the bump
            for i, (off, length) in enumerate(parts):
                self.pointer(seeds + 16 * i, 1, off)
                self.op(ST, 10, 0, seeds + 16 * i + 8, length)
            self.pointer(seeds + last, 10, authority + 32)
            self.op(ST, 10, 0, seeds + last + 8, 1)
            self.pointer(seeds + last + 16, 10, seeds)
            self.op(ST, 10, 0, seeds + last + 24, len(parts) + 1)
        self.op(MOV, 6, 1)
        for reg, off in ((1, call), (2, infos), (4, seeds + last + 16)):
            self.op(MOV, reg, 10)
            self.op(ADDI, reg, i=off)
        self.op(MOVI, 3, i=n)
        if not authority:
            self.op(MOVI, 4, i=0)
        self.op(MOVI, 5, i=int(bool(authority)))
        self.op(CALL, i=INVOKE_SIGNED - (1 << 32))
        self.op(MOV, 1, 6)

    def assign(self, s, env):
        _, base, off = self.place(s.target, env)
        if s.target.typ == "key":
            _, src, at = self.place(s.expr, env)
            for k in range(0, 32, 8):
                self.op(LDX, 2 + k // 8, src, at + k)
            for k in range(0, 32, 8):
                self.op(STX, base, 2 + k // 8, off + k)
            return
        self.value(s.expr, env, 2)
        self.op(STX, base, 2, off)

    def local(self, node, env, dst):
        """Evaluate into a new stack slot."""
        if isinstance(node, A.ByteArray):
            slots = []
            for item in node.items:
                self.value(item, env, dst)
                self.jmp(JUMP[">"] ^ 8, dst, 0, self.error(ERR_ARITHMETIC), 255)
                slot = self.slot()
                self.op(STX, 10, dst, slot)
                slots.append(slot)
            return "bytes", 10, tuple(slots)
        self.value(node, env, dst)
        slot = self.slot()
        self.op(STX, 10, dst, slot)
        return "mem", 10, slot

    def place(self, node, env):
        if isinstance(node, A.Ident):
            return env[node.name]
        assert isinstance(node, Field)
        at = self.at[node.account]
        if node.name == "lamports":
            return "mem", 1, at + LAMPORTS
        if self.kinds[node.account] in TOKENS and node.name != "address":
            return "mem", 1, at + HEADER + TOKEN_FIELDS[node.name][1]
        if node.name == "address":
            return "mem", 1, at + 8
        return "mem", 1, at + HEADER + self.types[node.account].offset(node.name) + self.field_shift()

    # --- expressions ---
    def value(self, node, env, dst):
        """Leave a u64 or bool in ``dst``, using only higher registers and r0."""
        if dst > LAST - 2:
            raise CompileError("this expression is nested too deeply; name a part of it with 'let'", node.line, node.col)
        if isinstance(node, A.ByteIndex):
            _, base, slots = env[node.array.name]
            self.value(node.index, env, dst)
            end = self.asm.fresh("byte_index_end")
            for index, off in enumerate(slots):
                skip = self.asm.fresh("byte_index_next")
                self.jmp(JNEI, dst, 0, skip, index)
                self.op(LDX, dst, base, off)
                self.jmp(JA, 0, 0, end)
                self.asm.label(skip)
            self.jmp(JA, 0, 0, self.error(ERR_ARITHMETIC))
            self.asm.label(end)
        elif isinstance(node, A.IntLit):
            self.constant(dst, node.value)
        elif isinstance(node, A.BoolLit):
            self.op(MOVI, dst, i=int(node.value))
        elif isinstance(node, A.Ident) and node.name == "U64_MAX":
            self.op(MOVI, dst, i=-1)
        elif isinstance(node, Field) and node.name == "available":
            low = self.asm.fresh("reserve")
            self.op(LDX, 0, 1, self.at[node.account] + LAMPORTS)
            self.op(MOVI, dst, i=0)
            self.constant(dst + 1, self.types[node.account].reserve)
            self.jmp(JUMP["<"], 0, dst + 1, low)
            self.op(MOV, dst, 0)
            self.op(SUB, dst, dst + 1)
            self.asm.label(low)
        elif isinstance(node, Field) and self.kinds[node.account] == "mint" and node.name != "lamports":
            self.mint_field(node.name, self.at[node.account] + HEADER, dst)
        elif isinstance(node, (A.Ident, Field)):
            _, base, off = self.place(node, env)
            self.op(LDX, dst, base, off)
        elif isinstance(node, A.BinOp) and node.op not in ("&&", "||"):
            self.arithmetic(node, env, dst)
        elif isinstance(node, A.Unary) and node.op == "~":
            self.value(node.expr, env, dst)
            self.op(XORI, dst, i=-1)
        elif isinstance(node, (A.BinOp, A.Unary, A.Compare)):
            end = self.asm.fresh("bool")
            false = self.asm.fresh("false")
            self.jump(node, env, dst, false, False)
            self.op(MOVI, dst, i=1)
            self.jmp(JA, 0, 0, end)
            self.asm.label(false)
            self.op(MOVI, dst, i=0)
            self.asm.label(end)
        elif isinstance(node, A.If):
            self.if_value(node, env, dst)
        elif isinstance(node, A.Match):
            self.match_value(node, env, dst)
        elif isinstance(node, A.Call):
            self.call(node, env, dst)
        else:  # pragma: no cover
            raise CompileError(f"unsupported expression {type(node).__name__}", node.line, node.col)

    def arithmetic(self, node, env, dst):
        bad, rhs = self.error(ERR_ARITHMETIC), dst + 1
        self.value(node.left, env, dst)
        self.value(node.right, env, rhs)
        if node.op == "+":
            self.op(ADD, dst, rhs)
            self.jmp(JUMP["<"], dst, rhs, bad)
        elif node.op == "-":
            self.jmp(JUMP["<"], dst, rhs, bad)
            self.op(SUB, dst, rhs)
        elif node.op == "*":
            zero = self.asm.fresh("mul")
            self.op(MOV, 0, dst)
            self.op(MUL, dst, rhs)
            self.jmp(JEQI, rhs, 0, zero, 0)
            self.op(MOV, rhs + 1, dst)
            self.op(DIV, rhs + 1, rhs)
            self.jmp(JNE, rhs + 1, 0, bad)
            self.asm.label(zero)
        elif node.op in ("&", "|", "^"):
            self.op({"&": AND, "|": OR, "^": XOR}[node.op], dst, rhs)
        else:
            self.jmp(JEQI, rhs, 0, bad, 0)
            self.op(DIV if node.op == "/" else MOD, dst, rhs)

    def if_value(self, node, env, dst):
        other, end = self.asm.fresh("else"), self.asm.fresh("end")
        self.jump(node.cond, env, dst, other, False)
        self.body(node.then, env, dst)
        self.jmp(JA, 0, 0, end)
        self.asm.label(other)
        if isinstance(node.otherwise, A.Block):
            self.body(node.otherwise, env, dst)
        elif node.otherwise is not None:
            self.value(node.otherwise, env, dst)
        self.asm.label(end)

    def match_value(self, node, env, dst):
        where, end = self.local(node.scrut, env, dst), self.asm.fresh("matched")
        for pattern, arm in node.arms:
            skip, inner = self.asm.fresh("arm"), env
            if pattern.kind == "lit":
                self.op(LDX, dst, 10, where[2])
                self.constant(dst + 1, int(pattern.value))
                self.jmp(JNE, dst, dst + 1, skip)
            elif pattern.kind == "binding":
                inner = {**env, pattern.name: where}
            self.value(arm, inner, dst)
            self.jmp(JA, 0, 0, end)
            self.asm.label(skip)
        self.jmp(JA, 0, 0, self.error(ERR_ARITHMETIC))  # not reached: a match has a catch-all arm
        self.asm.label(end)

    def body(self, block, env, dst):
        env = dict(env)
        for s in block.stmts:
            if isinstance(s, A.Let):
                env[s.name] = self.local(s.expr, env, dst)
            elif isinstance(s, A.Return):
                result, done = self.returns[-1]
                self.value(s.expr, env, result)
                self.jmp(JA, 0, 0, done)
            else:
                self.value(s.expr, env, dst)
        if block.tail is not None:
            self.value(block.tail, env, dst)

    returns = ()

    def call(self, node, env, dst):
        if node.name == "trap":
            self.jmp(JA, 0, 0, self.error(ERR_ARITHMETIC))
        elif node.name == "assert":
            self.jump(node.args[0], env, dst, self.error(ERR_ARITHMETIC), False)
            self.op(MOVI, dst, i=1)
        elif node.name == "muldiv":
            self.muldiv(node, env, dst)
        elif node.name == "ceildiv":
            raise CompileError("ceildiv is not supported in programs yet; use muldiv", node.line, node.col)
        else:
            fn = self.program.functions[node.name]
            inner = {name: self.local(arg, env, dst) for (name, _), arg in zip(fn.params, node.args)}
            done = self.asm.fresh("done")
            self.returns = (*self.returns, (dst, done))
            self.body(fn.body, inner, dst)
            self.returns = self.returns[:-1]
            self.asm.label(done)

    def muldiv(self, node, env, dst):
        self.uses_divide = True
        args = [self.local(arg, env, dst) for arg in node.args]
        saved = [(r, self.slot()) for r in range(2, dst)]
        for r, slot in saved:
            self.op(STX, 10, r, slot)
        for r, (_, base, off) in zip((6, 7, 8), args):
            self.op(LDX, r, base, off)
        long, end = self.asm.fresh("long"), self.asm.fresh("divided")
        if self.quick:  # try the short division first
            for r, limit in ((8, SMALL), (7, WIDE)):
                self.constant(5, limit)
                self.jmp(JUMP[">="], r, 5, long)
            self.jmp(JUMP[">"], 6, 8, long)
            self.jmp(JEQI, 8, 0, long, 0)
            self.cores.append(emit_core(self.asm, False, 6, 7, 8, 0, 5))
            self.op(MOV, 0, 6)
            self.jmp(JA, 0, 0, end)
            self.asm.label(long)
        self.asm.call("divide")
        self.jmp(JNEI, 5, 0, self.error(ERR_ARITHMETIC), 0)
        self.asm.label(end)
        for r, slot in saved:
            self.op(LDX, r, 10, slot)
        self.op(MOV, dst, 0)

    # --- conditions ---
    def jump(self, node, env, dst, label, when):
        """Jump to ``label`` if the condition equals ``when``; otherwise fall through."""
        if isinstance(node, A.Unary) and node.op == "!":
            self.jump(node.expr, env, dst, label, not when)
        elif isinstance(node, A.BinOp) and node.op in ("&&", "||"):
            if when == (node.op == "||"):
                self.jump(node.left, env, dst, label, when)
                self.jump(node.right, env, dst, label, when)
            else:
                skip = self.asm.fresh("skip")
                self.jump(node.left, env, dst, skip, not when)
                self.jump(node.right, env, dst, label, when)
                self.asm.label(skip)
        elif isinstance(node, A.Compare):
            self.comparison(node, env, dst, label, when)
        else:
            self.value(node, env, dst)
            self.jmp(JNEI if when else JEQI, dst, 0, label, 0)

    def comparison(self, node, env, dst, label, when):
        fail = self.asm.fresh("unequal") if when else label
        if node.first.typ == "key":
            if len(node.ops) != 1:
                raise CompileError("compare keys two at a time", node.line, node.col)
            op, right = node.ops[0]
            if op == "!=":
                fail, label, when = (label, None, False) if when else (self.asm.fresh("differ"), label, True)
            for k in range(0, 32, 8):
                for r, side in ((dst, node.first), (dst + 1, right)):
                    _, base, off = self.place(side, env)
                    self.op(LDX, r, base, off + k)
                self.jmp(JNE, dst, dst + 1, fail)
            if when:
                self.jmp(JA, 0, 0, label)
                self.asm.label(fail)
            return
        self.value(node.first, env, dst)
        for i, (op, right) in enumerate(node.ops):
            last = i == len(node.ops) - 1
            use, target = (op, label) if last and when else (NOT[op], fail)
            if last and isinstance(right, A.IntLit) and right.value < 1 << 31:
                self.jmp(JUMP[use] ^ 8, dst, 0, target, right.value)
                continue
            self.value(right, env, dst + 1)
            self.jmp(JUMP[use], dst, dst + 1, target)
            if not last:
                self.op(MOV, dst, dst + 1)
        if when:
            self.asm.label(fail)

    # --- 128-bit division ---
    def divide_routine(self):
        """r0 = floor(r6 * r7 / r8) and r5 = 0, or r5 = 1 if it does not fit or r8 is zero."""
        asm = self.asm
        asm.label("divide")
        entry = len(asm.rows)
        self.jmp(JEQI, 8, 0, "divide.fail", 0)
        start = len(asm.rows)
        _emit_wide_product(asm, "full")
        split = len(asm.rows)
        before = set(asm.labels)
        emit_draft_divide(asm, "divide.fail", result_reg=0)
        normal = next(at for name, at in asm.labels.items() if name not in before and name.startswith("md.top"))
        done = len(asm.rows)
        self.op(MOVI, 5, i=0)
        self.op(EXIT)
        asm.label("divide.fail")
        overflow = len(asm.rows)
        self.op(MOVI, 5, i=1)
        self.op(EXIT)
        return Divider(entry, start, split, normal, done, overflow, (done + 1, overflow + 1))


def compile_program(source, network="both", optimize=False, base_dir=None):
    """Compile checked source. Returns a ``Build`` with the ELF and hints for the prover.

    ``network`` is the compile-time target: "both" (the default) emits a layout
    for each System Program account size; "devnet" or "mainnet" emits only that
    network's layout, so the ELF is smaller and runs only there.
    ``optimize`` keeps values in registers; see ``program_opt``.
    """
    started = phase_timing.start()
    program = parse_program(source, base_dir)
    if optimize and program.has_instruction_arrays:
        raise CompileError("optimized byte-array programs are not supported yet")
    phase_timing.stop("parse_and_typecheck", started)
    if getattr(program, "standalone", False):
        from .standalone_sbpf import compile_standalone
        return Build(compile_standalone(program), program, None, ())
    started = phase_timing.start()
    gen = _Gen(program, network_sizes(network), optimize)
    divider = gen.build()
    phase_timing.stop("allocate_and_emit", started)
    started = phase_timing.start()
    try:
        build = Build(elf(gen.asm.code()), program, divider, tuple(gen.cores))
    except struct.error:
        raise CompileError("this program is too large for one build") from None
    phase_timing.stop("elf_pack", started)
    return build


def compile_program_elf(source, network="both"):
    return compile_program(source, network).elf
