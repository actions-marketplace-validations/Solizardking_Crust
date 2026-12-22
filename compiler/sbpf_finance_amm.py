"""Native Crust lowering for Rootbit finance opcodes 3-8 (AMM, pump curve, fee schedule).

Semantics: ``native/finance_amm_reference.py`` (transcribed from the
upstream kernels).  Same fixed ABI as ``sbpf_finance_wide``: one writable,
program-owned 48-byte output account and 80-byte instruction data
(op, then nine u64 words).  Output is [status=1, r1..r5]; every rejection
is error code 1 with the account untouched.

Arithmetic strategy, cheapest exact form first:

* ``x * r / 10^9`` with r < 10^9 (swap fees): split x = xh*10^9 + xl, so
  the product is xh*r + xl*r/10^9 with every term below 2^64.
* ``x * y / 10^18`` with x, y <= 10^18 (the schedule's decay): split both
  at 10^9, giving xh*yh + ((xh*yl + xl*yh) + xl*yl/10^9) / 10^9 exactly.
* anything else wide: ``emit_muldiv`` (exact 128-bit floor), with the
  ceiling recovered from the low words: a*b - q*d is the remainder, it is
  below d < 2^64, so it is nonzero iff lo64(a*b) != lo64(q*d).

``emit_muldiv`` rejects a quotient >= 2^64 where the kernels truncate; every
call site below bounds the quotient by an operand (see the comments), so
that branch is unreachable on any input the kernels accept, and the fuzz
lane checks rejections as well as accepts.
"""
from .sbpf_finance_wide import (Asm, elf, prelude, emit_muldiv, IX, OUT, emit_small_share, SMALL_BITS, CHUNK,
                                AND, LDX, STX, ST, ADD, ADDI, SUB, MUL, DIV, MOD, LSHI, RSHI, MOV, MOVI, OR,
                                ANDI, JA, JEQI, JNEI, JGT, JGTI, JGE, EXIT)

JEQ, JLT, JLTI, JGEI, JLE = 0x1d, 0xad, 0xa5, 0x35, 0xbd
ORI = 0x47
CALL = 0x85


class CallAsm(Asm):
    """Asm plus sBPF v3 internal calls (src = 1, pc-relative imm)."""

    def __init__(self):
        super().__init__()
        self.calls = []

    def call(self, name):
        self.calls.append((len(self.rows), name))
        self.op(CALL, 0, 1, 0, 0)

    def code(self):
        import struct
        rows = list(self.rows)
        for k, name in self.jumps:
            c, d, s, _, i = rows[k]
            rows[k] = (c, d, s, self.labels[name] - k - 1, i)
        for k, name in self.calls:
            c, d, s, o, _ = rows[k]
            rows[k] = (c, d, s, o, self.labels[name] - k - 1)
        return b"".join(struct.pack("<BBhi", c, d | s << 4, o, i) for c, d, s, o, i in rows)


