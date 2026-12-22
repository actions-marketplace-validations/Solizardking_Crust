"""Exact wide unsigned arithmetic for native Crust finance: Claim (Rootbit opcode 2) and Wallet (1).

``muldiv(a, b, d)`` is floor(a * b / d) over the full 128-bit product.  It
rejects d == 0 and any quotient that does not fit u64; a wide product with a
u64 quotient is accepted.  Two lowerings are emitted:

* ``emit_muldiv``: the general helper.  64x64->128 product from 32-bit limbs,
  a hi == 0 fast path, then a normalized two-digit (base 2^32) long division
  with the standard quotient-digit correction (Knuth D, as in Hacker's
  Delight ``divlu``).  Loop free except for the bounded digit correction,
  which runs at most twice per digit.
* the Claim small-divisor path.  When 0 < a <= d < 2^42 the quotient is exact
  with three u64 divisions:  b = bq*d + br, a = ah*2^21 + al, and
  floor(a*b/d) = a*bq + floor(ah*br/d)*2^21
                 + floor(((ah*br mod d)*2^21 + al*br) / d).
  Every intermediate is below 2^64 under those bounds (see tests).  Claim
  takes this path only after a runtime check, and falls back to the general
  helper otherwise, so behavior is identical for every u64 input.

Only the sBPF v3 subset already used by ``sbpf_finance`` is emitted
(no lddw, no PQR, no ``sub imm``).
"""
import struct
from . import ast_nodes as A
from .parser import parse_source
from .typecheck import check_module
from .errors import CompileError

# Fixed ABI shared with sbpf_finance: one writable, program-owned 48-byte
# output account (data at input+96) and 80-byte instruction data at IX.
IX = 10392
OUT = 96
SMALL_BITS = 42
CHUNK = 21

LDX, LDXB, STX, ST = 0x79, 0x71, 0x7b, 0x7a
ADD, ADDI, SUB, MUL, DIV, MOD = 0x0f, 0x07, 0x1f, 0x2f, 0x3f, 0x9f
OR, AND, ANDI, LSH, LSHI, RSH, RSHI = 0x4f, 0x5f, 0x57, 0x6f, 0x67, 0x7f, 0x77
MOV, MOVI = 0xbf, 0xb7
JA, JEQI, JNEI, JNE, JGT, JGTI, JGE, JLTI = 0x05, 0x15, 0x55, 0x5d, 0x2d, 0x25, 0x3d, 0xa5
JSLTI = 0xc5
EXIT = 0x95


class Asm:
    def __init__(self):
        self.rows, self.labels, self.jumps, self._n = [], {}, [], 0

    def op(self, c, d=0, s=0, o=0, i=0):
        self.rows.append((c, d, s, o, i))

    def fresh(self, stem):
        self._n += 1
        return f"{stem}.{self._n}"

    def label(self, name):
        if name in self.labels:
            raise CompileError(f"duplicate label {name}")
        self.labels[name] = len(self.rows)

    def jmp(self, c, d, s, name, i=0):
        self.jumps.append((len(self.rows), name))
        self.op(c, d, s, 0, i)

    def code(self):
        rows = list(self.rows)
        for k, name in self.jumps:
            c, d, s, _, i = rows[k]
            rows[k] = (c, d, s, self.labels[name] - k - 1, i)
        return b"".join(struct.pack("<BBhi", c, d | s << 4, o, i) for c, d, s, o, i in rows)


def elf(code):
    base = 1 << 32
    return (struct.pack("<16sHHIQQQIHHHHHH", b"\x7fELF\x02\x01\x01", 3, 247, 1, base, 64, 0, 3, 64, 56, 1, 0, 0, 0)
            + struct.pack("<IIQQQQQQ", 1, 1, 120, base, base, len(code), len(code), 8) + code)


