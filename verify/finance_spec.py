"""Z3 specifications of finance opcodes 9-14, transcribed from ``native/finance_reference.py``.

Each kernel is evaluated on zero-extended words at a width where nothing can
wrap on an accepted input unless the reference itself narrows (``_u``): 128
bits for Vesting (a full 64 x 64 product), 192 for Vault Coverage (a sum of
three words; the wider form is the one Z3 decides fastest), and 64 for the others, whose guards bound every intermediate
below 2^64.  On a rejected input only the accept bit is compared.
``test_verify`` checks these terms against the Python reference on fresh
inputs, so a transcription slip or a width that is too narrow is caught
independently of the bytecode proof.
"""
import z3

MAX = (1 << 64) - 1
W = 64


def wide(x):
    return z3.ZeroExt(W - 64, x) if W > 64 else x


def c(n):
    return z3.BitVecVal(n, W)


def at_width(bits):
    """Evaluate a kernel with ``W`` set to ``bits``."""
    def wrap(fn):
        def run(v):
            global W
            W, saved = bits, W
            try:
                return fn(v)
            finally:
                W = saved
        run.__name__ = fn.__name__
        return run
    return wrap


def low(x):
    return z3.Extract(63, 0, x)


def umin(a, b):
    return z3.If(z3.ULE(a, b), a, b)


def flag(cond):
    return z3.If(cond, z3.BitVecVal(1, 64), z3.BitVecVal(0, 64))


ZERO, ONE = z3.BitVecVal(0, 64), z3.BitVecVal(1, 64)


@at_width(128)
def released(v):
    v = [None] + [wide(x) for x in v]
    early = z3.ULT(v[6], v[1])
    k = z3.If(v[2] == 0, v[5], umin(v[5], z3.UDiv(v[6] - v[1], z3.If(v[2] == 0, c(1), v[2]))))
    extra = k * v[4]
    accept = z3.Or(early, z3.ULE(extra, c(MAX) - v[3]))
    return accept, [ONE, z3.If(early, ZERO, low(v[3] + extra)), ZERO, ZERO, ZERO, ZERO]


@at_width(192)
def coverage(v):
    v = [None] + [wide(x) for x in v]
    a, b = v[2] + v[3] + v[4], v[6] + v[7] + v[8]
    return z3.And(z3.ULE(a, v[1]), z3.ULE(b, v[5])), [ONE, low(v[1] - a), low(v[5] - b), ZERO, ZERO, ZERO]


def rent_transition(v):
    v = [None] + [wide(x) for x in v]
    accept = z3.Not(z3.Or(z3.UGT(v[2], c(10_485_760)), z3.UGT(v[4], c(10_485_760)),
                          z3.UGT(v[5], c(4_294_967_295)), v[6] == 0, z3.UGT(v[6], c(2))))
    rate = v[5] * v[6]
    old, new = (v[2] + 128) * rate, (v[4] + 128) * rate
    keep = z3.And(z3.UGT(v[1], c(0)), z3.ULT(v[1], old), v[2] == v[4], z3.ULE(v[3], v[1]))
    return accept, [ONE, low(old), low(new), flag(z3.Or(v[3] == 0, z3.UGE(v[3], new), keep)), ZERO, ZERO]


def budget_fee(v):
    v = [None] + [wide(x) for x in v]
    reject = z3.Or(z3.UGT(v[1], c(1)), z3.UGT(v[2], c(4_294_967_295)), z3.UGT(v[3], c(4_294_967_295)),
                   z3.And(v[1] == 0, v[3] == 0), z3.ULT(v[4], c(32_768)), z3.UGT(v[4], c(262_144)),
                   z3.URem(v[4], c(1024)) != 0, v[6] == 0, z3.UGT(v[6], c(65_535)))
    limit, loaded = umin(v[2], c(1_400_000)), umin(v[3], c(67_108_864))
    scaled = z3.UDiv(wide(low(v[5] * limit + 999_999)), c(1_000_000))
    priority = z3.If(v[1] == 1, v[5], z3.If(z3.UGT(v[5], c(MAX // 1_400_000)), c(MAX), scaled))
    signatures = v[6] * 5000
    fee = z3.If(z3.UGT(priority, c(MAX) - signatures), c(MAX), priority + signatures)
    return z3.Not(reject), [ONE, low(limit), low(loaded), low(priority), low(fee), ZERO]


def leader_priority(v):
    v = [None] + [wide(x) for x in v]
    reject = z3.Or(v[1] == 0, z3.UGT(v[1], c(12)), z3.UGT(v[2], c(16_320)), z3.UGT(v[3], c(16_320)),
                   z3.UGT(v[4], c(16_320)), z3.UGT(v[5], c(64)), z3.UGT(v[7], c(1_400_000)),
                   z3.UGT(v[8], c(67_108_864)))
    checks = v[1] * 720 + v[2] * 2400 + v[3] * 6690 + v[4] * 4800
    pages = z3.If(v[8] == 0, c(1), z3.UDiv(v[8] + 32_767, c(32_768)))
    cost = checks + v[5] * 300 + z3.UDiv(umin(v[6], c(65_535)), c(4)) + v[7] + pages * 8
    signed = v[1] + v[2] + v[3] + v[4]
    reward = umin(wide(low(v[9] + 2500 * signed)), c(1_099_511_627_775))
    return z3.Not(reject), [ONE, low(cost), low(z3.UDiv(reward * 1_000_000, cost + 1)), ZERO, ZERO, ZERO]


def block_capacity(v):
    v = [None] + [wide(x) for x in v]
    reject = z3.Or(z3.UGT(v[1], c(50_000_000)), z3.UGT(v[2], c(50_000_000)), z3.UGT(v[3], c(20_000_000)),
                   z3.UGT(v[4], c(4_294_967_295)), z3.UGT(v[5], c(4_294_967_295)))
    units, size, hot = v[1] + v[4], v[2] + v[5], v[3] + v[4]
    fits = z3.And(z3.ULE(units, c(50_000_000)), z3.ULE(size, c(50_000_000)), z3.ULE(hot, c(20_000_000)))
    return z3.Not(reject), [ONE, flag(fits), low(units), low(size), low(hot), ZERO]


def unknown(v):
    return z3.BoolVal(False), [ZERO] * 6


SPECS = {9: ("Linear Vesting", released), 10: ("Vault Coverage", coverage),
         11: ("Rent Transition", rent_transition), 12: ("Budget Fee", budget_fee),
         13: ("Leader Priority", leader_priority), 14: ("Block Capacity", block_capacity),
         None: ("Unknown opcode", unknown)}


def spec_for(opcode):
    fn = SPECS[opcode][1]
    return lambda op, v: fn(v)
