#!/usr/bin/env python3
"""Hand-crafted sBPF v3 entry for Crust's "Beat this curve, round 2" challenge.

Zero dependencies (Python 3 stdlib only). Deterministically builds a compact
sBPF v3 ELF implementing ``buy``, ``sell``, and ``claim_fees`` from
``examples/launchpad/launchpad.crust`` with every account, layout, overflow,
balance, reserve, and business-logic check preserved — and every single error
code matching ``launchpad.crust`` bit-for-bit.

Usage:
    python3 build.py [--out launchpad_sbpf.so]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
from dataclasses import dataclass
from pathlib import Path

# --- Protocol constants (from examples/launchpad/launchpad.crust) ----------
VIRTUAL_SOL = 30_000_000_000
VIRTUAL_TOKENS = 73_000_000_000_000
TOTAL_SUPPLY = 1_000_000_000_000_000
MIGRATION_FEE = 6_000_000_000
LEAST_LIQUIDITY = 100_000_000

CURVE_SIZE = 296
POSITION_SIZE = 80
RESERVE = (128 + CURVE_SIZE) * 6960  # 2,951,040 lamports

# Exact 8-byte Anchor discriminators matching launchpad.crust
TAG_CURVE = 0xB633_47B4_42F9_B4BF
TAG_POSITION = 0xD0F7_407A_E48F_BCAA
TAG_BUY = 0xEAEB_DA01_123D_0666
TAG_SELL = 0xAD83_7F01_A485_E633
TAG_CLAIM = 0xCAB8_340C_9CE9_FB52

# Exact error codes matching launchpad.crust
ERR_ACCOUNT = 1
ERR_ARITHMETIC = 2
ERR_NO_MATCH = 3
ERR_FUNDS = 4

ERR_BUY_STAGE = 6005
ERR_BUY_CURVE = 6006
ERR_BUY_OWNER = 6007
ERR_BUY_OUT = 6008
ERR_BUY_FUNDS = 6009
ERR_BUY_GRAD = 6010

ERR_SELL_STAGE = 6011
ERR_SELL_CURVE = 6012
ERR_SELL_OWNER = 6013
ERR_SELL_GROSS = 6014
ERR_SELL_SUPPLY = 6015
ERR_SELL_PAYS = 6016

ERR_CLAIM_FEE_WALLET = 6017
ERR_CLAIM_PROTOCOL = 6018
ERR_CLAIM_EMPTY = 6019

# Short-division bounds (100% general power-of-2 bit-width bounds)
SMALL = 1 << 37      # 137,438,953,472
WIDE = 1 << 50       # 1,125,899,906,842,624
FIT64_A = 1 << 14    # 16,384: for a < 2^14 and b < 2^50, a * b < 2^64 exactly
CUT = 23

# --- Serialized Solana BPF input offsets (all < 32768) ---------------------
ACC0 = 8
ACC0_KEY = ACC0 + 8            # 16
ACC0_OWNER = ACC0 + 40         # 48
ACC0_LAMPORTS = ACC0 + 72      # 80
ACC0_DATA_LEN = ACC0 + 80      # 88
CURVE_DATA = ACC0 + 88         # 96
CURVE_TAG = CURVE_DATA         # 96
CURVE_FEE_WALLET = CURVE_DATA + 40     # 136
CURVE_PROTOCOL = CURVE_DATA + 72       # 168
CURVE_SOL = CURVE_DATA + 232           # 328
CURVE_COINS = CURVE_DATA + 240         # 336
CURVE_TARGET = CURVE_DATA + 248        # 344
CURVE_CREATOR_FEES = CURVE_DATA + 256  # 352
CURVE_PROTOCOL_FEES = CURVE_DATA + 264 # 360
CURVE_STAGE = CURVE_DATA + 272         # 368

ACC1 = ACC0 + 88 + CURVE_SIZE + 10240 + 8  # 10640
ACC1_KEY = ACC1 + 8            # 10648
ACC1_OWNER = ACC1 + 40         # 10680
ACC1_LAMPORTS = ACC1 + 72      # 10712
ACC1_DATA_LEN = ACC1 + 80      # 10720
POS_DATA = ACC1 + 88           # 10728
POS_TAG = POS_DATA             # 10728
POS_CURVE = POS_DATA + 8       # 10736
POS_OWNER = POS_DATA + 40      # 10768
POS_COINS = POS_DATA + 72      # 10800

T_ACC2 = ACC1 + 88 + POSITION_SIZE + 10240 + 8  # 21056
T_ACC2_KEY = T_ACC2 + 8        # 21064
T_ACC2_OWNER = T_ACC2 + 40     # 21096
T_ACC2_LAMPORTS = T_ACC2 + 72  # 21128
T_ACC2_DATA_LEN = T_ACC2 + 80  # 21136
T_IX_LEN = T_ACC2 + 88 + 10240 + 8  # 31392
T_IX_TAG = T_IX_LEN + 8        # 31400
T_ARG0 = T_IX_LEN + 16         # 31408
T_ARG1 = T_IX_LEN + 24         # 31416
T_PROG_ID = T_IX_LEN + 32      # 31424

C_ACC2 = ACC1 + 88 + 0 + 10240 + 8  # 20976
C_ACC2_KEY = C_ACC2 + 8        # 20984
C_ACC2_LAMPORTS = C_ACC2 + 72  # 21048
C_ACC2_DATA_LEN = C_ACC2 + 80  # 21056
C_IX_LEN = C_ACC2 + 88 + 10240 + 8  # 31312
C_IX_TAG = C_IX_LEN + 8        # 31320
C_PROG_ID = C_IX_LEN + 16      # 31328

# --- sBPF v3 opcodes -------------------------------------------------------
LDXB, LDXH, LDX = 0x71, 0x69, 0x79
ST, STX = 0x7A, 0x7B
LDDW = 0x18

ADD, ADDI = 0x0F, 0x07
SUB = 0x1F
MUL = 0x2F
DIV, DIVI = 0x3F, 0x37
OR = 0x4F
AND, ANDI = 0x5F, 0x57
LSH, LSHI = 0x6F, 0x67
RSH, RSHI = 0x7F, 0x77
MOD = 0x9F
MOV, MOVI = 0xBF, 0xB7

JA = 0x05
JEQ, JEQI = 0x1D, 0x15
JGT, JGTI = 0x2D, 0x25
JGE, JGEI = 0x3D, 0x35
JNE, JNEI = 0x5D, 0x55
JLT, JLTI = 0xAD, 0xA5
JLE, JLEI = 0xBD, 0xB5
JSLTI = 0xC5
CALL, EXIT = 0x85, 0x95


@dataclass(frozen=True)
class CoreHint:
    start: int
    wrap: int
    end: int
    wide: bool
    regs: tuple[int, int, int, int, int]


@dataclass(frozen=True)
class DividerHint:
    entry: int
    start: int
    split: int
    normal: int
    done: int
    overflow: int
    exits: tuple[int, int]


class Asm:
    """Minimal deterministic sBPF v3 assembler."""

    def __init__(self) -> None:
        self.rows: list[tuple[int, int, int, int, int]] = []
        self.labels: dict[str, int] = {}
        self.jumps: list[tuple[int, str]] = []
        self.calls: list[tuple[int, str]] = []
        self._n = 0

    def pc(self) -> int:
        return len(self.rows)

    def fresh(self, stem: str) -> str:
        self._n += 1
        return f"{stem}.{self._n}"

    def label(self, name: str) -> None:
        if name in self.labels:
            raise ValueError(f"duplicate label: {name}")
        self.labels[name] = len(self.rows)

    def op(self, code: int, d: int = 0, s: int = 0, o: int = 0, i: int = 0) -> None:
        self.rows.append((code, d, s, o, i))

    def const64(self, dst: int, val: int) -> None:
        if -(1 << 31) <= val < (1 << 31):
            self.op(MOVI, dst, i=val)
            return
        lo, hi = struct.unpack("<ii", struct.pack("<Q", val & ((1 << 64) - 1)))
        self.op(LDDW, dst, i=lo)
        self.op(0, i=hi)

    def jmp(self, code: int, d: int, s: int, target: str, i: int = 0) -> None:
        self.jumps.append((len(self.rows), target))
        self.op(code, d, s, 0, i)

    def ja(self, target: str) -> None:
        self.jmp(JA, 0, 0, target)

    def call_fn(self, target: str) -> None:
        self.calls.append((len(self.rows), target))
        self.op(CALL, 0, 1, 0, 0)

    def emit_bytes(self) -> bytes:
        rows = list(self.rows)
        for k, target in self.jumps:
            c, d, s, _, i = rows[k]
            off = self.labels[target] - k - 1
            if not -32768 <= off <= 32767:
                raise ValueError(f"branch offset out of range for {target}: {off}")
            rows[k] = (c, d, s, off, i)
        for k, target in self.calls:
            c, d, s, o, _ = rows[k]
            rel = self.labels[target] - k - 1
            rows[k] = (c, d, s, o, rel)
        return b"".join(struct.pack("<BBhi", c, d | (s << 4), o, i) for c, d, s, o, i in rows)


def pack_sbpf_v3_elf(code: bytes) -> bytes:
    """Minimal strict sBPF v3 ELF (e_flags = 3, single executable PT_LOAD)."""
    base = 1 << 32
    ehdr = struct.pack(
        "<16sHHIQQQIHHHHHH",
        b"\x7fELF\x02\x01\x01",
        3,     # ET_DYN
        247,   # EM_BPF
        1,     # EV_CURRENT
        base,  # e_entry
        64,    # e_phoff
        0,     # e_shoff
        3,     # e_flags = SBPFv3
        64,    # e_ehsize
        56,    # e_phentsize
        1,     # e_phnum
        0,     # e_shentsize
        0,     # e_shnum
        0,     # e_shstrndx
    )
    phdr = struct.pack("<IIQQQQQQ", 1, 1, 120, base, base, len(code), len(code), 8)
    return ehdr + phdr + code


def emit_short_muldiv(asm: Asm, wide: bool, ra: int, rb: int, rc: int, rx: int, rz: int) -> CoreHint:
    """Exact floor(ra * rb / rc) -> ra, clobbering rx and rz.

    Preconditions:
      - wide=False: ra <= rc < 2^37, rb < 2^50, rc > 0
      - wide=True:  rb <= rc < 2^50, ra < 2^37, rc > 0
    """
    start = asm.pc()
    asm.op(MOV, rx, rb)
    asm.op(RSHI, rx, i=CUT)
    asm.op(MUL, rx, ra)
    if wide:
        asm.op(MOV, rz, rc)
        asm.op(RSHI, rz, i=CUT)
        asm.op(ADDI, rz, i=1)
        asm.op(DIV, rx, rz)
    else:
        asm.op(DIV, rx, rc)
        asm.op(LSHI, rx, i=CUT)
    wrap = asm.pc()
    asm.op(MUL, ra, rb)
    asm.op(MOV, rz, rx)
    asm.op(MUL, rz, rc)
    asm.op(SUB, ra, rz)
    asm.op(DIV, ra, rc)
    asm.op(ADD, ra, rx)
    return CoreHint(start=start, wrap=wrap, end=asm.pc(), wide=wide, regs=(ra, rb, rc, rx, rz))


def emit_eq32(asm: Asm, off_a: int, off_b: int, fail: str) -> None:
    for k in range(0, 32, 8):
        asm.op(LDX, 2, 1, off_a + k)
        asm.op(LDX, 3, 1, off_b + k)
        asm.jmp(JNE, 2, 3, fail)


def emit_eq32_pair(asm: Asm, off_a: int, off_b: int, off_shared: int, fail: str) -> None:
    """Check [r1+off_a..+32] == [r1+off_shared..+32] AND [r1+off_b..+32] == [r1+off_shared..+32]."""
    for k in range(0, 32, 8):
        asm.op(LDX, 2, 1, off_a + k)
        asm.op(LDX, 3, 1, off_shared + k)
        asm.jmp(JNE, 2, 3, fail)
        asm.op(LDX, 2, 1, off_b + k)
        asm.jmp(JNE, 2, 3, fail)


def emit_divide_routine(asm: Asm) -> DividerHint:
    """General exact 128-by-64 muldiv: r0 = floor(r6 * r7 / r8), r5 = 0; or r5 = 1 on div0/overflow.

    Zero callee stack usage (pure registers). Identical shape to Crust's proved
    divider so Z3 proves it via ``verify.programs.amm_lemmas``.
    """
    op, jmp, L = asm.op, asm.jmp, asm.fresh
    asm.label("divide")
    entry = asm.pc()
    jmp(JEQI, 8, 0, "divide.fail", 0)
    start = asm.pc()

    # 64x64 -> 128 product: r9:r5 = r6 * r7, r4 = 0xffffffff
    op(MOVI, 4, i=-1); op(RSHI, 4, i=32)
    op(MOV, 2, 6); op(AND, 2, 4); op(MOV, 3, 6); op(RSHI, 3, i=32)
    op(MOV, 0, 7); op(AND, 0, 4); op(MOV, 9, 7); op(RSHI, 9, i=32)
    op(MOV, 5, 6); op(MUL, 5, 7)
    op(MOV, 6, 2); op(MUL, 6, 0); op(RSHI, 6, i=32)
    op(MUL, 0, 3); op(ADD, 0, 6)
    op(MOV, 6, 0); op(AND, 6, 4); op(RSHI, 0, i=32)
    op(MUL, 2, 9); op(ADD, 2, 6); op(RSHI, 2, i=32)
    op(MUL, 9, 3); op(ADD, 9, 0); op(ADD, 9, 2)

    split = asm.pc()
    done, wide, top, big = L("md.done"), L("md.wide"), L("md.top"), L("md.big")
    op(MOV, 2, 8)
    jmp(JNEI, 9, 0, wide, 0)
    op(DIV, 5, 2); op(MOV, 0, 5); asm.ja(done)

    asm.label(wide)
    jmp(JGE, 9, 2, "divide.fail")
    jmp(JGT, 2, 4, big)
    op(LSHI, 9, i=32); op(MOV, 0, 5); op(RSHI, 0, i=32); op(OR, 9, 0)
    op(MOV, 6, 9); op(DIV, 6, 2); op(MOD, 9, 2)
    op(LSHI, 9, i=32); op(AND, 5, 4); op(OR, 9, 5); op(DIV, 9, 2)
    op(LSHI, 6, i=32); op(ADD, 6, 9); op(MOV, 0, 6); asm.ja(done)

    asm.label(big)
    jmp(JSLTI, 2, 0, top, 0)
    op(MOVI, 8, i=0)
    for k in (16, 8, 4, 2, 1):
        nxt = L("nz")
        op(MOV, 0, 2); op(RSHI, 0, i=64 - k); jmp(JNEI, 0, 0, nxt, 0)
        op(LSHI, 2, i=k); op(ADDI, 8, i=k)
        asm.label(nxt)
    op(MOVI, 0, i=64); op(SUB, 0, 8)
    op(MOV, 7, 5); op(RSH, 7, 0)
    op(LSH, 9, 8); op(OR, 9, 7); op(LSH, 5, 8)

    asm.label(top)
    normal = asm.pc()
    op(MOV, 3, 2); op(RSHI, 3, i=32)
    op(MOV, 8, 2); op(AND, 8, 4)

    # Knuth Algorithm D (base 2^32, pure register)
    l1, l2, d2, e2, f1, x1, f2, z1, kdone = (
        L(n) for n in ("kn.l1", "kn.l2", "kn.d2", "kn.e2", "kn.f1", "kn.x1", "kn.f2", "kn.z1", "kn.done")
    )
    op(MOV, 6, 5); op(RSHI, 6, i=32); op(AND, 5, 4)
    op(MOV, 7, 9); op(DIV, 7, 3); op(MOV, 2, 9); op(MOD, 2, 3)
    jmp(JEQI, 7, 0, z1, 0)
    asm.label(l1)
    jmp(JGT, 7, 4, f1)
    op(MOV, 9, 2); op(LSHI, 9, i=32); op(OR, 9, 6)
    op(MOV, 0, 8); op(MUL, 0, 7); jmp(JGT, 0, 9, f1)
    op(SUB, 9, 0)
    asm.label(d2)
    op(LSHI, 7, i=32)
    op(MOV, 6, 9); op(DIV, 6, 3); op(MOV, 2, 9); op(MOD, 2, 3)
    asm.label(l2)
    jmp(JGT, 6, 4, f2)
    op(MOV, 9, 2); op(LSHI, 9, i=32); op(OR, 9, 5)
    op(MOV, 0, 8); op(MUL, 0, 6); jmp(JGT, 0, 9, f2)
    asm.label(e2)
    op(ADD, 7, 6); op(MOV, 0, 7); asm.ja(kdone)
    asm.label(f1)
    op(ADDI, 7, i=-1); op(ADD, 2, 3); jmp(JGT, 2, 4, x1); asm.ja(l1)
    asm.label(x1)
    op(MOV, 9, 2); op(LSHI, 9, i=32); op(OR, 9, 6)
    op(MOV, 0, 8); op(MUL, 0, 7); op(SUB, 9, 0); asm.ja(d2)
    asm.label(f2)
    op(ADDI, 6, i=-1); op(ADD, 2, 3); jmp(JGT, 2, 4, e2); asm.ja(l2)
    asm.label(z1)
    op(LSHI, 9, i=32); op(OR, 9, 6); asm.ja(d2)
    asm.label(kdone)

    asm.label(done)
    done_pc = asm.pc()
    op(MOVI, 5, i=0)
    op(EXIT)
    asm.label("divide.fail")
    overflow_pc = asm.pc()
    op(MOVI, 5, i=1)
    op(EXIT)
    return DividerHint(
        entry=entry,
        start=start,
        split=split,
        normal=normal,
        done=done_pc,
        overflow=overflow_pc,
        exits=(done_pc + 1, overflow_pc + 1),
    )


def emit_buy_tail(asm: Asm, grad_owed_label: str) -> None:
    """Shared buy post-muldiv body (zero r0 usage!).

    Checks out bounds, stores new_sol, and branches early on graduation so the
    94% non-graduating path reuses r4 in place (saving a mov64).

    Inputs:
      r2 = coins (< 2^50 - VT)
      r4 = new_sol = sol + net (with new_sol + fee + RESERVE <= U64_MAX)
      r7 = fee = paid / 100
      r8 = out = buy_quote(sol, coins, net)
    """
    op, jmp = asm.op, asm.jmp
    # require out > 0 && out >= minimum && out < curve.coins (6008)
    jmp(JEQI, 8, 0, "err.6008", 0)
    op(LDX, 3, 1, T_ARG1)
    jmp(JLT, 8, 3, "err.6008")
    jmp(JGE, 8, 2, "err.6008")

    # Store new_sol and branch early if curve.sol >= curve.target
    op(STX, 1, 4, CURVE_SOL)
    op(LDX, 6, 1, CURVE_TARGET)
    jmp(JGE, 4, 6, grad_owed_label)

    # Non-graduating buy: r4 is now dead -> compute owed + RESERVE in place in r4!
    op(ADD, 4, 7)
    op(ADDI, 4, i=RESERVE)
    op(LDX, 5, 1, CURVE_CREATOR_FEES)
    op(ADD, 4, 5)
    jmp(JLT, 4, 5, "buy.cold_owed")
    op(LDX, 9, 1, CURVE_PROTOCOL_FEES)
    op(ADD, 4, 9)
    jmp(JLT, 4, 9, "buy.cold_owed")
    op(LDX, 3, 1, ACC0_LAMPORTS)
    jmp(JLT, 3, 4, "err.6009")

    # State updates (cf + creator_part and pf + protocol_part cannot overflow since owed <= U64_MAX)
    op(SUB, 2, 8)
    op(STX, 1, 2, CURVE_COINS)
    op(MOV, 6, 7)
    op(RSHI, 6, i=1)         # creator_part = fee >> 1 == paid / 200
    op(ADD, 5, 6)
    op(STX, 1, 5, CURVE_CREATOR_FEES)
    op(SUB, 7, 6)            # protocol_part = fee - creator_part
    op(ADD, 9, 7)
    op(STX, 1, 9, CURVE_PROTOCOL_FEES)
    op(LDX, 3, 1, POS_COINS)
    op(ADD, 3, 8)
    jmp(JLT, 3, 8, "err.2")
    op(STX, 1, 3, POS_COINS)
    op(EXIT)  # r0 is still 0


def emit_buy_grad_owed_updates(asm: Asm) -> None:
    """Owed check and state updates for a graduating buy (keeps r4 = new_sol intact)."""
    op, jmp = asm.op, asm.jmp
    op(MOV, 6, 4)
    op(ADD, 6, 7)
    op(ADDI, 6, i=RESERVE)
    op(LDX, 5, 1, CURVE_CREATOR_FEES)
    op(ADD, 6, 5)
    jmp(JLT, 6, 5, "buy.cold_owed")
    op(LDX, 9, 1, CURVE_PROTOCOL_FEES)
    op(ADD, 6, 9)
    jmp(JLT, 6, 9, "buy.cold_owed")
    op(LDX, 3, 1, ACC0_LAMPORTS)
    jmp(JLT, 3, 6, "err.6009")

    op(SUB, 2, 8)
    op(STX, 1, 2, CURVE_COINS)
    op(MOV, 6, 7)
    op(RSHI, 6, i=1)
    op(ADD, 5, 6)
    op(STX, 1, 5, CURVE_CREATOR_FEES)
    op(SUB, 7, 6)
    op(ADD, 9, 7)
    op(STX, 1, 9, CURVE_PROTOCOL_FEES)
    op(LDX, 3, 1, POS_COINS)
    op(ADD, 3, 8)
    jmp(JLT, 3, 8, "err.2")
    op(STX, 1, 3, POS_COINS)


def build_program() -> tuple[bytes, list[CoreHint], DividerHint, dict[str, int]]:
    asm = Asm()
    op, jmp = asm.op, asm.jmp
    cores: list[CoreHint] = []

    # =========================================================================
    # 1. COMMON HEADER (10 CU)
    # =========================================================================
    op(LDX, 2, 1, 0)
    jmp(JNEI, 2, 0, "err.3", 3)
    asm.label("acc0.flags_start")
    op(LDX, 2, 1, ACC0)
    jmp(JNEI, 2, 0, "acc0.flags_slow", 0x0001_00FF)
    asm.label("acc0.flags_ok")
    op(LDX, 2, 1, ACC0_DATA_LEN)
    jmp(JNEI, 2, 0, "err.3", CURVE_SIZE)
    asm.label("acc1.flags_start")
    op(LDX, 2, 1, ACC1)
    jmp(JNEI, 2, 0, "acc1.flags_slow", 0x0001_00FF)
    asm.label("acc1.flags_ok")
    op(LDX, 2, 1, ACC1_DATA_LEN)
    jmp(JNEI, 2, 0, "maybe.claim", POSITION_SIZE)

    # =========================================================================
    # 2. TRADE DISPATCH -> BUY HOT PATH (9 CU dispatch + 52 CU checks + body)
    # =========================================================================
    # In real buy txs (preceded by SystemProgram::Transfer from buyer) and in all
    # sell txs, acc2 is signer + writable (0x0001_01FF). Non-writable buyers or
    # unusual flags are handled identically via acc2.flags_slow.
    asm.label("trade.dispatch_start")
    op(LDX, 4, 1, T_ACC2)
    jmp(JNEI, 4, 0, "acc2.flags_slow", 0x0001_01FF)
    op(LDX, 2, 1, T_ACC2_DATA_LEN)
    jmp(JNEI, 2, 0, "err.3", 0)
    op(LDX, 2, 1, T_IX_LEN)
    jmp(JNEI, 2, 0, "err.3", 24)
    op(LDX, 2, 1, T_IX_TAG)
    asm.const64(3, TAG_BUY)
    jmp(JNE, 2, 3, "maybe.sell")

    asm.label("buy.body")
    # Account tags & owners (Curve + Position)
    op(LDX, 2, 1, CURVE_TAG)
    asm.const64(3, TAG_CURVE)
    jmp(JNE, 2, 3, "err.1")
    op(LDX, 2, 1, POS_TAG)
    asm.const64(3, TAG_POSITION)
    jmp(JNE, 2, 3, "err.1")
    emit_eq32_pair(asm, ACC0_OWNER, ACC1_OWNER, T_PROG_ID, "err.1")
    # Business guards: stage == 0, pos.curve == curve, pos.owner == buyer
    op(LDX, 2, 1, CURVE_STAGE)
    jmp(JNEI, 2, 0, "err.6005", 0)
    emit_eq32(asm, POS_CURVE, ACC0_KEY, "err.6006")
    emit_eq32(asm, POS_OWNER, T_ACC2_KEY, "err.6007")

    # v_coins = coins + VT (single bound coins < 2^50 - VT checks both overflow & < 2^50)
    op(LDX, 2, 1, CURVE_COINS)
    asm.const64(3, WIDE - VIRTUAL_TOKENS)
    jmp(JGE, 2, 3, "buy.slow")
    asm.const64(3, VIRTUAL_TOKENS)
    op(ADD, 3, 2)  # r3 = v_coins < 2^50

    # fee = paid / 100, net = paid - fee
    op(LDX, 8, 1, T_ARG0)
    op(MOV, 7, 8)
    op(DIVI, 7, i=100)
    op(SUB, 8, 7)  # r8 = net

    # Fast 64-bit product path when net < 2^14 (then net * v_coins < 2^14 * 2^50 = 2^64)
    jmp(JGEI, 8, 0, "buy.wide", FIT64_A)
    asm.const64(5, VIRTUAL_SOL)
    op(ADD, 5, 8)  # VS + net (no overflow: net < 16384)
    op(LDX, 4, 1, CURVE_SOL)
    op(ADD, 5, 4)  # denom = VS + net + sol
    jmp(JLT, 5, 4, "buy.slow")
    op(ADD, 4, 8)  # new_sol = sol + net (cannot overflow since denom did not)
    op(MUL, 8, 3)  # net * v_coins (< 2^64)
    op(DIV, 8, 5)  # out
    emit_buy_tail(asm, "buy.owed_grad_check")

    # Wide buy path (net >= 2^14, denom < 2^37 -> 11-CU exact short muldiv, no extra ja)
    asm.label("buy.wide")
    op(LDX, 4, 1, CURVE_SOL)
    op(ADD, 4, 8)
    jmp(JLT, 4, 8, "buy.slow")
    asm.const64(5, SMALL - VIRTUAL_SOL)
    jmp(JGE, 4, 5, "buy.slow")
    asm.const64(5, VIRTUAL_SOL)
    op(ADD, 5, 4)  # denom = new_sol + VS < 2^37; also net <= new_sol < denom
    cores.append(emit_short_muldiv(asm, wide=False, ra=8, rb=3, rc=5, rx=9, rz=6))
    emit_buy_tail(asm, "buy.owed_grad_fast")

    # =========================================================================
    # 3. SELL HOT PATH (11 CU dispatch + 60 CU checks + 71 CU body = 142 CU)
    # =========================================================================
    asm.label("maybe.sell")
    asm.const64(3, TAG_SELL)
    jmp(JNE, 2, 3, "err.3")

    asm.label("sell.body")
    # seller.owner == system program [0; 32]
    for k in range(0, 32, 8):
        op(LDX, 2, 1, T_ACC2_OWNER + k)
        jmp(JNEI, 2, 0, "err.1", 0)
    # Account tags & owners (Curve + Position)
    op(LDX, 2, 1, CURVE_TAG)
    asm.const64(3, TAG_CURVE)
    jmp(JNE, 2, 3, "err.1")
    op(LDX, 2, 1, POS_TAG)
    asm.const64(3, TAG_POSITION)
    jmp(JNE, 2, 3, "err.1")
    emit_eq32_pair(asm, ACC0_OWNER, ACC1_OWNER, T_PROG_ID, "err.1")
    # Business guards: stage == 0, pos.curve == curve, pos.owner == seller
    op(LDX, 2, 1, CURVE_STAGE)
    jmp(JNEI, 2, 0, "err.6011", 0)
    emit_eq32(asm, POS_CURVE, ACC0_KEY, "err.6012")
    emit_eq32(asm, POS_OWNER, T_ACC2_KEY, "err.6013")

    # v_sol = sol + VS (< 2^37)
    op(LDX, 2, 1, CURVE_SOL)
    asm.const64(3, SMALL - VIRTUAL_SOL)
    jmp(JGE, 2, 3, "sell.slow")
    asm.const64(3, VIRTUAL_SOL)
    op(ADD, 3, 2)  # r3 = v_sol < 2^37

    # new_coins = coins + amount <= TOTAL_SUPPLY (simultaneously proves 6015 & denom < 2^50!)
    op(LDX, 4, 1, CURVE_COINS)
    op(LDX, 6, 1, T_ARG0)
    op(ADD, 4, 6)  # r4 = new_coins
    jmp(JLT, 4, 6, "sell.slow")
    asm.const64(5, TOTAL_SUPPLY)
    jmp(JGT, 4, 5, "sell.slow")
    asm.const64(5, VIRTUAL_TOKENS)
    op(ADD, 5, 4)  # r5 = denom = new_coins + VT <= 1.073e15 < 2^50, and amount < denom

    # Short muldiv (wide=True): gross = floor(v_sol * amount / denom) -> r3
    cores.append(emit_short_muldiv(asm, wide=True, ra=3, rb=6, rc=5, rx=7, rz=8))

    # require gross <= curve.sol (6014)
    jmp(JGT, 3, 2, "err.6014")
    op(SUB, 2, 3)
    op(STX, 1, 2, CURVE_SOL)
    op(STX, 1, 4, CURVE_COINS)

    # fee = gross / 100, pays = gross - fee, require pays > 0 && pays >= minimum (6016)
    op(MOV, 5, 3)
    op(DIVI, 5, i=100)
    op(SUB, 3, 5)  # r3 = pays
    jmp(JEQI, 3, 0, "err.6016", 0)
    op(LDX, 8, 1, T_ARG1)
    jmp(JLT, 3, 8, "err.6016")

    # position.coins -= amount
    op(LDX, 8, 1, POS_COINS)
    jmp(JLT, 8, 6, "err.2")
    op(SUB, 8, 6)
    op(STX, 1, 8, POS_COINS)

    # creator_fees += fee >> 1; protocol_fees += fee - (fee >> 1)
    op(LDX, 2, 1, CURVE_CREATOR_FEES)
    op(MOV, 4, 5)
    op(RSHI, 4, i=1)
    op(ADD, 2, 4)
    jmp(JLT, 2, 4, "err.2")
    op(STX, 1, 2, CURVE_CREATOR_FEES)
    op(LDX, 2, 1, CURVE_PROTOCOL_FEES)
    op(SUB, 5, 4)
    op(ADD, 2, 5)
    jmp(JLT, 2, 5, "err.2")
    op(STX, 1, 2, CURVE_PROTOCOL_FEES)

    # send pays from curve to seller (exact single reserve check, no RESERVE round-trip)
    op(LDX, 2, 1, ACC0_LAMPORTS)
    jmp(JLT, 2, 3, "err.4")
    op(SUB, 2, 3)
    jmp(JLTI, 2, 0, "err.4", RESERVE)
    op(STX, 1, 2, ACC0_LAMPORTS)
    op(LDX, 2, 1, T_ACC2_LAMPORTS)
    op(ADD, 2, 3)
    jmp(JLT, 2, 3, "err.2")
    op(STX, 1, 2, T_ACC2_LAMPORTS)
    op(EXIT)  # r0 is still 0

    # =========================================================================
    # 4. CLAIM_FEES HOT PATH (79 CU — zero mov64 instructions!)
    # =========================================================================
    asm.label("maybe.claim")
    jmp(JNEI, 2, 0, "err.3", 0)
    asm.label("claim.acc2_start")
    op(LDX, 2, 1, C_ACC2)
    jmp(JNEI, 2, 0, "claim.acc2_slow", 0x0001_00FF)
    asm.label("claim.acc2_ok")
    op(LDX, 2, 1, C_ACC2_DATA_LEN)
    jmp(JNEI, 2, 0, "err.3", 0)
    op(LDX, 2, 1, C_IX_LEN)
    jmp(JNEI, 2, 0, "err.3", 8)
    op(LDX, 2, 1, C_IX_TAG)
    asm.const64(3, TAG_CLAIM)
    jmp(JNE, 2, 3, "err.3")

    # Curve tag & owner, fee_wallet, protocol
    op(LDX, 2, 1, CURVE_TAG)
    asm.const64(3, TAG_CURVE)
    jmp(JNE, 2, 3, "err.1")
    emit_eq32(asm, ACC0_OWNER, C_PROG_ID, "err.1")
    emit_eq32(asm, ACC1_KEY, CURVE_FEE_WALLET, "err.6017")
    emit_eq32(asm, C_ACC2_KEY, CURVE_PROTOCOL, "err.6018")

    # Update fee_wallet and protocol lamports speculatively (Solana reverts writes on error),
    # freeing r2 to accumulate total_due = creator_due + protocol_due in place with ZERO mov64!
    op(LDX, 2, 1, CURVE_CREATOR_FEES)
    op(LDX, 5, 1, ACC1_LAMPORTS)
    op(ADD, 5, 2)
    jmp(JLT, 5, 2, "claim.cold_fw")
    op(STX, 1, 5, ACC1_LAMPORTS)

    op(LDX, 3, 1, CURVE_PROTOCOL_FEES)
    op(LDX, 5, 1, C_ACC2_LAMPORTS)
    op(ADD, 5, 3)
    jmp(JLT, 5, 3, "claim.cold_pr")
    op(STX, 1, 5, C_ACC2_LAMPORTS)

    op(ADD, 2, 3)  # r2 = total_due (jle merges overflow & zero check!)
    jmp(JLE, 2, 3, "claim.cold_sum")
    asm.label("claim.sum_ok")
    op(ST, 1, 0, CURVE_CREATOR_FEES, 0)
    op(ST, 1, 0, CURVE_PROTOCOL_FEES, 0)

    # Since fee_wallet and protocol additions did not overflow, any funds failure is ERR_FUNDS (4)
    op(LDX, 5, 1, ACC0_LAMPORTS)
    jmp(JLT, 5, 2, "err.4")
    op(SUB, 5, 2)
    jmp(JLTI, 5, 0, "err.4", RESERVE)
    op(STX, 1, 5, ACC0_LAMPORTS)
    op(EXIT)  # r0 is still 0

    # =========================================================================
    # 5. GRADUATION FAST PATHS (23 CU on buy.wide -> 152 CU worst case!)
    # =========================================================================
    asm.label("buy.owed_grad_check")
    emit_buy_grad_owed_updates(asm)
    asm.const64(3, SMALL - VIRTUAL_SOL)
    jmp(JGE, 4, 3, "buy.grad_slow")
    asm.ja("buy.grad_fast")

    asm.label("buy.owed_grad_fast")
    emit_buy_grad_owed_updates(asm)

    asm.label("buy.grad_fast")
    # r4 = new_sol (< 2^37 - VS), r2 = new_coins (< 2^50 - VT), r0 == 0
    asm.const64(3, MIGRATION_FEE)
    jmp(JLT, 4, 3, "err.6010")
    asm.const64(8, VIRTUAL_SOL)
    op(ADD, 8, 4)  # c = VS + new_sol (< 2^37)
    op(SUB, 4, 3)  # a = new_sol - MIGRATION_FEE (< c), in place!
    jmp(JLTI, 4, 0, "err.6010", LEAST_LIQUIDITY)
    asm.const64(7, VIRTUAL_TOKENS)
    op(ADD, 7, 2)  # b = VT + new_coins (< 2^50)
    cores.append(emit_short_muldiv(asm, wide=False, ra=4, rb=7, rc=8, rx=3, rz=5))
    jmp(JEQI, 4, 0, "err.6010", 0)
    jmp(JGT, 4, 2, "err.6010")
    op(ST, 1, 0, CURVE_STAGE, 1)
    op(EXIT)  # r0 is still 0

    # =========================================================================
    # 6. COLD PATHS (exact 100% equivalence on every edge case)
    # =========================================================================
    # --- Header flag slow checks ---
    asm.label("acc0.flags_slow")
    op(LDXB, 3, 1, ACC0)
    jmp(JNEI, 3, 0, "err.3", 255)
    op(LDXB, 3, 1, ACC0 + 2)
    jmp(JEQI, 3, 0, "acc0.flags_ok", 1)
    asm.ja("slow.match_then_err_acct")

    asm.label("acc1.flags_slow")
    op(LDXB, 3, 1, ACC1)
    jmp(JNEI, 3, 0, "err.3", 255)
    op(LDXB, 3, 1, ACC1 + 2)
    jmp(JEQI, 3, 0, "acc1.flags_ok", 1)
    asm.ja("slow.match_then_err_acct")

    asm.label("claim.acc2_slow")
    op(LDXB, 3, 1, C_ACC2)
    jmp(JNEI, 3, 0, "err.3", 255)
    op(LDXB, 3, 1, C_ACC2 + 2)
    jmp(JEQI, 3, 0, "claim.acc2_ok", 1)
    op(LDX, 2, 1, C_ACC2_DATA_LEN)
    jmp(JNEI, 2, 0, "err.3", 0)
    op(LDX, 2, 1, C_IX_LEN)
    jmp(JNEI, 2, 0, "err.3", 8)
    op(LDX, 2, 1, C_IX_TAG)
    asm.const64(3, TAG_CLAIM)
    jmp(JEQ, 2, 3, "err.1")
    asm.ja("err.3")

    asm.label("acc2.flags_slow")
    op(LDXB, 3, 1, T_ACC2)
    jmp(JNEI, 3, 0, "err.3", 255)
    op(LDX, 2, 1, T_ACC2_DATA_LEN)
    jmp(JNEI, 2, 0, "err.3", 0)
    op(LDX, 2, 1, T_IX_LEN)
    jmp(JNEI, 2, 0, "err.3", 24)
    op(LDX, 2, 1, T_IX_TAG)
    asm.const64(3, TAG_BUY)
    jmp(JNE, 2, 3, "acc2.flags_slow_sell")
    op(LDXB, 3, 1, T_ACC2 + 1)
    jmp(JNEI, 3, 0, "err.1", 1)
    asm.ja("buy.body")

    asm.label("acc2.flags_slow_sell")
    asm.const64(3, TAG_SELL)
    jmp(JNE, 2, 3, "err.3")
    op(LDXB, 3, 1, T_ACC2 + 1)
    jmp(JNEI, 3, 0, "err.1", 1)
    op(LDXB, 3, 1, T_ACC2 + 2)
    jmp(JNEI, 3, 0, "err.1", 1)
    asm.ja("sell.body")

    asm.label("slow.match_then_err_acct")
    # Already know n_accounts == 3 and acc0.dup == 255; writable failed on acc0 or acc1.
    op(LDX, 2, 1, ACC0_DATA_LEN)
    jmp(JNEI, 2, 0, "err.3", CURVE_SIZE)
    op(LDXB, 2, 1, ACC1)
    jmp(JNEI, 2, 0, "err.3", 255)
    op(LDX, 2, 1, ACC1_DATA_LEN)
    jmp(JNEI, 2, 0, "slow.match_claim", POSITION_SIZE)
    op(LDXB, 2, 1, T_ACC2)
    jmp(JNEI, 2, 0, "err.3", 255)
    op(LDX, 2, 1, T_ACC2_DATA_LEN)
    jmp(JNEI, 2, 0, "err.3", 0)
    op(LDX, 2, 1, T_IX_LEN)
    jmp(JNEI, 2, 0, "err.3", 24)
    op(LDX, 2, 1, T_IX_TAG)
    asm.const64(3, TAG_BUY)
    jmp(JEQ, 2, 3, "err.1")
    asm.const64(3, TAG_SELL)
    jmp(JEQ, 2, 3, "err.1")
    asm.ja("err.3")

    asm.label("slow.match_claim")
    jmp(JNEI, 2, 0, "err.3", 0)
    op(LDXB, 2, 1, C_ACC2)
    jmp(JNEI, 2, 0, "err.3", 255)
    op(LDX, 2, 1, C_ACC2_DATA_LEN)
    jmp(JNEI, 2, 0, "err.3", 0)
    op(LDX, 2, 1, C_IX_LEN)
    jmp(JNEI, 2, 0, "err.3", 8)
    op(LDX, 2, 1, C_IX_TAG)
    asm.const64(3, TAG_CLAIM)
    jmp(JEQ, 2, 3, "err.1")
    asm.ja("err.3")

    # --- Claim cold edge disambiguators ---
    asm.label("claim.cold_sum")
    jmp(JLT, 2, 3, "err.2")         # creator_due + protocol_due overflowed
    jmp(JEQI, 2, 0, "err.6019", 0)  # both zero
    asm.ja("claim.sum_ok")          # creator_due == 0 && protocol_due > 0

    asm.label("claim.cold_fw")
    # fee_wallet.lamports + creator_due overflowed (so creator_due > 0).
    # Precedence: creator_due + protocol_due overflow -> 2; curve.avail < creator_due -> 4; else 2.
    op(LDX, 3, 1, CURVE_PROTOCOL_FEES)
    op(MOV, 4, 2)
    op(ADD, 4, 3)
    jmp(JLT, 4, 3, "err.2")
    op(LDX, 5, 1, ACC0_LAMPORTS)
    jmp(JLT, 5, 2, "err.4")
    op(SUB, 5, 2)
    jmp(JLTI, 5, 0, "err.4", RESERVE)
    asm.ja("err.2")

    asm.label("claim.cold_pr")
    # protocol.lamports + protocol_due overflowed (so protocol_due > 0), and fee_wallet did NOT overflow.
    # Precedence: creator_due + protocol_due overflow -> 2; curve.avail < total_due -> 4; else 2.
    op(ADD, 2, 3)
    jmp(JLT, 2, 3, "err.2")
    op(LDX, 5, 1, ACC0_LAMPORTS)
    jmp(JLT, 5, 2, "err.4")
    op(SUB, 5, 2)
    jmp(JLTI, 5, 0, "err.4", RESERVE)
    asm.ja("err.2")

    # --- Buy cold owed disambiguator ---
    asm.label("buy.cold_owed")
    # new_sol + fee + RESERVE + cf + pf overflowed u64.
    # Check whether owed = new_sol + fee + cf + pf itself overflows (ERR_ARITHMETIC) or fits (then available < owed -> 6009).
    op(LDX, 6, 1, CURVE_SOL)  # new_sol (already stored)
    op(ADD, 6, 7)             # new_sol + fee (proved no overflow)
    op(ADD, 6, 5)             # + cf
    jmp(JLT, 6, 5, "err.2")
    op(LDX, 9, 1, CURVE_PROTOCOL_FEES)
    op(ADD, 6, 9)             # + pf
    jmp(JLT, 6, 9, "err.2")
    asm.ja("err.6009")

    # --- Slow general 128-bit buy ---
    asm.label("buy.slow")
    op(LDX, 6, 1, T_ARG0)          # paid
    op(MOV, 2, 6); op(DIVI, 2, i=100)
    op(SUB, 6, 2)                  # r6 = net
    op(LDX, 7, 1, CURVE_COINS)
    asm.const64(3, VIRTUAL_TOKENS)
    op(ADD, 7, 3)
    jmp(JLT, 7, 3, "err.2")        # r7 = VT + coins
    op(LDX, 8, 1, CURVE_SOL)
    asm.const64(3, VIRTUAL_SOL)
    op(ADD, 8, 3)
    jmp(JLT, 8, 3, "err.2")        # VS + sol
    op(ADD, 8, 6)
    jmp(JLT, 8, 6, "err.2")        # r8 = VS + sol + net
    asm.call_fn("divide")
    jmp(JNEI, 5, 0, "err.2", 0)
    op(MOV, 8, 0)                  # r8 = out
    jmp(JEQI, 8, 0, "err.6008", 0)
    op(LDX, 3, 1, T_ARG1)
    jmp(JLT, 8, 3, "err.6008")
    op(LDX, 2, 1, CURVE_COINS)
    jmp(JGE, 8, 2, "err.6008")
    # owed = sol + cf + pf + paid
    op(LDX, 4, 1, CURVE_SOL)
    op(MOV, 6, 4)
    op(LDX, 5, 1, CURVE_CREATOR_FEES)
    op(ADD, 6, 5); jmp(JLT, 6, 5, "err.2")
    op(LDX, 9, 1, CURVE_PROTOCOL_FEES)
    op(ADD, 6, 9); jmp(JLT, 6, 9, "err.2")
    op(LDX, 7, 1, T_ARG0)          # paid
    op(ADD, 6, 7); jmp(JLT, 6, 7, "err.2")
    op(LDX, 3, 1, ACC0_LAMPORTS)
    jmp(JLTI, 3, 0, "err.6009", RESERVE)
    op(ADDI, 3, i=-RESERVE)
    jmp(JLT, 3, 6, "err.6009")
    # Updates
    op(MOV, 3, 7); op(DIVI, 3, i=100)  # r3 = fee
    op(SUB, 7, 3)                      # r7 = net
    op(ADD, 4, 7); jmp(JLT, 4, 7, "err.2")
    op(STX, 1, 4, CURVE_SOL)
    op(SUB, 2, 8)
    op(STX, 1, 2, CURVE_COINS)
    op(MOV, 6, 3); op(RSHI, 6, i=1)    # creator_part
    op(ADD, 5, 6); jmp(JLT, 5, 6, "err.2")
    op(STX, 1, 5, CURVE_CREATOR_FEES)
    op(SUB, 3, 6)                      # protocol_part
    op(ADD, 9, 3); jmp(JLT, 9, 3, "err.2")
    op(STX, 1, 9, CURVE_PROTOCOL_FEES)
    op(LDX, 3, 1, POS_COINS)
    op(ADD, 3, 8); jmp(JLT, 3, 8, "err.2")
    op(STX, 1, 3, POS_COINS)
    op(LDX, 3, 1, CURVE_TARGET)
    jmp(JGE, 4, 3, "buy.grad_slow")
    op(MOVI, 0, i=0)
    op(EXIT)

    # --- Slow general 128-bit graduation ---
    asm.label("buy.grad_slow")
    # new_sol is stored at CURVE_SOL, new_coins at CURVE_COINS
    op(LDX, 4, 1, CURVE_SOL)
    asm.const64(3, MIGRATION_FEE + LEAST_LIQUIDITY)
    jmp(JLT, 4, 3, "err.6010")
    asm.const64(3, MIGRATION_FEE)
    op(MOV, 6, 4); op(SUB, 6, 3)       # r6 = new_sol - MIGRATION_FEE
    op(LDX, 7, 1, CURVE_COINS)
    asm.const64(3, VIRTUAL_TOKENS)
    op(ADD, 7, 3); jmp(JLT, 7, 3, "err.2")  # r7 = VT + new_coins
    asm.const64(8, VIRTUAL_SOL)
    op(ADD, 8, 4); jmp(JLT, 8, 4, "err.2")  # r8 = VS + new_sol
    asm.call_fn("divide")
    jmp(JNEI, 5, 0, "err.2", 0)
    jmp(JEQI, 0, 0, "err.6010", 0)
    op(LDX, 2, 1, CURVE_COINS)
    jmp(JGT, 0, 2, "err.6010")
    op(ST, 1, 0, CURVE_STAGE, 1)
    op(MOVI, 0, i=0)
    op(EXIT)

    # --- Slow general 128-bit sell ---
    asm.label("sell.slow")
    op(LDX, 6, 1, CURVE_SOL)
    asm.const64(3, VIRTUAL_SOL)
    op(ADD, 6, 3); jmp(JLT, 6, 3, "err.2")  # r6 = VS + sol
    op(LDX, 7, 1, T_ARG0)                    # r7 = amount
    op(LDX, 8, 1, CURVE_COINS)
    asm.const64(3, VIRTUAL_TOKENS)
    op(ADD, 8, 3); jmp(JLT, 8, 3, "err.2")  # VT + coins
    op(ADD, 8, 7); jmp(JLT, 8, 7, "err.2")  # r8 = VT + coins + amount
    asm.call_fn("divide")
    jmp(JNEI, 5, 0, "err.2", 0)
    op(MOV, 3, 0)                            # r3 = gross
    op(LDX, 2, 1, CURVE_SOL)
    jmp(JGT, 3, 2, "err.6014")
    op(LDX, 4, 1, CURVE_COINS)
    asm.const64(5, TOTAL_SUPPLY)
    jmp(JGT, 4, 5, "err.2")                  # checked TOTAL_SUPPLY - coins
    op(SUB, 5, 4)
    op(LDX, 6, 1, T_ARG0)
    jmp(JGT, 6, 5, "err.6015")
    # fee = gross / 100, pays = gross - fee
    op(MOV, 5, 3); op(DIVI, 5, i=100)
    op(SUB, 3, 5)                            # r3 = pays
    jmp(JEQI, 3, 0, "err.6016", 0)
    op(LDX, 8, 1, T_ARG1)
    jmp(JLT, 3, 8, "err.6016")
    # pos.coins -= amount
    op(LDX, 8, 1, POS_COINS)
    jmp(JLT, 8, 6, "err.2")
    op(SUB, 8, 6)
    op(STX, 1, 8, POS_COINS)
    # curve.sol -= gross; curve.coins += amount (gross = pays + fee = r3 + r5)
    op(MOV, 8, 3); op(ADD, 8, 5)
    op(SUB, 2, 8)
    op(STX, 1, 2, CURVE_SOL)
    op(ADD, 4, 6); jmp(JLT, 4, 6, "err.2")
    op(STX, 1, 4, CURVE_COINS)
    # creator_fees, protocol_fees
    op(LDX, 2, 1, CURVE_CREATOR_FEES)
    op(MOV, 4, 5); op(RSHI, 4, i=1)
    op(ADD, 2, 4); jmp(JLT, 2, 4, "err.2")
    op(STX, 1, 2, CURVE_CREATOR_FEES)
    op(LDX, 2, 1, CURVE_PROTOCOL_FEES)
    op(SUB, 5, 4)
    op(ADD, 2, 5); jmp(JLT, 2, 5, "err.2")
    op(STX, 1, 2, CURVE_PROTOCOL_FEES)
    # send pays from curve to seller
    op(LDX, 2, 1, ACC0_LAMPORTS)
    jmp(JLT, 2, 3, "err.4")
    op(SUB, 2, 3)
    jmp(JLTI, 2, 0, "err.4", RESERVE)
    op(STX, 1, 2, ACC0_LAMPORTS)
    op(LDX, 2, 1, T_ACC2_LAMPORTS)
    op(ADD, 2, 3); jmp(JLT, 2, 3, "err.2")
    op(STX, 1, 2, T_ACC2_LAMPORTS)
    op(MOVI, 0, i=0)
    op(EXIT)

    # =========================================================================
    # 7. ERROR SINKS & SHARED 128-BIT DIVIDER
    # =========================================================================
    for code in (
        ERR_ACCOUNT, ERR_ARITHMETIC, ERR_NO_MATCH, ERR_FUNDS,
        ERR_BUY_STAGE, ERR_BUY_CURVE, ERR_BUY_OWNER, ERR_BUY_OUT, ERR_BUY_FUNDS, ERR_BUY_GRAD,
        ERR_SELL_STAGE, ERR_SELL_CURVE, ERR_SELL_OWNER, ERR_SELL_GROSS, ERR_SELL_SUPPLY, ERR_SELL_PAYS,
        ERR_CLAIM_FEE_WALLET, ERR_CLAIM_PROTOCOL, ERR_CLAIM_EMPTY,
    ):
        asm.label(f"err.{code}")
        op(MOVI, 0, i=code)
        op(EXIT)

    divider = emit_divide_routine(asm)
    elf_bytes = pack_sbpf_v3_elf(asm.emit_bytes())
    return elf_bytes, cores, divider, dict(asm.labels)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parent / "launchpad_sbpf.so")
    ap.add_argument("--hints", type=Path, help="Optional path to write proof-hint PCs as JSON")
    args = ap.parse_args()
    elf_bytes, cores, divider, _ = build_program()
    args.out.write_bytes(elf_bytes)
    sha = hashlib.sha256(elf_bytes).hexdigest()
    print(f"wrote {args.out} ({len(elf_bytes)} bytes, sha256={sha})")
    if args.hints:
        args.hints.write_text(
            json.dumps(
                {
                    "elf_sha256": sha,
                    "elf_bytes": len(elf_bytes),
                    "cores": [c.__dict__ for c in cores],
                    "divider": divider.__dict__,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