def prelude(asm, reject):
    """Same account and instruction-shape guards as sbpf_finance."""
    asm.op(LDX, 2, 1, 0); asm.jmp(JNEI, 2, 0, reject, 1)        # one account
    asm.op(LDXB, 2, 1, 10); asm.jmp(JNEI, 2, 0, reject, 1)      # writable
    asm.op(LDX, 2, 1, 88); asm.jmp(JNEI, 2, 0, reject, 48)      # 48 data bytes
    asm.op(LDX, 2, 1, IX); asm.jmp(JNEI, 2, 0, reject, 80)      # 80 ix bytes
    for j in range(0, 32, 8):                                    # owner == program id
        asm.op(LDX, 2, 1, 48 + j); asm.op(LDX, 3, 1, IX + 88 + j); asm.jmp(JNE, 2, 3, reject)


def _knuth_tail(asm, result, slot=-8):
    """Divide the normalized 128-bit value (hi = r9, lo = r5) by v = r2 with
    hi < v, vn1 = r3, M = 2^32-1 in r4 and vn0 at r10+slot.  Calls
    ``result(reg)`` with the u64 quotient, then jumps past the tail.
    Clobbers r0 and r5-r9."""
    op, jmp, L = asm.op, asm.jmp, asm.fresh
    l1, l2, d2, e2, f1, x1, f2, done = (L(n) for n in ("kn.l1", "kn.l2", "kn.d2", "kn.e2",
                                                       "kn.f1", "kn.x1", "kn.f2", "kn.done"))
    op(MOV, 6, 5); op(RSHI, 6, i=32); op(AND, 5, 4)       # un1 = r6, un0 = r5
    op(MOV, 7, 9); op(DIV, 7, 3); op(MOV, 8, 9); op(MOD, 8, 3)   # q1, rhat
    asm.label(l1)
    jmp(JGT, 7, 4, f1)
    op(MOV, 9, 8); op(LSHI, 9, i=32); op(OR, 9, 6)
    op(LDX, 0, 10, slot); op(MUL, 0, 7); jmp(JGT, 0, 9, f1)
    op(SUB, 9, 0)                                         # un21 (exact mod 2^64)
    asm.label(d2)
    op(LSHI, 7, i=32)
    op(MOV, 6, 9); op(DIV, 6, 3); op(MOV, 8, 9); op(MOD, 8, 3)   # q0, rhat
    asm.label(l2)
    jmp(JGT, 6, 4, f2)
    op(MOV, 9, 8); op(LSHI, 9, i=32); op(OR, 9, 5)
    op(LDX, 0, 10, slot); op(MUL, 0, 6); jmp(JGT, 0, 9, f2)
    asm.label(e2)
    op(ADD, 7, 6); result(7); jmp(JA, 0, 0, done)
    asm.label(f1)                                         # q1 -= 1; rhat += vn1
    op(ADDI, 7, i=-1); op(ADD, 8, 3); jmp(JGT, 8, 4, x1); jmp(JA, 0, 0, l1)
    asm.label(x1)                                         # rhat >= 2^32: q1 is final
    op(MOV, 9, 8); op(LSHI, 9, i=32); op(OR, 9, 6)
    op(LDX, 0, 10, slot); op(MUL, 0, 7); op(SUB, 9, 0); jmp(JA, 0, 0, d2)
    asm.label(f2)
    op(ADDI, 6, i=-1); op(ADD, 8, 3); jmp(JGT, 8, 4, e2); jmp(JA, 0, 0, l2)
    asm.label(done)


def _normalize(asm, also=(), above32=False):
    """Shift r2 (nonzero) left until its top bit is set, shifting each register
    in ``also`` by the same amount.  Needs M = 2^32-1 in r4; clobbers r0.
    ``above32``: the caller already knows r2 >= 2^32."""
    op, jmp = asm.op, asm.jmp
    if not above32:
        skip = asm.fresh("nz.32")
        jmp(JGT, 2, 4, skip)
        for r in (2, *also):
            op(LSHI, r, i=32)
        asm.label(skip)
    for k in (16, 8, 4, 2, 1):
        nxt = asm.fresh("nz")
        op(MOV, 0, 2); op(RSHI, 0, i=64 - k); jmp(JNEI, 0, 0, nxt, 0)
        for r in (2, *also):
            op(LSHI, r, i=k)
        asm.label(nxt)


