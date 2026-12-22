"""Schedule B fee kernel with a fixed Anchor ABI adapter.

Lowers ``native/examples/schedule_b.crust``:

    total    = floor(G * 100 / 10000)  # pragma: allowlist secret
    creator  = floor(G * 50 / 10000)  # pragma: allowlist secret
    protocol = total - creator

The image speaks Anchor discriminators so exported IDL and generated
clients stay valid. Local fixture only.
"""
from __future__ import annotations

from . import ast_nodes as A
from .errors import CompileError
from .parser import parse_source
from .typecheck import check_module
from .sbpf_finance_amm import CallAsm, JEQ
from .sbpf_finance_wide import (
    LDX, LDXB, STX, SUB, MOV, MOVI, EXIT, JA, JNEI, JNE, JGT, elf, emit_muldiv,
)
from native.schedule_b_reference import (
    ACCOUNT_LEN,
    CREATOR_BPS,
    ERR_ARITHMETIC,
    ERR_SHAPE,
    ERR_UNKNOWN,
    FEE_DENOM,
    FEE_QUOTE_HEADER,
    IX_LEN,
    QUOTE_FEES,
    TOTAL_BPS,
)

LDDW = 0x18
OUT = 96
# 32-byte account: data at 96, then 10240 padding, rent epoch, ix len.
IX = 96 + ACCOUNT_LEN + 10240 + 8  # 10376
TAG = IX + 8
GROSS = IX + 16
PROG_ID = IX + 24
DISC, TOTAL, CREATOR, PROTOCOL = OUT, OUT + 8, OUT + 16, OUT + 24


def _signed32(value: int) -> int:
    value &= 0xFFFFFFFF
    return value - (1 << 32) if value >= (1 << 31) else value


def _load64(asm, reg, value):
    value &= (1 << 64) - 1
    if value <= 0x7FFFFFFF:
        asm.op(MOVI, reg, i=value)
        return
    asm.op(LDDW, reg, i=_signed32(value))
    asm.op(0, i=_signed32(value >> 32))


def _expect_kernel(fn, name, body_check):
    if fn is None or [t for _, t in fn.params] != ["u64"] or fn.ret_type != "u64":
        raise CompileError(f"schedule B expects {name}(g: u64) -> u64")
    if fn.body.stmts:
        raise CompileError(f"schedule B kernel {name} must be a single tail expression")
    body_check(fn.body.tail, fn.params[0][0])


def _is_param(node, param):
    return isinstance(node, A.Ident) and node.name == param


def _is_muldiv(node, param, bps):
    return (
        isinstance(node, A.Call)
        and node.name == "muldiv"
        and len(node.args) == 3
        and _is_param(node.args[0], param)
        and isinstance(node.args[1], A.IntLit) and node.args[1].value == bps
        and isinstance(node.args[2], A.IntLit) and node.args[2].value == FEE_DENOM
    )


def compile_schedule_b(source: str) -> bytes:
    module = parse_source(source)
    check_module(module)
    functions = {it.name: it for it in module.items if isinstance(it, A.FnDecl)}
    if set(functions) != {"total", "creator", "protocol"}:
        raise CompileError("schedule B expects kernels total, creator, and protocol")

    def total_body(node, param):
        if not _is_muldiv(node, param, TOTAL_BPS):
            raise CompileError("total must be muldiv(g, 100, 10000)")  # pragma: allowlist secret

    def creator_body(node, param):
        if not _is_muldiv(node, param, CREATOR_BPS):
            raise CompileError("creator must be muldiv(g, 50, 10000)")  # pragma: allowlist secret

    def protocol_body(node, param):
        if not (isinstance(node, A.BinOp) and node.op == "-"
                and isinstance(node.left, A.Call) and node.left.name == "total"
                and isinstance(node.right, A.Call) and node.right.name == "creator"
                and len(node.left.args) == len(node.right.args) == 1
                and _is_param(node.left.args[0], param) and _is_param(node.right.args[0], param)):
            raise CompileError("protocol must be total(g) - creator(g)")

    _expect_kernel(functions.get("total"), "total", total_body)
    _expect_kernel(functions.get("creator"), "creator", creator_body)
    _expect_kernel(functions.get("protocol"), "protocol", protocol_body)

    asm = CallAsm()
    op, jmp = asm.op, asm.jmp
    op(LDX, 2, 1, 0); jmp(JNEI, 2, 0, "reject_shape", 1)
    op(LDXB, 2, 1, 10); jmp(JNEI, 2, 0, "reject_shape", 1)
    op(LDX, 2, 1, 88); jmp(JNEI, 2, 0, "reject_shape", ACCOUNT_LEN)
    op(LDX, 2, 1, IX); jmp(JNEI, 2, 0, "reject_shape", IX_LEN)
    for j in range(0, 32, 8):
        op(LDX, 2, 1, 48 + j); op(LDX, 3, 1, PROG_ID + j)
        jmp(JNE, 2, 3, "reject_shape")

    op(LDX, 2, 1, TAG)
    _load64(asm, 3, QUOTE_FEES)
    jmp(JEQ, 2, 3, "quote")
    asm.jmp(JA, 0, 0, "reject_unknown")

    asm.label("quote")
    op(LDX, 6, 1, GROSS)
    op(STX, 10, 6, -8)                 # save G; muldiv clobbers r6-r8
    op(MOVI, 7, i=TOTAL_BPS)
    op(MOVI, 8, i=FEE_DENOM)
    asm.call("md")
    jmp(JNEI, 5, 0, "reject_arith", 0)
    op(STX, 10, 0, -16)                # total
    op(LDX, 6, 10, -8)
    op(MOVI, 7, i=CREATOR_BPS)
    op(MOVI, 8, i=FEE_DENOM)
    asm.call("md")
    jmp(JNEI, 5, 0, "reject_arith", 0)
    op(MOV, 7, 0)                      # creator
    op(LDX, 6, 10, -16)                # total
    jmp(JGT, 7, 6, "reject_arith")     # creator > total
    op(MOV, 8, 6)
    op(SUB, 8, 7)                      # protocol
    _load64(asm, 2, FEE_QUOTE_HEADER)
    op(STX, 1, 2, DISC)
    op(STX, 1, 6, TOTAL)
    op(STX, 1, 7, CREATOR)
    op(STX, 1, 8, PROTOCOL)
    op(MOVI, 0, i=0)
    op(EXIT)

    asm.label("reject_shape"); op(MOVI, 0, i=ERR_SHAPE); op(EXIT)
    asm.label("reject_unknown"); op(MOVI, 0, i=ERR_UNKNOWN); op(EXIT)
    asm.label("reject_arith"); op(MOVI, 0, i=ERR_ARITHMETIC); op(EXIT)

    asm.label("md")
    emit_muldiv(asm, "md.fail", short=True, nonzero=True)
    op(MOV, 0, 6); op(MOVI, 5, i=0); op(EXIT)
    asm.label("md.fail"); op(MOVI, 5, i=1); op(EXIT)
    return elf(asm.code())