def emit_muldiv_fn(asm):
    """Shared internal functions (r1 survives; r6-r9 are the caller's):
    ratio: r0 = floor(r6*r7/r8) for r6 <= r8, r8 > 0.  Always fits u64.
    any:   the same for any r8 > 0; r3 = 0 only if the quotient exceeds u64.
           Either operand may play the part of a <= d; the general 128-bit
           helper runs only when both exceed the divisor.
    cs:    for 0 <= r8 = a <= r2 = d (d > 0), store floor(a*r3/d) at OUT+8 and
           floor(a*r9/d) at OUT+16: three u64 divisions each when d < 2^42,
           else two scaled quotients sharing one ``_scale``."""
    op, jmp = asm.op, asm.jmp
    X, Y, LIMIT = -24, -32, (1 << 31) - 1
    asm.label("any")
    jmp(JLTI, 7, 0, "any.small", LIMIT); jmp(JLTI, 6, 0, "any.flip", LIMIT)
    asm.label("any.wide")
    jmp(JGT, 6, 8, "any.swap")
    asm.label("ratio")                                       # leaves r3 = vn1, nonzero
    op(STX, 10, 7, X); _scale(asm, 6, 8)
    _scaled_quotient(asm, 10, X, lambda: op(EXIT))
    asm.label("any.swap")
    jmp(JGT, 7, 8, "any.big")
    op(MOV, 0, 6); op(MOV, 6, 7); op(MOV, 7, 0); jmp(JA, 0, 0, "ratio")
    asm.label("any.flip")
    op(MOV, 0, 6); op(MOV, 6, 7); op(MOV, 7, 0)
    asm.label("any.small")                                   # r7 < 2^31
    jmp(JEQI, 7, 0, "any.zero", 0)
    op(MOVI, 5, i=-1); op(DIV, 5, 7)                         # floor(MAX/r7): exact, also the overflow limit
    jmp(JGT, 6, 5, "any.narrow")
    op(MOV, 0, 6); op(MUL, 0, 7); op(DIV, 0, 8); op(MOVI, 3, i=1); op(EXIT)
    asm.label("any.narrow")
    # d < 2^32: with r6 = q*d + r the quotient is q*r7 + floor(r*r7/d), r*r7 < 2^63.
    op(MOV, 0, 8); op(RSHI, 0, i=32); jmp(JNEI, 0, 0, "any.wide", 0)
    op(MOV, 0, 6); op(DIV, 0, 8); jmp(JGT, 0, 5, "any.fail")
    op(MOD, 6, 8); op(MUL, 6, 7); op(DIV, 6, 8)
    op(MUL, 0, 7); op(ADD, 0, 6); jmp(JGT, 6, 0, "any.fail")             # carry
    op(MOVI, 3, i=1); op(EXIT)
    asm.label("any.big")
    # floor(a/d) > floor(MAX/x) already means a*x/d > MAX: skip the product.
    op(MOV, 0, 6); op(DIV, 0, 8); op(MOVI, 4, i=-1); op(DIV, 4, 7); jmp(JGT, 0, 4, "any.fail")
    emit_muldiv(asm, "any.fail", short=True, nonzero=True)
    op(MOV, 0, 6); op(MOVI, 3, i=1); op(EXIT)
    asm.label("any.zero"); op(MOVI, 0, i=0); op(MOVI, 3, i=1); op(EXIT)
    asm.label("any.fail"); op(MOVI, 3, i=0); op(EXIT)
    asm.label("cs")
    op(MOV, 0, 2); op(RSHI, 0, i=SMALL_BITS); jmp(JNEI, 0, 0, "cs.wide", 0)
    op(MOV, 7, 8); op(RSHI, 7, i=CHUNK); op(MOV, 6, 8); op(ANDI, 6, i=(1 << CHUNK) - 1)
    emit_small_share(asm, 3, OUT + 8)
    emit_small_share(asm, 9, OUT + 16)
    op(EXIT)
    asm.label("cs.small")
    # One narrow operand.  A share whose product fits u64 (x <= MAX/(a|1)) is
    # one multiply and one division; a lone wide share goes through ``ratio``.
    op(MOV, 0, 8); op(ORI, 0, i=1); op(MOVI, 4, i=-1); op(DIV, 4, 0)
    jmp(JGT, 3, 4, "cs.w1")
    op(MUL, 3, 8); op(DIV, 3, 2); op(STX, 1, 3, OUT + 8)
    jmp(JGT, 9, 4, "cs.w2")
    op(MUL, 9, 8); op(DIV, 9, 2); op(STX, 1, 9, OUT + 16)
    op(EXIT)
    asm.label("cs.w2")
    op(MOV, 6, 8); op(MOV, 7, 9); op(MOV, 8, 2); asm.call("ratio"); op(STX, 1, 0, OUT + 16)
    op(EXIT)
    asm.label("cs.w1")
    jmp(JGT, 9, 4, "cs.long")
    op(MUL, 9, 8); op(DIV, 9, 2); op(STX, 1, 9, OUT + 16)
    op(MOV, 6, 8); op(MOV, 7, 3); op(MOV, 8, 2); asm.call("ratio"); op(STX, 1, 0, OUT + 8)
    op(EXIT)
    asm.label("cs.wide")
    for r in (8, 3, 9):
        jmp(JLTI, r, 0, "cs.small", LIMIT)
    asm.label("cs.long")
    op(STX, 10, 3, X); op(STX, 10, 9, Y); _scale(asm, 8, 2)
    _scaled_quotient(asm, 10, X, lambda: (op(STX, 1, 0, OUT + 8), jmp(JA, 0, 0, "cs.second")))
    asm.label("cs.second")
    _scaled_quotient(asm, 10, Y, lambda: (op(STX, 1, 0, OUT + 16), op(EXIT)))


MAX = (1 << 64) - 1
BILLION = 10**9
MAX_RATE = 890_000_000
LDDW, LDXW, MULI, DIVI, MODI = 0x18, 0x61, 0x27, 0x37, 0x97


def word(k):
    return IX + 8 + 8 * k