def emit_knuth_fn(asm, name):
    """The Knuth tail as an sBPF v3 internal function: vn0 arrives in r0 (the
    callee frame has its own stack), the u64 quotient returns in r0.  Other
    inputs as in ``_knuth_tail``; the caller's r6-r9 survive the call."""
    asm.label(name)
    asm.op(STX, 10, 0, -8)
    _knuth_tail(asm, lambda r: asm.op(MOV, 0, r))
    asm.op(EXIT)


def emit_muldiv(asm, reject, slot=-8, knuth=None, short=False, nonzero=False):
    """General helper: r6 = floor(r6 * r7 / r8).  Jumps to ``reject`` if
    r8 == 0 or the quotient exceeds u64.  Clobbers r0 and r2-r9 and the stack
    word at r10+slot; r1 is preserved.  Falls through on success."""
    op, jmp = asm.op, asm.jmp
    done, wide, top = asm.fresh("md.done"), asm.fresh("md.wide"), asm.fresh("md.top")
    if not nonzero:                                       # else the caller guarantees r8 != 0
        jmp(JEQI, 8, 0, reject, 0)
    op(MOVI, 4, i=-1); op(RSHI, 4, i=32)                  # M
    op(MOV, 2, 6); op(AND, 2, 4); op(MOV, 3, 6); op(RSHI, 3, i=32)   # a0, a1
    op(MOV, 0, 7); op(AND, 0, 4); op(MOV, 9, 7); op(RSHI, 9, i=32)   # b0, b1
    op(MOV, 5, 6); op(MUL, 5, 7)                          # lo
    op(MOV, 6, 2); op(MUL, 6, 0); op(RSHI, 6, i=32)       # k = (a0*b0) >> 32
    op(MUL, 0, 3); op(ADD, 0, 6)                          # t = a1*b0 + k
    op(MOV, 6, 0); op(AND, 6, 4); op(RSHI, 0, i=32)       # w1, w2
    op(MUL, 2, 9); op(ADD, 2, 6); op(RSHI, 2, i=32)       # k2
    op(MUL, 9, 3); op(ADD, 9, 0); op(ADD, 9, 2)           # hi
    op(MOV, 2, 8)
    jmp(JNEI, 9, 0, wide, 0)
    op(DIV, 5, 2); op(MOV, 6, 5); jmp(JA, 0, 0, done)
    asm.label(wide)
    jmp(JGE, 9, 2, reject)                                # quotient >= 2^64
    if short:
        # d < 2^32 (and hi < d): two u64 divisions, base 2^32 schoolbook.
        big = asm.fresh("md.big")
        jmp(JGT, 2, 4, big)
        op(LSHI, 9, i=32); op(MOV, 0, 5); op(RSHI, 0, i=32); op(OR, 9, 0)
        op(MOV, 6, 9); op(DIV, 6, 2); op(MOD, 9, 2)       # q1 < 2^32, r < d
        op(LSHI, 9, i=32); op(AND, 5, 4); op(OR, 9, 5); op(DIV, 9, 2)
        op(LSHI, 6, i=32); op(ADD, 6, 9); jmp(JA, 0, 0, done)
        asm.label(big)
        jmp(JSLTI, 2, 0, top, 0)                          # top bit set: already normalized
    op(MOV, 8, 2)                                         # s = clz(d) via the shift
    _normalize(asm, above32=short)
    op(MOV, 7, 2); op(DIV, 7, 8)                          # 2^s = v / d
    op(MUL, 9, 7)                                         # hi << s (no overflow: hi < d)
    # lo >> (64 - s) == (lo >> 1) / 2^(63 - s), which is 0 when s == 0.
    op(MOVI, 6, i=1); op(LSHI, 6, i=63); op(DIV, 6, 7)    # 2^(63-s)
    op(MOV, 0, 5); op(RSHI, 0, i=1); op(DIV, 0, 6); op(OR, 9, 0)
    op(MUL, 5, 7)                                         # lo << s (wrapping)
    asm.label(top)
    op(MOV, 3, 2); op(RSHI, 3, i=32)                      # vn1
    op(MOV, 0, 2); op(AND, 0, 4)                          # vn0
    if knuth:
        knuth(); op(MOV, 6, 0)
    else:
        op(STX, 10, 0, slot)
        _knuth_tail(asm, lambda r: op(MOV, 6, r), slot)
    asm.label(done)


