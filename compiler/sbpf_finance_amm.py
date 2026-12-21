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
from .sbpf_finance_wide import (Asm, elf, prelude, emit_muldiv, _normalize, _knuth_tail, IX, OUT,
                                emit_small_share, _claim_wide_share, emit_knuth_fn, SMALL_BITS, CHUNK,
                                AND,
                                LDX, STX, ST, ADD, ADDI, SUB, MUL, DIV, MOD,
                                LSHI, RSHI, MOV, MOVI, OR, ANDI, JA, JEQI, JNEI, JNE, JGT, JGTI, JGE, EXIT)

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
    """Shared internal functions.  Each call gets its own frame, and the
    caller's r6-r9 are restored on return, so arguments travel in r6-r9.

    md:  r0 = floor(r6*r7/r8); r5 = 0, or 1 if r8 == 0 or the quotient
         exceeds u64.
    mdc: the ceiling (wrapping +1), same flags.
    cs:  for 0 <= r8 = a <= r2 = d (d > 0), store floor(a*r3/d) at OUT+8 and
         floor(a*r9/d) at OUT+16 (the Claim lowering: three u64 divisions when
         d < 2^42, else a is shifted with d during normalization so each
         product is already the normalized dividend).
    ms:  mul_scale (see ``emit_mul_scale_fn``)."""
    op, jmp = asm.op, asm.jmp
    asm.label("md")
    emit_muldiv(asm, "md.fail", short=True, nonzero=True)   # every call site has d != 0                              # Knuth tail inlined: hot path
    op(MOV, 0, 6); op(MOVI, 5, i=0); op(EXIT)
    asm.label("md.fail"); op(MOVI, 5, i=1); op(EXIT)
    asm.label("mdc")
    op(MOV, 2, 6); op(MUL, 2, 7); op(STX, 10, 2, -16); op(STX, 10, 8, -24)
    asm.call("md")
    jmp(JNEI, 5, 0, "mdc.ret", 0)
    op(LDX, 2, 10, -16); op(LDX, 3, 10, -24); op(MUL, 3, 0)
    jmp(JEQ, 2, 3, "mdc.ret"); op(ADDI, 0, i=1)
    asm.label("mdc.ret"); op(EXIT)
    asm.label("cs")
    op(MOV, 0, 2); op(RSHI, 0, i=SMALL_BITS); jmp(JNEI, 0, 0, "cs.wide", 0)
    op(MOV, 7, 8); op(RSHI, 7, i=CHUNK); op(MOV, 6, 8); op(ANDI, 6, i=(1 << CHUNK) - 1)
    emit_small_share(asm, 3, OUT + 8)
    emit_small_share(asm, 9, OUT + 16)
    op(EXIT)
    asm.label("cs.wide")
    # d >= 2^42.  A share whose product fits u64 (x <= MAX / (a | 1) <=
    # MAX / a) is one multiply and one u64 division.  If only one share is
    # wide it goes through ``md`` (its quotient is at most x, so it fits).
    op(MOV, 0, 8); op(ORI, 0, i=1); op(MOVI, 4, i=-1); op(DIV, 4, 0)
    jmp(JGT, 3, 4, "cs.w1")
    op(MUL, 3, 8); op(DIV, 3, 2); op(STX, 1, 3, OUT + 8)
    jmp(JGT, 9, 4, "cs.m2")
    op(MUL, 9, 8); op(DIV, 9, 2); op(STX, 1, 9, OUT + 16)
    op(EXIT)
    asm.label("cs.m2")
    op(MOV, 6, 8); op(MOV, 7, 9); op(MOV, 8, 2); asm.call("md"); op(STX, 1, 0, OUT + 16)
    op(EXIT)
    asm.label("cs.w1")
    jmp(JGT, 9, 4, "cs.long")
    op(MUL, 9, 8); op(DIV, 9, 2); op(STX, 1, 9, OUT + 16)
    op(MOV, 6, 8); op(MOV, 7, 3); op(MOV, 8, 2); asm.call("md"); op(STX, 1, 0, OUT + 8)
    op(EXIT)
    asm.label("cs.long")
    op(STX, 10, 3, -48); op(STX, 10, 9, -40)
    op(MOVI, 4, i=-1); op(RSHI, 4, i=32)
    _normalize(asm, also=(8,))
    op(STX, 10, 8, -32)
    op(MOV, 0, 8); op(AND, 0, 4); op(STX, 10, 0, -16)
    op(RSHI, 8, i=32); op(STX, 10, 8, -24)
    op(MOV, 3, 2); op(RSHI, 3, i=32)
    op(MOV, 0, 2); op(AND, 0, 4); op(STX, 10, 0, -8)
    _claim_wide_share(asm, 10, -48, OUT + 8)                 # Knuth tail inlined: hot path
    _claim_wide_share(asm, 10, -40, OUT + 16)
    op(EXIT)
    emit_mul_scale_fn(asm)