class K:
    """Kernel builder: named u64 values live in stack slots below r10-8
    (r10-8 belongs to emit_muldiv)."""

    def __init__(self, asm, reject):
        self.a, self.reject, self.slots = asm, reject, {}

    def slot(self, name):
        if name not in self.slots:
            self.slots[name] = -16 - 8 * len(self.slots)
        return self.slots[name]

    def const(self, r, n):
        op = self.a.op
        if n == MAX:
            op(MOVI, r, i=-1); return
        if n < 1 << 31:
            op(MOVI, r, i=n); return
        hi, lo = n >> 32, n & 0xffffffff
        assert hi < 1 << 31
        op(MOVI, r, i=hi); op(LSHI, r, i=32)
        while lo >= 1 << 30:
            op(ADDI, r, i=1 << 30); lo -= 1 << 30
        if lo:
            op(ADDI, r, i=lo)

    def ld(self, r, x):
        if isinstance(x, int):
            self.const(r, x)
        elif isinstance(x, tuple):
            self.a.op(LDX, r, 1, word(x[1]))
        else:
            self.a.op(LDX, r, 10, self.slot(x))

    def st(self, name, r):
        self.a.op(STX, 10, r, self.slot(name))

    def out(self, values):
        op = self.a.op
        op(ST, 1, 0, OUT, 1)
        for j, x in enumerate(values):
            if x == 0:
                op(ST, 1, 0, OUT + 8 + 8 * j, 0)
            else:
                self.ld(2, x); op(STX, 1, 2, OUT + 8 + 8 * j)
        op(MOVI, 0, i=0); op(EXIT)


def _ceil_bn(asm, dst, x, r):
    """dst = ceil(x*r/10^9) for registers x and r < 10^9; temp r2.
    x = xh*10^9 + xl gives xh*r + ceil(xl*r/10^9), each term below 2^64.
    dst may equal x, but neither r nor r2."""
    op = asm.op
    op(MOV, 2, x); op(MODI, 2, i=BILLION); op(MUL, 2, r)
    op(ADDI, 2, i=BILLION - 1); op(DIVI, 2, i=BILLION)
    if dst != x:
        op(MOV, dst, x)
    op(DIVI, dst, i=BILLION); op(MUL, dst, r); op(ADD, dst, 2)


def _protocol_rate(asm, r):
    """r = protocol_rate(r)."""
    op, jmp = asm.op, asm.jmp
    mid, small, done = asm.fresh("pr.mid"), asm.fresh("pr.small"), asm.fresh("pr.done")
    jmp(JLTI, r, 0, small, 5_000_000); jmp(JLTI, r, 0, mid, 10_000_001)
    op(ADDI, r, i=-10_000_000); op(DIVI, r, i=10); op(ADDI, r, i=2_500_000); jmp(JA, 0, 0, done)
    asm.label(small)
    op(RSHI, r, i=1); jmp(JA, 0, 0, done)
    asm.label(mid)
    op(MOVI, r, i=2_500_000)
    asm.label(done)


# Scaled-ratio division.  For 0 <= a <= d and d > 0 let t = floor((2^64-1)/d).
# Then v = d*t has its top bit set and a*t <= v, both in u64, and
# floor(a*x/d) = floor((a*t)*x / v): one division and two multiplies replace
# the bit-by-bit normalization, and the 128-bit dividend already has hi < v.
V, AN = -8, -16                                              # stack: v, a*t


def _scale(asm, a, d):
    """Spill v and a*t; leave vn0 in r2, vn1 in r3 and 2^32-1 in r8."""
    op = asm.op
    op(MOVI, 0, i=-1); op(DIV, 0, d); op(MUL, d, 0); op(MUL, a, 0)
    op(STX, 10, d, V); op(STX, 10, a, AN)
    op(LDXW, 2, 10, V); op(LDXW, 3, 10, V + 4)
    op(MOVI, 8, i=-1); op(RSHI, 8, i=32)


def _scaled_quotient(asm, base, off, finish):
    """r0 = floor(a*x/d) for the u64 x at [base+off] after ``_scale``;
    ``finish()`` must leave the block.  Clobbers r4-r7, r9.

    128-bit product from 32-bit halves, then two base-2^32 digits.  A digit
    estimate never undershoots and is at most 2 too large; an estimate that is
    too large (including one >= 2^32) makes estimate*vn0 exceed the partial
    remainder, and v is added back until that u64 addition carries."""
    op, jmp = asm.op, asm.jmp
    d0, end, f1, f2, g1 = (asm.fresh(n) for n in ("sq.d0", "sq.end", "sq.f1", "sq.f2", "sq.g1"))
    op(LDXW, 5, base, off); op(LDXW, 4, base, off + 4)       # x0, x1
    op(LDXW, 0, 10, AN); op(LDXW, 9, 10, AN + 4)             # a0, a1
    op(MOV, 7, 0); op(MUL, 7, 5); op(RSHI, 7, i=32)          # k = a0*x0 >> 32
    op(MUL, 5, 9); op(ADD, 5, 7)                             # t = a1*x0 + k
    op(MUL, 0, 4); op(MUL, 9, 4)                             # a0*x1, a1*x1
    op(MOV, 7, 5); op(RSHI, 7, i=32); op(ADD, 9, 7)
    op(AND, 5, 8); op(ADD, 0, 5); op(RSHI, 0, i=32); op(ADD, 9, 0)       # hi
    op(LDX, 6, base, off); op(LDX, 4, 10, AN); op(MUL, 6, 4)             # lo
    op(MOV, 4, 6); op(RSHI, 4, i=32); op(AND, 6, 8)          # un1, un0
    op(MOV, 7, 9); op(DIV, 7, 3); op(MOD, 9, 3); op(LSHI, 9, i=32); op(OR, 9, 4)
    op(MOV, 5, 7); op(MUL, 5, 2); jmp(JGT, 5, 9, f1); op(SUB, 9, 5)
    asm.label(d0)
    op(MOV, 0, 9); op(DIV, 0, 3); op(MOD, 9, 3); op(LSHI, 9, i=32); op(OR, 9, 6)
    op(MOV, 4, 0); op(MUL, 4, 2); jmp(JGT, 4, 9, f2)
    asm.label(end)
    op(LSHI, 7, i=32); op(ADD, 0, 7)
    finish()
    asm.label(f1)
    op(SUB, 9, 5); op(LDX, 5, 10, V)
    op(ADDI, 7, i=-1); op(ADD, 9, 5); jmp(JGT, 5, 9, d0)     # carried: remainder >= 0
    op(ADDI, 7, i=-1); op(ADD, 9, 5); jmp(JA, 0, 0, d0)
    asm.label(f2)
    op(SUB, 9, 4); op(LDX, 5, 10, V)
    op(ADDI, 0, i=-1); op(ADD, 9, 5); jmp(JGT, 5, 9, end)
    op(ADDI, 0, i=-1); jmp(JA, 0, 0, end)