def emit_small_share(asm, x, out):
    """Store floor(a*x/d) at input+out, assuming 0 < a <= d < 2^42 with
    r8 = a, r7 = a >> 21, r6 = a mod 2^21, r2 = d.  Clobbers x, r0, r4, r5."""
    op = asm.op
    op(MOV, 4, x); op(DIV, 4, 2); op(MUL, 4, 8)           # a * (x / d)
    op(MOD, x, 2)                                         # br = x mod d
    op(MOV, 5, 7); op(MUL, 5, x)                          # t = ah * br  (< 2^63)
    op(MOV, 0, 5); op(DIV, 0, 2); op(LSHI, 0, i=CHUNK); op(ADD, 4, 0)
    op(MOD, 5, 2); op(LSHI, 5, i=CHUNK)                   # (t mod d) << 21
    op(MOV, 0, 6); op(MUL, 0, x); op(ADD, 0, 5); op(DIV, 0, 2)
    op(ADD, 4, 0); op(STX, 1, 4, out)


def _claim_wide_share(asm, base, off, out, knuth=None):
    """Store floor(a*x/d) at input+out for x at [base+off], given a <= d.
    v = d << s in r2, vn1 in r3, M in r4, and on the stack: vn0 (-8), the low
    and high limbs of an = a << s (-16, -24) and an (-32).  Because a <= d,
    an fits u64 and an * x is the already-normalized dividend with hi < v, so
    the quotient always fits and no overflow guard is reachable."""
    op, jmp = asm.op, asm.jmp
    wide, done = asm.fresh("cw.wide"), asm.fresh("cw.done")
    op(LDX, 5, base, off); op(AND, 5, 4)                  # x0
    op(LDX, 6, base, off); op(RSHI, 6, i=32)              # x1
    op(LDX, 7, 10, -16); op(MUL, 7, 5); op(RSHI, 7, i=32)            # k
    op(LDX, 8, 10, -24); op(MUL, 8, 5); op(ADD, 8, 7)                # t
    op(MOV, 5, 8); op(AND, 5, 4); op(RSHI, 8, i=32)                  # w1, w2
    op(LDX, 7, 10, -16); op(MUL, 7, 6); op(ADD, 7, 5); op(RSHI, 7, i=32)   # k2
    op(LDX, 9, 10, -24); op(MUL, 9, 6); op(ADD, 9, 8); op(ADD, 9, 7)       # hi
    op(LDX, 5, base, off); op(LDX, 6, 10, -32); op(MUL, 5, 6)        # lo
    jmp(JNEI, 9, 0, wide, 0)
    op(DIV, 5, 2); op(STX, 1, 5, out); jmp(JA, 0, 0, done)
    asm.label(wide)
    if knuth:
        op(LDX, 0, 10, -8); knuth(); op(STX, 1, 0, out)
    else:
        _knuth_tail(asm, lambda r: op(STX, 1, r, out))
    asm.label(done)