MAX = (1 << 64) - 1
BILLION = 10**9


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

    def _call(self, entry, dst, a, b, d):
        self.ld(6, a); self.ld(7, b); self.ld(8, d)
        self.a.call(entry)
        self.a.jmp(JNEI, 5, 0, self.reject, 0)
        self.st(dst, 0)

    def muldiv(self, dst, a, b, d):
        """dst = floor(a*b/d); rejects d == 0 or a quotient >= 2^64."""
        self._call("md", dst, a, b, d)

    def ceildiv(self, dst, a, b, d):
        """dst = ceil(a*b/d) (wrapping +1, as the kernels' u64 cast)."""
        self._call("mdc", dst, a, b, d)

    def ceil_bn(self, dst, x, r):
        """dst = ceil(x*r/10^9) for a register-free r < 10^9 (value or slot)."""
        op = self.a.op
        self.ld(2, x); self.const(4, BILLION)
        op(MOV, 3, 2); op(DIV, 3, 4); op(MOD, 2, 4)          # xh, xl
        self.ld(5, r)
        op(MUL, 3, 5); op(MUL, 2, 5)
        self.const(0, BILLION - 1); op(ADD, 2, 0); op(DIV, 2, 4)
        op(ADD, 3, 2); self.st(dst, 3)


def protocol_rate(k, dst, rate_reg):
    """dst = protocol_rate(rate) for rate in a register; clobbers r0, r2."""
    a = k.a
    op, jmp = a.op, a.jmp
    mid, big, done = a.fresh("pr.mid"), a.fresh("pr.big"), a.fresh("pr.done")
    jmp(JGEI, rate_reg, 0, mid, 5_000_000)
    op(MOV, 2, rate_reg); op(RSHI, 2, i=1); jmp(JA, 0, 0, done)
    a.label(mid)
    jmp(JGTI, rate_reg, 0, big, 10_000_000)
    op(MOVI, 2, i=2_500_000); jmp(JA, 0, 0, done)
    a.label(big)
    op(MOV, 2, rate_reg); op(MOVI, 0, i=10_000_000); op(SUB, 2, 0)
    op(MOVI, 0, i=10); op(DIV, 2, 0); op(ADDI, 2, i=2_500_000)
    a.label(done)
    k.st(dst, 2)


def _ceil_bn(asm, dst, x, r):
    """dst = ceil(x*r/10^9) for registers x and r < 10^9; temps r0, r2-r4.
    x = xh*10^9 + xl gives xh*r + ceil(xl*r/10^9), each term below 2^64."""
    op = asm.op
    op(MOV, 2, x); op(MOVI, 4, i=BILLION)
    op(MOV, 3, 2); op(DIV, 3, 4); op(MOD, 2, 4)
    op(MUL, 3, r); op(MUL, 2, r)
    op(MOVI, 0, i=BILLION - 1); op(ADD, 2, 0); op(DIV, 2, 4)
    op(ADD, 3, 2); op(MOV, dst, 3)


def _protocol_rate(asm, src, dst):
    """dst = protocol_rate(src); temp r0."""
    op, jmp = asm.op, asm.jmp
    mid, big, done = asm.fresh("pr.mid"), asm.fresh("pr.big"), asm.fresh("pr.done")
    jmp(JGEI, src, 0, mid, 5_000_000)
    op(MOV, dst, src); op(RSHI, dst, i=1); jmp(JA, 0, 0, done)
    asm.label(mid)
    jmp(JGTI, src, 0, big, 10_000_000)
    op(MOVI, dst, i=2_500_000); jmp(JA, 0, 0, done)
    asm.label(big)
    op(MOV, dst, src); op(MOVI, 0, i=10_000_000); op(SUB, dst, 0)
    op(MOVI, 0, i=10); op(DIV, dst, 0); op(ADDI, dst, i=2_500_000)
    asm.label(done)


