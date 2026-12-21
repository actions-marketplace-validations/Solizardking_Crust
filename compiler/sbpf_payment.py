"""Fixed LiteSVM payment profile. The Crust literal selects the PDA namespace."""
from .sbpf_pda_cpi import _elf, FIND_PDA, INVOKE_SIGNED

TOKEN = b"T" * 32

from . import ast_nodes as A
from .errors import CompileError
from .parser import parse_source
from .typecheck import check_module


def compile_payment(source):
    module = parse_source(source)
    check_module(module)
    fn = module.items[0] if len(module.items) == 1 else None
    if not (isinstance(fn, A.FnDecl) and fn.name == "payout_seed" and not fn.params
            and fn.ret_type == "str" and not fn.body.stmts
            and isinstance(fn.body.tail, A.StrLit)):
        raise CompileError("sbpf-payment requires one payout_seed() -> str literal")
    seed = fn.body.tail.value.encode("utf-8")
    if not 1 <= len(seed) <= 32:
        raise CompileError("PDA seed must be 1–32 UTF-8 bytes")
    return _caller(seed)


def _caller(seed):
    rows, bad = [], []
    def op(c, d=0, s=0, off=0, imm=0):
        if imm >= 1 << 31:
            imm -= 1 << 32
        rows.append((c, d, s, off, imm))
    def need(c, d, s=0, imm=0):
        bad.append(len(rows))
        op(c, d, s, imm=imm)
    def get(d, s, off, byte=False):
        op(0x71 if byte else 0x79, d, s, off)
    def put(off, src):
        op(0x7b, 10, src, off)
    def val(off, n, byte=False):
        op(0x72 if byte else 0x7a, 10, off=off, imm=n)
    def ptr(d, s, offset):
        op(0xbf, d, s)
        if offset:
            op(0x07, d, imm=offset)

    def equal(a, x, b, y):
        for i in range(0, 32, 8):
            get(2, a, x+i)
            get(3, b, y+i)
            need(0x5d, 2, 3)

    # Validate each aligned record before advancing. Reject duplicate markers.
    # r6 = input, r8 = executable account, r7 = instruction length field.
    src, dst, state, controller, token = 8, 10440, 20872, 31336, 41672
    ptr(6, 1, 0)
    get(2, 6, 0)
    need(0x55, 2, imm=5)
    ptr(8, 6, token)
    for base, off, signer, writable, executable, size in (
        (6, src, 0, 1, 0, 96), (6, dst, 0, 1, 0, 96),
        (6, state, 0, 1, 0, 128), (6, controller, 1, 0, 0, 0),
        (8, 0, 0, 0, 1, None),
    ):
        for i, flag in enumerate((255, signer, writable, executable)):
            get(2, base, off+i, True)
            need(0x55, 2, imm=flag)
        if size is not None:
            get(2, base, off+80)
            need(0x55, 2, imm=size)
    for i in range(0, 32, 4):
        op(0x61, 2, 8, 8+i)
        need(0x55, 2, imm=int.from_bytes(TOKEN[i:i+4], "little"))
    get(7, 8, 80)
    need(0x25, 7, imm=10485760)
    op(0x07, 7, imm=7)
    op(0x57, 7, imm=-8)
    op(0x07, 7, imm=10336)
    op(0x0f, 7, 8)
    get(2, 7, 0)
    need(0x55, 2, imm=24)
    data = state + 88
    equal(6, state+40, 7, 32)
    equal(6, data, 6, controller+8)
    equal(6, data+32, 6, dst+8)
    equal(6, src+40, 8, 8)
    equal(6, dst+40, 8, 8)
    equal(6, data+80, 6, src+96)  # mint
    equal(6, dst+8, 6, dst+128)  # beneficiary controls the receiving cell
    get(2, 6, data+112)
    get(3, 7, 24)
    need(0x5d, 2, 3)  # authorized epoch
    get(2, 6, data+120)
    need(0x55, 2, imm=1)  # state version

    # Find the canonical source PDA for this state account.
    for i, b in enumerate(seed):
        val(-32+i, b, True)
    val(-40, 0)
    for off, base, delta, length in ((-120, 10, -32, len(seed)),
                                      (-104, 6, state+8, 32), (-88, 10, -40, 1)):
        ptr(1, base, delta)
        put(off, 1)
        val(off+8, length)
    ptr(1, 10, -120)
    op(0xb7, 2, imm=2)
    ptr(3, 7, 32)
    ptr(4, 10, -72)
    ptr(5, 10, -40)
    op(0x85, imm=FIND_PDA)
    need(0x55, 0)
    equal(6, src+8, 10, -72)
    ptr(1, 10, -120)
    put(-136, 1)
    val(-128, 3)

    # Stage both writes before CPI. A child error must abort the transaction.
    get(2, 7, 8)
    need(0x15, 2)
    get(3, 6, data+64)
    need(0x2d, 2, 3)
    op(0x1f, 3, 2)
    get(4, 7, 16)
    get(5, 6, data+72)
    need(0x5d, 4, 5)
    op(0x07, 4, imm=1)
    need(0x15, 4)
    op(0x7b, 6, 3, data+64)
    op(0x7b, 6, 4, data+72)

    # SolAccountMeta and SolAccountInfo arrays. Only inner source signs.
    for i, off in enumerate((src, dst)):
        meta, info = -168 + 16*i, -280 + 56*i
        ptr(1, 6, off+8)
        put(meta, 1)
        val(meta+8, 257 if i == 0 else 1)
        put(info, 1)
        for field, delta in ((8, 72), (24, 88), (32, 40)):
            ptr(1, 6, off+delta)
            put(info+field, 1)
        val(info+16, 96)
        get(1, 6, off+10328+96)
        put(info+40, 1)
        val(info+48, 256)
    # SolInstruction forwards the exact CTC1 transfer bytes.
    ptr(1, 8, 8)
    put(-320, 1)
    ptr(1, 10, -168)
    put(-312, 1)
    val(-304, 2)
    ptr(1, 7, 8)
    put(-296, 1)
    val(-288, 24)
    ptr(1, 10, -320)
    ptr(2, 10, -280)
    op(0xb7, 3, imm=2)
    ptr(4, 10, -136)
    op(0xb7, 5, imm=1)
    op(0x85, imm=INVOKE_SIGNED)
    op(0x95)
    end = len(rows)
    op(0xb7, 0, imm=1)
    op(0x95)
    for k in bad:
        c, d, s, _, n = rows[k]
        rows[k] = c, d, s, end-k-1, n
    return _elf(rows)