def emit_wallet(asm, reject, immediate=False):
    """Wallet (opcode 1).  The cap is muldiv(max(floor, raised), bps, 10000)
    with 1 <= bps <= 10000.  With soft = sq*10000 + sr the quotient is
    sq*bps + floor(sr*bps/10000): sq*bps <= soft and sr*bps < 10^8, so both
    terms and their sum (<= soft) fit u64 and no overflow guard is reachable.
    ``immediate`` divides by the literal 10000 instead of a register."""
    op, jmp = asm.op, asm.jmp
    soft, left, fits = asm.fresh("w.soft"), asm.fresh("w.left"), asm.fresh("w.fits")
    op(LDX, 3, 1, IX + 16); jmp(JLTI, 3, 0, reject, 10000000)
    op(LDX, 4, 1, IX + 32); jmp(JEQI, 4, 0, reject, 0); jmp(JGTI, 4, 0, reject, 10000)
    op(LDX, 5, 1, IX + 24); jmp(JGE, 3, 5, soft); op(MOV, 3, 5)
    asm.label(soft)
    if immediate:
        div, mod = (lambda r: op(0x37, r, i=10000)), (lambda r: op(0x97, r, i=10000))
    else:
        op(MOVI, 6, i=10000)
        div, mod = (lambda r: op(DIV, r, 6)), (lambda r: op(MOD, r, 6))
    op(MOV, 0, 3); div(0); op(MUL, 0, 4)
    mod(3); op(MUL, 3, 4); div(3); op(ADD, 0, 3)      # limit
    op(LDX, 5, 1, IX + 40); op(MOVI, 7, i=0); jmp(JGE, 5, 0, left)
    op(MOV, 7, 0); op(SUB, 7, 5)
    asm.label(left)
    op(LDX, 5, 1, IX + 48); op(MOVI, 8, i=0); jmp(JGT, 5, 7, fits); op(MOVI, 8, i=1)
    asm.label(fits)
    op(ST, 1, 0, OUT, 1); op(STX, 1, 0, OUT + 8); op(STX, 1, 7, OUT + 16); op(STX, 1, 8, OUT + 24)
    op(ST, 1, 0, OUT + 32, 0); op(ST, 1, 0, OUT + 40, 0)
    op(MOVI, 0, i=0); op(EXIT)


def emit_claim(asm, reject, knuth=None):
    """Claim (opcode 2) body, entered after the opcode check."""
    op, jmp = asm.op, asm.jmp
    fin, wide = asm.fresh("claim.finish"), asm.fresh("claim.wide")
    op(LDX, 2, 1, IX + 24); jmp(JEQI, 2, 0, reject, 0)  # raised > 0
    op(LDX, 8, 1, IX + 16); jmp(JGT, 8, 2, reject)       # paid <= raised
    op(LDX, 3, 1, IX + 32); jmp(JGT, 3, 2, reject)       # used <= raised
    op(MOV, 9, 2); op(SUB, 9, 3)                           # raised - used
    op(MOV, 0, 2); op(RSHI, 0, i=SMALL_BITS); jmp(JNEI, 0, 0, wide, 0)
    op(MOV, 7, 8); op(RSHI, 7, i=CHUNK); op(MOV, 6, 8); op(ANDI, 6, i=(1 << CHUNK) - 1)
    op(LDX, 3, 1, IX + 40)
    emit_small_share(asm, 3, OUT + 8)
    emit_small_share(asm, 9, OUT + 16)
    asm.label(fin)
    op(ST, 1, 0, OUT, 1)
    for off in (24, 32, 40):
        op(ST, 1, 0, OUT + off, 0)
    op(MOVI, 0, i=0); op(EXIT)
    asm.label(wide)
    op(STX, 10, 9, -40)
    op(MOVI, 4, i=-1); op(RSHI, 4, i=32)
    _normalize(asm, also=(8,))                             # a <= d, so a << s fits
    op(STX, 10, 8, -32)
    op(MOV, 0, 8); op(AND, 0, 4); op(STX, 10, 0, -16)
    op(RSHI, 8, i=32); op(STX, 10, 8, -24)
    op(MOV, 3, 2); op(RSHI, 3, i=32)
    op(MOV, 0, 2); op(AND, 0, 4); op(STX, 10, 0, -8)
    _claim_wide_share(asm, 1, IX + 40, OUT + 8, knuth)
    _claim_wide_share(asm, 10, -40, OUT + 16, knuth)
    jmp(JA, 0, 0, fin)