def emit_swap(k):
    """Opcodes 3 (fee on the input) and 4 (fee on the output) share one
    register-allocated body.  The single wide division runs in ``ratio``; r6-r8
    (paid, eout, ein + paid) are its arguments and survive the call.  For
    opcode 3 the input fee is recovered as net - paid, so it is never stored."""
    a, R = k.a, k.reject
    op, jmp = a.op, a.jmp
    out1, paid, out2, fee, out3, done = (a.fresh(n) for n in ("sw.o1", "sw.paid", "sw.o2", "sw.fee",
                                                              "sw.o3", "sw.done"))
    op(LDX, 2, 1, word(6)); jmp(JLTI, 2, 0, R, 500_000); jmp(JGTI, 2, 0, R, 890_000_000)
    op(LDX, 2, 1, word(7)); jmp(JGTI, 2, 0, R, 10_000)
    op(LDX, 2, 1, word(1)); op(LDX, 8, 1, word(3)); op(ADD, 8, 2); jmp(JGT, 2, 8, R)   # ein, no wrap
    jmp(JEQI, 8, 0, R, 0)
    op(LDX, 2, 1, word(2)); op(LDX, 7, 1, word(4)); op(ADD, 7, 2); jmp(JGT, 2, 7, R)   # eout, no wrap
    jmp(JEQI, 7, 0, R, 0)
    op(LDX, 6, 1, word(5))                                   # net
    op(LDX, 0, 1, word(0)); jmp(JNEI, 0, 0, out1, 3)
    op(LDX, 5, 1, word(6)); _ceil_bn(a, 9, 6, 5)             # charged <= net (rate < 10^9)
    jmp(JGE, 9, 6, R); op(SUB, 6, 9); jmp(JA, 0, 0, paid)
    a.label(out1)
    jmp(JEQI, 6, 0, R, 0)                                    # charged = 0 >= net
    a.label(paid)
    op(MOV, 2, 8); op(ADD, 8, 6); jmp(JGT, 2, 8, R)          # ein + paid, no wrap
    # gross = paid*eout/(ein+paid) < eout: the quotient always fits.
    a.call("ratio")
    op(MOV, 7, 0)                                            # gross
    jmp(JEQI, 7, 0, R, 0); op(LDX, 3, 1, word(2)); jmp(JGE, 7, 3, R)
    op(LDX, 0, 1, word(0)); jmp(JNEI, 0, 0, out2, 3)
    op(LDX, 8, 1, word(5)); op(MOV, 9, 8); op(SUB, 9, 6)     # basis = net, fee = net - paid
    jmp(JA, 0, 0, fee)
    a.label(out2)
    op(MOV, 8, 7); op(LDX, 5, 1, word(6)); _ceil_bn(a, 9, 7, 5)   # basis = gross
    a.label(fee)
    op(LDX, 3, 1, word(6)); _protocol_rate(a, 3)
    _ceil_bn(a, 5, 8, 3)                                     # protocol
    jmp(JGE, 9, 8, R); jmp(JGT, 5, 9, R)                     # fee >= basis, protocol > fee
    op(MOV, 8, 9); op(SUB, 8, 5)                             # lp
    # retained = lp*compound/10^4 with compound <= 10^4, via lp = q*10^4 + r.
    op(LDX, 0, 1, word(7))
    op(MOV, 3, 8); op(DIVI, 3, i=10_000); op(MUL, 3, 0)
    op(MOV, 2, 8); op(MODI, 2, i=10_000); op(MUL, 2, 0); op(DIVI, 2, i=10_000); op(ADD, 3, 2)
    op(SUB, 8, 3)                                            # lp - retained
    op(LDX, 4, 1, word(2)); op(SUB, 4, 7)                    # real_out - gross
    op(LDX, 0, 1, word(0)); jmp(JNEI, 0, 0, out3, 3)
    op(ADD, 6, 3); jmp(JA, 0, 0, done)                       # credit = paid + retained <= net
    a.label(out3)
    op(ADD, 4, 3); op(SUB, 7, 9)                             # new_out += retained, payout = gross - fee
    a.label(done)
    op(LDX, 2, 1, word(1)); op(MOV, 0, 2); op(ADD, 2, 6); jmp(JGT, 0, 2, R)   # real_in + credit
    op(ST, 1, 0, OUT, 1)
    for j, r in enumerate((7, 2, 4, 8, 5)):
        op(STX, 1, r, OUT + 8 + 8 * j)
    op(MOVI, 0, i=0); op(EXIT)