def emit_swap(k):
    """Opcodes 3 (fee on the input) and 4 (fee on the output) share one
    register-allocated body.  The single wide division runs in ``md``; r6-r8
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
    a.call("md"); jmp(JNEI, 5, 0, R, 0)
    op(MOV, 7, 0)                                            # gross
    jmp(JEQI, 7, 0, R, 0); op(LDX, 3, 1, word(2)); jmp(JGE, 7, 3, R)
    op(LDX, 0, 1, word(0)); jmp(JNEI, 0, 0, out2, 3)
    op(LDX, 8, 1, word(5)); op(MOV, 9, 8); op(SUB, 9, 6)     # basis = net, fee = net - paid
    jmp(JA, 0, 0, fee)
    a.label(out2)
    op(MOV, 8, 7); op(LDX, 5, 1, word(6)); _ceil_bn(a, 9, 7, 5)   # basis = gross
    a.label(fee)
    op(LDX, 3, 1, word(6)); _protocol_rate(a, 3, 5)
    _ceil_bn(a, 5, 8, 5)                                     # protocol
    jmp(JGE, 9, 8, R); jmp(JGT, 5, 9, R)                     # fee >= basis, protocol > fee
    op(MOV, 8, 9); op(SUB, 8, 5)                             # lp
    # retained = lp*compound/10^4 with compound <= 10^4, via lp = q*10^4 + r.
    op(MOVI, 4, i=10_000); op(LDX, 0, 1, word(7))
    op(MOV, 3, 8); op(DIV, 3, 4); op(MUL, 3, 0)
    op(MOV, 2, 8); op(MOD, 2, 4); op(MUL, 2, 0); op(DIV, 2, 4); op(ADD, 3, 2)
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
        a.call("md"); jmp(JNEI, 5, 0, R, 0)                  # > u64 rejects, as the kernel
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
        op(LDX, 3, 1, word(6)); jmp(JGT, 3, 2, R)            # delta < min_out
        k.st("delta", 2)
        op(LDX, 3, 1, word(res)); op(MUL, 3, 2)             # lo(delta*res)
        op(LDX, 4, 1, word(dep)); op(LDX, 5, 1, word(5)); op(MUL, 4, 5)   # lo(dep*liq)
        op(SUB, 4, 3); op(DIV, 4, 5)
        op(LDX, 3, 1, word(dep)); op(SUB, 3, 4); k.st("ca" if side == "a" else "cb", 3)
        # other cost <= its deposit because delta <= its share: quotient fits.
        k.ceildiv(other, "delta", ("v", ores), ("v", 5))
        if side == "a":
            jmp(JA, 0, 0, costed)
    a.label(costed)
    for name, dep in (("ca", 1), ("cb", 2)):
        k.ld(2, name); op(LDX, 3, 1, word(dep)); jmp(JGT, 2, 3, R)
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


def emit_pump(k):
    a, R = k.a, k.reject
    op, jmp = a.op, a.jmp
    op(LDX, 2, 1, word(1)); jmp(JLTI, 2, 0, R, 10_000_000)
    op(LDX, 3, 1, word(2)); jmp(JLTI, 3, 0, R, 10_000_000)
    k.const(4, HARD_CAP); jmp(JGT, 3, 4, R)
    lo = a.fresh("p.budget")
    jmp(JGE, 3, 2, lo); op(MOV, 2, 3)                        # budget = min(raised, hard)
    a.label(lo)
    k.st("budget", 2)
    op(MOV, 5, 2); op(MOVI, 0, i=20); op(DIV, 5, 0); op(MOV, 0, 2); op(SUB, 0, 5)
    k.st("net", 0)                                           # net < 2^37
    op(MOV, 6, 0); op(MOVI, 2, i=10_000); op(MUL, 6, 2); op(MOVI, 2, i=10_225); op(DIV, 6, 2)   # raw
    op(MOVI, 9, i=195); op(MOVI, 8, i=30)
    k.ld(7, "net"); op(MOVI, 4, i=10_000)
    for _ in range(2):                                       # one, then q: pump_cost inlined
        keep = a.fresh("p.keep")
        op(MOV, 0, 6); op(MUL, 0, 9); op(ADDI, 0, i=9_999); op(DIV, 0, 4)   # ceil(x*195/10^4)
        op(MOV, 3, 6); op(MUL, 3, 8); op(ADDI, 3, i=9_999); op(DIV, 3, 4)   # ceil(x*30/10^4)
        op(ADD, 0, 3); op(ADD, 0, 6)
        jmp(JGE, 7, 0, keep); op(ADDI, 6, i=-1)
        a.label(keep)
    k.st("q", 6)
    # bought = min(cap, ceil(q*VT/(VS+q)) - 1); the quotient is below VT.
    op(MOV, 2, 6); k.const(3, VS); op(ADD, 2, 3); k.st("den", 2)
    k.ceildiv("c", "q", VT, "den")
    k.ld(2, "c"); op(ADDI, 2, i=-1); k.const(3, BOUGHT_CAP)
    small = a.fresh("p.cap")
    jmp(JGE, 3, 2, small); op(MOV, 2, 3)
    a.label(small)
    k.st("bought", 2)
    # bought <= 7.931e14 < VT, so VS*bought/(VT-bought) < 9e10.
    k.const(3, VT); op(SUB, 3, 2); k.st("den", 3)
    k.muldiv("s", VS, "bought", "den")
    k.ld(2, "s"); op(ADDI, 2, i=1)                           # spent = pump_cost(s + 1)
    op(MOVI, 4, i=10_000); op(MOVI, 5, i=195)
    op(MOV, 6, 2); op(MUL, 6, 5); op(ADDI, 6, i=9_999); op(DIV, 6, 4)
    op(MOV, 3, 2); op(MOVI, 5, i=30); op(MUL, 3, 5); op(ADDI, 3, i=9_999); op(DIV, 3, 4)
    op(ADD, 6, 3); op(ADD, 6, 2)
    k.ld(7, "net"); jmp(JGT, 6, 7, R)
    op(SUB, 7, 6); jmp(JGTI, 7, 0, R, 2)
    k.st("spent", 6)
    op(MOV, 2, 6); op(MOVI, 0, i=19); op(DIV, 2, 0); op(ADD, 2, 6)
    k.ld(3, "budget")
    under = a.fresh("p.used")
    jmp(JGE, 3, 2, under); op(MOV, 2, 3)
    a.label(under)
    k.st("used", 2)
    op(MOV, 4, 2); op(MOVI, 0, i=20); op(DIV, 4, 0); k.st("fee", 4)
    op(SUB, 2, 4); jmp(JNE, 2, 6, R)
    op(LDX, 2, 1, word(1)); k.ld(3, "used"); op(SUB, 2, 3); k.st("rest", 2)
    k.out(["bought", "used", "fee", "spent", "rest"])


def emit_mul_scale_fn(asm):
    """ms: r0 = floor(r2*r3/10^18) for r2, r3 <= 10^18, with 10^9 in r9.
    Both factors split at 10^9; every partial sum fits u64."""
    op = asm.op
    asm.label("ms")
    op(MOV, 4, 3); op(DIV, 4, 9)                             # yh
    op(MOD, 3, 9)                                            # yl
    op(MOV, 5, 2); op(MOD, 5, 9); op(DIV, 2, 9)              # xl, xh
    op(MOV, 0, 5); op(MUL, 0, 3); op(DIV, 0, 9)              # xl*yl / 10^9
    op(MUL, 5, 4); op(ADD, 0, 5)                             # + xl*yh
    op(MOV, 5, 2); op(MUL, 5, 3); op(ADD, 0, 5)              # + xh*yl  (< 2^64)
    op(DIV, 0, 9); op(MUL, 2, 4); op(ADD, 0, 2)              # / 10^9 + xh*yh
    op(EXIT)


def _mul_scale(k, x, y, dst):
    op = k.a.op
    op(MOV, 2, x); op(MOV, 3, y); k.a.call("ms"); op(MOV, dst, 0)


def emit_schedule(k):
    a, R = k.a, k.reject
    op, jmp = a.op, a.jmp
    op(LDX, 2, 1, word(1)); jmp(JGTI, 2, 0, R, 2)            # mode
    op(LDX, 3, 1, word(2)); jmp(JLTI, 3, 0, R, 500_000); jmp(JGTI, 3, 0, R, 890_000_000)
    op(LDX, 4, 1, word(3)); jmp(JGTI, 4, 0, R, 65_535)
    k.const(5, 16_777_215)
    op(LDX, 6, 1, word(8)); jmp(JGT, 6, 5, R)
    op(LDX, 6, 1, word(9)); jmp(JGT, 6, 5, R)
    op(LDX, 5, 1, word(5))                                   # cut
    m2, chk_done = a.fresh("s.m2"), a.fresh("s.chk")
    jmp(JNEI, 2, 0, m2, 1)
    jmp(JEQI, 4, 0, chk_done, 0)                             # periods == 0: product 0
    jmp(JGT, 5, 3, R)                                        # cut > cliff, periods >= 1
    op(MOV, 0, 4); op(MUL, 0, 5); jmp(JGT, 0, 3, R)          # < 2^46
    jmp(JA, 0, 0, chk_done)
    a.label(m2)
    jmp(JNEI, 2, 0, chk_done, 2); jmp(JGTI, 5, 0, R, 10_000)
    a.label(chk_done)
    flat, have = a.fresh("s.flat"), a.fresh("s.base")
    jmp(JEQI, 2, 0, flat, 0)
    op(LDX, 6, 1, word(4)); jmp(JEQI, 6, 0, flat, 0)         # freq == 0
    op(LDX, 7, 1, word(6)); op(LDX, 8, 1, word(7))           # k: r0
    kall, kmin = a.fresh("s.kall"), a.fresh("s.kmin")
    op(MOV, 0, 4); jmp(JGT, 7, 8, kall)
    op(SUB, 8, 7); op(DIV, 8, 6)
    jmp(JGE, 8, 4, kmin); op(MOV, 0, 8)
    a.label(kmin)
    a.label(kall)
    m1 = a.fresh("s.m1")
    jmp(JNEI, 2, 0, m1, 2)
    # mode 2: base = cliff * decay((10^4 - cut)*10^14, k) / 10^18
    op(MOV, 6, 0)                                            # count
    op(MOVI, 7, i=10_000); op(SUB, 7, 5); k.const(8, 100_000_000_000_000); op(MUL, 7, 8)   # factor
    k.const(8, 10**18)                                       # acc
    k.const(9, BILLION)
    loop, even, end, zero = a.fresh("s.loop"), a.fresh("s.even"), a.fresh("s.end"), a.fresh("s.zero")
    a.label(loop)
    jmp(JEQI, 6, 0, end, 0)
    # count > 0 has a set bit left, so a zero factor zeroes acc; zero acc stays zero.
    jmp(JEQI, 7, 0, zero, 0)
    op(MOV, 0, 6); op(ANDI, 0, i=1); jmp(JEQI, 0, 0, even, 0)
    _mul_scale(k, 8, 7, 8)
    jmp(JEQI, 8, 0, end, 0)
    a.label(even)
    op(RSHI, 6, i=1); jmp(JEQI, 6, 0, end, 0)                # the last square is dead
    _mul_scale(k, 7, 7, 7)
    jmp(JA, 0, 0, loop)
    a.label(zero)
    op(MOVI, 8, i=0)
    a.label(end)
    op(LDX, 3, 1, word(2))
    _mul_scale(k, 3, 8, 3)                                   # cliff < 10^9 <= split
    jmp(JA, 0, 0, have)
    a.label(m1)
    op(MUL, 0, 5); op(SUB, 3, 0)                             # cliff - k*cut
    a.label(flat)
    a.label(have)
    k.st("base", 3)
    # variable = ceil(v8^2 * v9 / 10^11); v8^2 = xh*10^11 + xl.
    op(LDX, 2, 1, word(8)); op(MUL, 2, 2); k.const(4, 100_000_000_000)
    op(MOV, 3, 2); op(DIV, 3, 4); op(MOD, 2, 4)
    op(LDX, 5, 1, word(9)); op(MUL, 3, 5); op(MUL, 2, 5)
    k.const(0, 99_999_999_999); op(ADD, 2, 0); op(DIV, 2, 4); op(ADD, 3, 2)
    k.st("var", 3)
    k.ld(6, "base"); op(ADD, 6, 3)
    capped = a.fresh("s.cap")
    jmp(JLTI, 6, 0, capped, 890_000_001); op(MOVI, 6, i=890_000_000)
    a.label(capped)
    k.st("rate", 6)
    protocol_rate(k, "prate", 6)
    k.out(["base", "var", "rate", "prate", 0])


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
