"""Experimental native PDA-signed CPI probe. No custody or state mutation."""
import struct

from . import ast_nodes as A
from .errors import CompileError
from .parser import parse_source
from .typecheck import check_module

# Fixed test helper. Its public address is not a deployment recommendation.
CALLEE = b"C" * 32
FIND_PDA = 1213221432
INVOKE_SIGNED = 2720767109


def _elf(rows):
    code = b"".join(struct.pack("<BBhi", op, dst | src << 4, off, imm)
                    for op, dst, src, off, imm in rows)
    base = 1 << 32
    return (struct.pack("<16sHHIQQQIHHHHHH", b"\x7fELF\x02\x01\x01", 3, 247,
                        1, base, 64, 0, 3, 64, 56, 1, 0, 0, 0)
            + struct.pack("<IIQQQQQQ", 1, 1, 120, base, base, len(code), len(code), 8)
            + code)


def compile_probe_callee():
    # One readonly, zero-data signing account. On success make no changes.
    return _elf([
        (0x79, 2, 1, 0, 0), (0x55, 2, 0, 6, 1),
        (0x71, 2, 1, 8, 0), (0x55, 2, 0, 4, 255),
        (0x71, 2, 1, 9, 0), (0x55, 2, 0, 2, 1),
        (0xb7, 0, 0, 0, 0), (0x95, 0, 0, 0, 0),
        (0xb7, 0, 0, 0, 1), (0x95, 0, 0, 0, 0),
    ])


def compile_pda_cpi(source):
    module = parse_source(source)
    check_module(module)
    fn = module.items[0] if len(module.items) == 1 else None
    if not (isinstance(fn, A.FnDecl) and fn.name == "pda_seed" and not fn.params
            and fn.ret_type == "str" and not fn.body.stmts
            and isinstance(fn.body.tail, A.StrLit)):
        raise CompileError("sbpf-pda-cpi requires one pda_seed() -> str literal")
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

    # Fixed caller ABI: [readonly zero-data PDA, readonly executable helper].
    # The helper's data needn't be inspected. Decode its key at the offset
    # implied by the checked zero-data first account and the aligned ABI.
    op(0xbf, 6, 1)
    get(2, 6, 0)
    need(0x55, 2, imm=2)
    for offset, expected in ((8, 255), (9, 0), (10, 0), (11, 0),
                             (10344, 255), (10345, 0), (10346, 0), (10347, 1)):
        get(2, 6, offset, True)
        need(0x55, 2, imm=expected)
    get(2, 6, 88)
    need(0x55, 2)
    for k in range(0, 32, 4):
        op(0x61, 2, 6, 10352 + k)
        need(0x55, 2, imm=int.from_bytes(CALLEE[k:k+4], "little"))
    # Find the executing program ID in the aligned entry buffer.
    get(7, 6, 10424)
    # Bounded executable-account data; include alignment, growth pad and epoch.
    need(0x25, 7, imm=10485760)
    op(0x07, 7, imm=7)
    op(0x57, 7, imm=-8)
    op(0x07, 7, imm=10344 + 88 + 10240 + 8)
    op(0x0f, 7, 6)
    get(2, 7, 0)
    need(0x55, 2)  # no instruction data
    op(0x07, 7, imm=8)

    # Stack region: literal (-32), bump (-40), derived address (-72),
    # seed descriptors (-104), signer descriptor (-120), CPI meta (-136),
    # account-info (-192), instruction (-232).
    for i, b in enumerate(seed):
        val(-32+i, b, True)
    val(-40, 0)
    for i in range(-72, -40, 8):
        val(i, 0)
    ptr(1, 10, -32)
    put(-104, 1)
    val(-96, len(seed))
    ptr(1, 10, -104)
    op(0xb7, 2, imm=1)
    op(0xbf, 3, 7)
    ptr(4, 10, -72)
    ptr(5, 10, -40)
    op(0x85, imm=FIND_PDA)
    need(0x55, 0)
    for k in range(0, 32, 8):
        get(2, 6, 16+k)
        get(3, 10, -72+k)
        need(0x5d, 2, 3)
    ptr(1, 10, -40)
    put(-88, 1)
    val(-80, 1)
    ptr(1, 10, -104)
    put(-120, 1)
    val(-112, 2)

    ptr(1, 6, 16)
    put(-136, 1)
    val(-128, 0)
    val(-127, 1, True)  # meta signer flag, not outer signer flag
    put(-192, 1)
    ptr(1, 6, 80)
    put(-184, 1)
    val(-176, 0)
    ptr(1, 6, 96)
    put(-168, 1)
    ptr(1, 6, 48)
    put(-160, 1)
    get(1, 6, 10336)
    put(-152, 1)
    val(-144, 0)  # all flags false on the outer account

    ptr(1, 6, 10352)
    put(-232, 1)
    ptr(1, 10, -136)
    put(-224, 1)
    val(-216, 1)
    ptr(1, 10, -40)
    put(-208, 1)
    val(-200, 0)
    ptr(1, 10, -232)
    ptr(2, 10, -192)
    op(0xb7, 3, imm=1)
    ptr(4, 10, -120)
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