def emit_add_liquidity(k):
    a, R = k.a, k.reject
    op, jmp = a.op, a.jmp
    op(LDX, 2, 1, word(5)); jmp(JEQI, 2, 0, R, 0)
    op(LDX, 2, 1, word(3)); op(LDX, 3, 1, word(4)); op(MOV, 0, 2)
    op(OR, 0, 3); jmp(JEQI, 0, 0, R, 0)
    zeros = []
    for name, dep, res in (("sa", 1, 3), ("sb", 2, 4)):
        zero, done = a.fresh("al.zero"), a.fresh("al.done")
        op(LDX, 8, 1, word(res)); jmp(JEQI, 8, 0, zero, 0)   # empty reserve: out of line
        op(LDX, 6, 1, word(dep)); op(LDX, 7, 1, word(5))
        a.call("any"); jmp(JEQI, 3, 0, R, 0)                 # > u64 rejects, as the kernel
        op(LDX, 2, 1, word(6)); jmp(JGT, 2, 0, R)            # min(sa, sb) < min_out: reject now
        k.st(name, 0)
        a.label(done)
        zeros.append((zero, done, name))
    # delta = min(sa, sb).  On the side that attains it (reserve nonzero),
    # sa*res = dep*liq - rem with rem < res, so its cost is exactly
    # ceil(sa*res/liq) = dep - floor(rem/liq): rem = lo(dep*liq) - lo(sa*res).
    side_b, costed = a.fresh("al.b"), a.fresh("al.costed")
    k.ld(2, "sa"); k.ld(3, "sb")
    jmp(JGT, 2, 3, side_b)
    op(LDX, 4, 1, word(3)); jmp(JEQI, 4, 0, side_b, 0)
    for side, (mine, dep, res, other, ores) in (("a", ("sa", 1, 3, "cb", 4)), ("b", ("sb", 2, 4, "ca", 3))):
        if side == "b":
            a.label(side_b)
        if side == "b":
            k.ld(2, mine)                                    # side a falls through with r2 = sa
        jmp(JEQI, 2, 0, R, 0)
        k.st("delta", 2)
        op(LDX, 3, 1, word(res)); op(MUL, 3, 2)             # lo(delta*res)
        op(LDX, 4, 1, word(dep)); op(LDX, 5, 1, word(5)); op(MUL, 4, 5)   # lo(dep*liq)
        op(SUB, 4, 3); op(DIV, 4, 5)
        op(LDX, 3, 1, word(dep)); op(SUB, 3, 4); k.st("ca" if side == "a" else "cb", 3)
        # other cost <= its deposit because delta <= its share: quotient fits.
        k.ld(6, "delta"); op(LDX, 7, 1, word(ores)); op(LDX, 8, 1, word(5))
        a.call("any")                                        # ceiling: compare low words
        same = a.fresh("al.exact")
        op(MUL, 6, 7); op(MUL, 8, 0); jmp(JEQ, 6, 8, same); op(ADDI, 0, i=1)
        a.label(same)
        k.st(other, 0)
        if side == "a":
            jmp(JA, 0, 0, costed)
    a.label(costed)
    # Neither cost can exceed its deposit (delta*res <= share*res <= dep*liq), so
    # the kernel's last two checks are omitted; see native/FinanceFast.lean.
    k.out(["delta", "ca", "cb", 0, 0])
    for zero, done, name in zeros:
        a.label(zero)
        op(MOVI, 2, i=-1); k.st(name, 2); jmp(JA, 0, 0, done)


def finish_shares(asm):
    op = asm.op
    op(ST, 1, 0, OUT, 1)
    for off in (24, 32, 40):
        op(ST, 1, 0, OUT + off, 0)
    op(MOVI, 0, i=0); op(EXIT)