def claim_image(wallet=False):
    asm = Asm()
    op, jmp = asm.op, asm.jmp
    prelude(asm, "reject")
    op(LDX, 2, 1, IX + 8); jmp(JNEI, 2, 0, "wallet" if wallet else "reject", 2)
    emit_claim(asm, "reject")
    if wallet:
        asm.label("wallet")
        jmp(JNEI, 2, 0, "reject", 1)
        emit_wallet(asm, "reject")
    asm.label("reject")
    op(MOVI, 0, i=1); op(EXIT)
    return elf(asm.code())


def muldiv_probe_image():
    """Development probe: q = muldiv(ix word 1, ix word 2, ix word 3) at OUT+8."""
    asm = Asm()
    prelude(asm, "reject")
    asm.op(LDX, 6, 1, IX + 16); asm.op(LDX, 7, 1, IX + 24); asm.op(LDX, 8, 1, IX + 32)
    emit_muldiv(asm, "reject")
    asm.op(ST, 1, 0, OUT, 1); asm.op(STX, 1, 6, OUT + 8)
    asm.op(MOVI, 0, i=0); asm.op(EXIT)
    asm.label("reject")
    asm.op(MOVI, 0, i=1); asm.op(EXIT)
    return elf(asm.code())


CLAIM_PROFILE = """
fn claim_ok(paid: u64, raised: u64, used: u64) -> bool {
    raised > 0 && paid <= raised && used <= raised
}

fn claim_tokens(paid: u64, raised: u64, purchased: u64) -> u64 {
    muldiv(paid, purchased, raised)
}

fn claim_refund(paid: u64, raised: u64, used: u64) -> u64 {
    muldiv(paid, raised - used, raised)
}
"""

WALLET_PROFILE = """
fn wallet_ok(floor: u64, bps: u64) -> bool {
    floor >= 10000000 && bps >= 1 && bps <= 10000
}

fn wallet_limit(floor: u64, raised: u64, bps: u64) -> u64 {
    if raised > floor { muldiv(raised, bps, 10000) } else { muldiv(floor, bps, 10000) }
}

fn wallet_left(limit: u64, paid: u64) -> u64 {
    if paid < limit { limit - paid } else { 0 }
}

fn wallet_fits(request: u64, left: u64) -> bool {
    request <= left
}
"""

def _shape(node):
    if isinstance(node, A.Node):
        return type(node).__name__, tuple((k, _shape(v)) for k, v in vars(node).items()
                                          if k not in ("line", "col", "typ"))
    if isinstance(node, (tuple, list)):
        return tuple(map(_shape, node))
    return node


def compile_finance_wide(source):
    module = parse_source(source)
    if any(isinstance(f, A.FnDecl) and f.name == "muldiv" for f in module.items):
        raise CompileError("muldiv is a target intrinsic and cannot be redefined")
    check_module(module)
    declared = {f.name: f for f in module.items if isinstance(f, A.FnDecl)}
    expected = {f.name: f for f in parse_source(CLAIM_PROFILE).items}
    optional = {f.name: f for f in parse_source(WALLET_PROFILE).items}
    extra = set(declared) - set(expected)
    if len(declared) != len(module.items) or set(expected) - set(declared) or extra not in (set(), set(optional)):
        raise CompileError("sbpf-finance-wide requires the Claim profile and supports the whole Wallet profile")
    for name, fn in {**expected, **optional}.items():
        if name in declared and _shape(declared[name]) != _shape(fn):
            raise CompileError(f"sbpf-finance-wide requires the exact {name} source profile")
    return claim_image(wallet=bool(extra))