def emit_remove_liquidity(k):
    """Claim-shaped: floor(v1*x/v4) with 0 < v1 <= v4, for x = v2, v3."""
    a, R = k.a, k.reject
    op, jmp = a.op, a.jmp
    op(LDX, 8, 1, word(1)); jmp(JEQI, 8, 0, R, 0)
    op(LDX, 2, 1, word(4)); jmp(JGT, 8, 2, R)
    op(LDX, 3, 1, word(2)); op(LDX, 9, 1, word(3))
    a.call("cs")
    for out, floor in ((OUT + 8, 5), (OUT + 16, 6)):
        op(LDX, 2, 1, out); op(LDX, 3, 1, word(floor)); jmp(JGT, 3, 2, R)
    finish_shares(a)


def emit_claim_cs(k):
    """Claim (opcode 2) through the shared ``cs`` function."""
    a, R = k.a, k.reject
    op, jmp = a.op, a.jmp
    op(LDX, 2, 1, word(2)); jmp(JEQI, 2, 0, R, 0)            # raised > 0
    op(LDX, 8, 1, word(1)); jmp(JGT, 8, 2, R)                # paid <= raised
    op(LDX, 0, 1, word(3)); jmp(JGT, 0, 2, R)                # used <= raised
    op(MOV, 9, 2); op(SUB, 9, 0); op(LDX, 3, 1, word(4))
    a.call("cs")                                             # paid == 0 gives two zero shares
    finish_shares(a)


VT, VS, BOUGHT_CAP, HARD_CAP = 1_073_000_000_000_000, 30_000_000_000, 793_100_000_000_000, 91_492_610_144


def _load(asm, r, value):
    """One-instruction constant."""
    if value < 1 << 31:
        asm.op(MOVI, r, i=value)
        return
    low, high = value & 0xffffffff, value >> 32
    asm.op(LDDW, r, i=low - (1 << 32) if low >> 31 else low)
    asm.op(0, i=high - (1 << 32) if high >> 31 else high)


def _pump_cost(sol):
    return sol + (sol * 195 + 9_999) // 10_000 + (sol * 30 + 9_999) // 10_000


def emit_pump(k):
    """The curve is constant-product, so neither 128-bit division is needed.

    With D = VS + q and K = VT*VS, the bought amount is VT - 1 - floor(K/D).
    K is a multiple of 2^22 and D < 2^37, so floor(K/D) is two u64 divisions.
    Buying that amount back costs exactly q again, so spent = pump_cost(q);
    only a capped purchase differs, and its cost is a constant.
    ``native/FinancePump.lean`` proves both identities and that the kernel's
    used/fee check and, for the first two candidates, its net check hold."""
    a, R = k.a, k.reject
    op, jmp = a.op, a.jmp
    lo, dec, have, capped, bought, under = (a.fresh(n) for n in (
        "p.budget", "p.dec", "p.have", "p.cap", "p.bought", "p.used"))
    product = VT * VS
    assert product % (1 << 22) == 0 and product >> 22 < 1 << 64 and VS + HARD_CAP < 1 << 37

    def cost():                                              # r0 = pump_cost(r6); temp r3
        op(MOV, 0, 6); op(MULI, 0, i=195); op(ADDI, 0, i=9_999); op(DIVI, 0, i=10_000)
        op(MOV, 3, 6); op(MULI, 3, i=30); op(ADDI, 3, i=9_999); op(DIVI, 3, i=10_000)
        op(ADD, 0, 3); op(ADD, 0, 6)

    op(LDX, 2, 1, word(1)); op(LDX, 3, 1, word(2))
    _load(a, 4, HARD_CAP); jmp(JGT, 3, 4, R)
    jmp(JGE, 3, 2, lo); op(MOV, 2, 3)                        # r2 = budget = min(raised, hard)
    a.label(lo)
    jmp(JLTI, 2, 0, R, 10_000_000)                           # so both inputs are large enough
    op(MOV, 7, 2); op(MOV, 0, 2); op(DIVI, 0, i=20); op(SUB, 7, 0)       # r7 = net < 2^37
    op(MOV, 6, 7); op(MULI, 6, i=10_000); op(DIVI, 6, i=10_225)          # r6 = q candidate
    cost()
    jmp(JGT, 0, 7, dec)
    a.label(have)                                            # r0 = pump_cost(q) <= net
    _load(a, 3, VS); op(ADD, 3, 6)
    _load(a, 5, product >> 22); op(MOV, 4, 5)
    op(DIV, 5, 3); op(MOD, 4, 3); op(LSHI, 5, i=22); op(LSHI, 4, i=22)
    op(DIV, 4, 3); op(ADD, 5, 4)                             # floor(K / D)
    _load(a, 4, VT - 1); op(SUB, 4, 5)
    _load(a, 5, BOUGHT_CAP); jmp(JGT, 4, 5, capped)
    a.label(bought)                                          # r4 = bought, r0 = spent
    op(MOV, 8, 0); op(DIVI, 8, i=19); op(ADD, 8, 0)
    jmp(JGE, 2, 8, under); op(MOV, 8, 2)
    a.label(under)                                           # r8 = used
    op(MOV, 3, 8); op(DIVI, 3, i=20)                         # fee
    op(LDX, 5, 1, word(1)); op(SUB, 5, 8)
    op(ST, 1, 0, OUT, 1)
    for j, r in enumerate((4, 8, 3, 0, 5)):
        op(STX, 1, r, OUT + 8 + 8 * j)
    op(MOVI, 0, i=0); op(EXIT)

    a.label(dec)                                             # runs at most twice
    op(ADDI, 6, i=-1); cost(); jmp(JGT, 0, 7, dec)
    op(MOV, 5, 7); op(SUB, 5, 0); jmp(JGTI, 5, 0, R, 2)
    jmp(JA, 0, 0, have)
    a.label(capped)
    op(MOV, 4, 5)
    _load(a, 0, _pump_cost(VS * BOUGHT_CAP // (VT - BOUGHT_CAP) + 1))
    jmp(JGT, 0, 7, R)
    op(MOV, 5, 7); op(SUB, 5, 0); jmp(JGTI, 5, 0, R, 2)
    jmp(JA, 0, 0, bought)


def _square_scale(asm, r):
    """r = floor(r^2 / 10^18) for r <= 10^18; temps r0, r5.  Split at 10^9."""
    op = asm.op
    op(MOV, 5, r); op(MODI, 5, i=BILLION); op(DIVI, r, i=BILLION)        # xl, xh
    op(MOV, 0, 5); op(MUL, 0, 5); op(DIVI, 0, i=BILLION)
    op(MUL, 5, r); op(LSHI, 5, i=1); op(ADD, 0, 5); op(DIVI, 0, i=BILLION)
    op(MUL, r, r); op(ADD, r, 0)


def _mul_scale(asm, x, y):
    """x = floor(x*y / 10^18) for x, y <= 10^18; temps r0, r3, r4, r5."""
    op = asm.op
    op(MOV, 3, y); op(MODI, 3, i=BILLION); op(MOV, 4, y); op(DIVI, 4, i=BILLION)
    op(MOV, 5, x); op(MODI, 5, i=BILLION); op(DIVI, x, i=BILLION)
    op(MOV, 0, 5); op(MUL, 0, 3); op(DIVI, 0, i=BILLION)                 # xl*yl
    op(MUL, 5, 4); op(ADD, 0, 5); op(MUL, 3, x); op(ADD, 0, 3)           # + xl*yh + xh*yl
    op(DIVI, 0, i=BILLION); op(MUL, x, 4); op(ADD, x, 0)


def emit_schedule(k):
    a, R = k.a, k.reject
    op, jmp = a.op, a.jmp
    op(LDX, 2, 1, word(1)); jmp(JGTI, 2, 0, R, 2)            # mode
    op(LDX, 3, 1, word(2)); jmp(JLTI, 3, 0, R, 500_000); jmp(JGTI, 3, 0, R, 890_000_000)
    op(LDX, 4, 1, word(3)); jmp(JGTI, 4, 0, R, 65_535)
    op(LDX, 6, 1, word(8)); jmp(JGTI, 6, 0, R, 16_777_215)
    op(LDX, 9, 1, word(9)); jmp(JGTI, 9, 0, R, 16_777_215)
    have, count, kall, one = (a.fresh(n) for n in ("s.base", "s.count", "s.kall", "s.one"))
    jmp(JEQI, 2, 0, have, 0)                                 # flat: base = cliff
    op(LDX, 5, 1, word(5))                                   # cut
    jmp(JEQI, 2, 0, one, 1)
    jmp(JGTI, 5, 0, R, 10_000)
    decay = a.fresh("s.decay")

    def periods(then):
        """r4 = elapsed periods, or straight to ``have`` when freq == 0."""
        keep = a.fresh("s.k")
        op(LDX, 0, 1, word(4)); jmp(JEQI, 0, 0, have, 0)
        op(LDX, 7, 1, word(6)); op(LDX, 8, 1, word(7)); jmp(JGT, 7, 8, keep)
        op(SUB, 8, 7); op(DIV, 8, 0)
        jmp(JGE, 8, 4, keep); op(MOV, 4, 8)
        a.label(keep)
        then()

    def exponential():
        # base = floor(cliff * factor^count / 10^18), rounding as the kernel does:
        # its first multiplication is 10^18 * f / 10^18 = f, so it is a copy.
        strip, loop, next_bit, last, zero = (a.fresh(n) for n in (
            "s.strip", "s.loop", "s.next", "s.last", "s.zero"))
        jmp(JEQI, 4, 0, have, 0)                             # factor^0: base = cliff
        op(MOVI, 7, i=10_000); op(SUB, 7, 5)
        _load(a, 8, 10**14); op(MUL, 7, 8)                   # factor
        a.label(strip)
        op(MOV, 0, 4); op(ANDI, 0, i=1); jmp(JNEI, 0, 0, loop, 0)
        jmp(JEQI, 7, 0, zero, 0)
        _square_scale(a, 7); op(RSHI, 4, i=1); jmp(JA, 0, 0, strip)
        a.label(loop)
        op(MOV, 8, 7)                                        # acc = factor at the lowest set bit
        a.label(next_bit)
        op(RSHI, 4, i=1); jmp(JEQI, 4, 0, last, 0)
        jmp(JEQI, 7, 0, zero, 0)
        _square_scale(a, 7)
        op(MOV, 0, 4); op(ANDI, 0, i=1); jmp(JEQI, 0, 0, next_bit, 0)
        op(STX, 10, 4, -16)
        op(MOV, 2, 3); _mul_scale(a, 8, 7); op(MOV, 3, 2)
        op(LDX, 4, 10, -16); jmp(JNEI, 8, 0, next_bit, 0)
        a.label(last)                                        # cliff < 10^9, so one split is enough
        op(MOV, 4, 8); op(MODI, 4, i=BILLION); op(DIVI, 8, i=BILLION)
        op(MUL, 4, 3); op(DIVI, 4, i=BILLION); op(MUL, 3, 8); op(ADD, 3, 4); op(DIVI, 3, i=BILLION)
        jmp(JA, 0, 0, have)
        a.label(zero)                                        # the remaining set bits zero the product
        op(MOVI, 3, i=0); jmp(JA, 0, 0, have)

    def linear():
        op(MUL, 4, 5); op(SUB, 3, 4)                         # cliff - k*cut

    a.label(decay)
    periods(exponential)
    a.label(one)
    jmp(JEQI, 4, 0, have, 0)                                 # periods == 0: any cut, base = cliff
    jmp(JGT, 5, 3, R)                                        # cut > cliff, periods >= 1
    op(MOV, 0, 4); op(MUL, 0, 5); jmp(JGT, 0, 3, R)          # < 2^46
    periods(linear)
    a.label(have)                                            # r3 = base; nothing below rejects
    op(STX, 1, 3, OUT + 8)
    # variable = ceil(v8^2 * v9 / 10^11); v8^2 = xh*10^11 + xl.
    op(MUL, 6, 6); _load(a, 4, 100_000_000_000)
    op(MOV, 2, 6); op(DIV, 2, 4); op(MOD, 6, 4)
    op(MUL, 2, 9); op(MUL, 6, 9)
    _load(a, 0, 99_999_999_999); op(ADD, 6, 0); op(DIV, 6, 4); op(ADD, 2, 6)
    op(STX, 1, 2, OUT + 16)
    op(ADD, 3, 2)
    capped = a.fresh("s.cap")
    jmp(JLTI, 3, 0, capped, MAX_RATE + 1); op(MOVI, 3, i=MAX_RATE)
    a.label(capped)
    op(STX, 1, 3, OUT + 24)
    small, middle, done = (a.fresh(n) for n in ("pr.small", "pr.mid", "pr.done"))
    jmp(JLTI, 3, 0, small, 5_000_000); jmp(JLTI, 3, 0, middle, 10_000_001)
    op(ADDI, 3, i=-10_000_000); op(DIVI, 3, i=10); op(ADDI, 3, i=2_500_000)
    a.label(done)
    op(STX, 1, 3, OUT + 32)
    op(ST, 1, 0, OUT, 1); op(ST, 1, 0, OUT + 40, 0)
    op(MOVI, 0, i=0); op(EXIT)
    a.label(small)
    op(RSHI, 3, i=1); jmp(JA, 0, 0, done)
    a.label(middle)
    op(MOVI, 3, i=2_500_000); jmp(JA, 0, 0, done)


def amm_image():
    asm = CallAsm()
    op, jmp = asm.op, asm.jmp
    prelude(asm, "reject")
    k = K(asm, "reject")
    op(LDX, 2, 1, word(0))
    for code, label in ((3, "op3"), (4, "op3"), (5, "op5"), (6, "op6"), (7, "op7"), (8, "op8")):
        jmp(JEQI, 2, 0, label, code)
    jmp(JA, 0, 0, "reject")
    for code, emit in ((3, lambda: emit_swap(k)),
                       (5, lambda: emit_add_liquidity(k)), (6, lambda: emit_remove_liquidity(k)),
                       (7, lambda: emit_pump(k)), (8, lambda: emit_schedule(k))):
        asm.label(f"op{code}")
        emit()
    asm.label("reject")
    op(MOVI, 0, i=1); op(EXIT)
    emit_muldiv_fn(asm)
    return elf(asm.code())
