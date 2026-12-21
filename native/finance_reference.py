"""Independent big-integer semantics for all 14 Rootbit finance opcodes.

Transcribed from the upstream Lean-Rattle decision kernels (``kernels.rt`` at
d9db0597).  ``reference(v)`` takes the ten instruction words [op, v1..v9]
and returns the six output words, or ``None`` for a rejection.  Narrowing
casts truncate to u64, as in the kernels.  Checked against every row of the
official 140,000-case success corpus (see ``test_native_finance_full``).
"""
MAX = (1 << 64) - 1
BILLION = 10**9
MAX_RATE = 890_000_000
SCALE = 10**18


def _u(x):
    return x & MAX


def floor_mul(a, b, d):
    return _u(a * b // d)


def ceil_mul(a, b, d):
    return _u((a * b + d - 1) // d)


def protocol_rate(fee):
    if fee < 5_000_000:
        return fee // 2
    if fee <= 10_000_000:
        return 2_500_000
    return 2_500_000 + (fee - 10_000_000) // 10


def swap(v, charge_input):
    real_in, real_out, net, rate, compound = v[1], v[2], v[5], v[6], v[7]
    if rate < 500_000 or rate > MAX_RATE or compound > 10_000:
        return None
    if v[3] > MAX - real_in or v[4] > MAX - real_out:
        return None
    ein, eout = real_in + v[3], real_out + v[4]
    if ein == 0 or eout == 0:
        return None
    charged = ceil_mul(net, rate, BILLION) if charge_input else 0
    if charged >= net:
        return None
    paid_in = net - charged
    if paid_in > MAX - ein:
        return None
    gross = floor_mul(paid_in, eout, ein + paid_in)
    if gross == 0 or gross >= real_out:
        return None
    basis = net if charge_input else gross
    fee = charged if charge_input else ceil_mul(basis, rate, BILLION)
    protocol = ceil_mul(basis, protocol_rate(rate), BILLION)
    if fee >= basis or protocol > fee:
        return None
    lp = fee - protocol
    retained = floor_mul(lp, compound, 10_000)
    credit = paid_in + retained if charge_input else paid_in
    if credit > MAX - real_in:
        return None
    new_out = real_out - gross if charge_input else real_out - gross + retained
    payout = gross if charge_input else gross - fee
    return (1, payout, real_in + credit, new_out, lp - retained, protocol)


def _shares(deposit, liq, reserve):
    return MAX if reserve == 0 else deposit * liq // reserve


def add_liquidity(v):
    liq = v[5]
    if liq == 0 or (v[3] == 0 and v[4] == 0):
        return None
    a, b = _shares(v[1], liq, v[3]), _shares(v[2], liq, v[4])
    if a > MAX or b > MAX:
        return None
    delta = min(a, b)
    if delta == 0 or delta < v[6]:
        return None
    ca, cb = ceil_mul(delta, v[3], liq), ceil_mul(delta, v[4], liq)
    if ca > v[1] or cb > v[2]:
        return None
    return (1, delta, ca, cb, 0, 0)


def remove_liquidity(v):
    if v[1] == 0 or v[1] > v[4]:
        return None
    a, b = floor_mul(v[1], v[2], v[4]), floor_mul(v[1], v[3], v[4])
    if a < v[5] or b < v[6]:
        return None
    return (1, a, b, 0, 0, 0)


def pump_cost(sol):
    return sol + ceil_mul(sol, 195, 10_000) + ceil_mul(sol, 30, 10_000)


VT, VS, BOUGHT_CAP, HARD_CAP = 1_073_000_000_000_000, 30_000_000_000, 793_100_000_000_000, 91_492_610_144


def pump(raised, hard):
    if raised < 10_000_000 or hard < 10_000_000 or hard > HARD_CAP:
        return None
    budget = min(raised, hard)
    net = budget - budget // 20
    raw = floor_mul(net, 10_000, 10_225)
    one = raw if pump_cost(raw) <= net else raw - 1
    q = one if pump_cost(one) <= net else one - 1
    bought = min(BOUGHT_CAP, ceil_mul(q, VT, VS + q) - 1)
    spent = pump_cost(floor_mul(VS, bought, VT - bought) + 1)
    if spent > net or net - spent > 2:
        return None
    used = min(budget, spent + spent // 19)
    if used - used // 20 != spent:
        return None
    return (1, bought, used, used // 20, spent, raised - used)


def decay(factor, count):
    acc = SCALE
    while count > 0:
        if count % 2 == 1:
            acc = floor_mul(acc, factor, SCALE)
        factor = floor_mul(factor, factor, SCALE)
        count //= 2
    return acc


def schedule(v):
    mode, cliff, periods, freq, cut = v[1], v[2], v[3], v[4], v[5]
    if mode > 2 or cliff < 500_000 or cliff > MAX_RATE or periods > 65_535:
        return None
    if v[8] > 16_777_215 or v[9] > 16_777_215:
        return None
    if mode == 1 and periods * cut > cliff:
        return None
    if mode == 2 and cut > 10_000:
        return None
    if mode == 0 or freq == 0:
        base = cliff
    else:
        k = periods if v[7] < v[6] else min(periods, (v[7] - v[6]) // freq)
        if mode == 1:
            base = cliff - k * cut
        else:
            base = floor_mul(cliff, decay((10_000 - cut) * 100_000_000_000_000, k), SCALE)
    variable = ceil_mul(v[8] * v[8], v[9], 100_000_000_000)
    rate = min(base + variable, MAX_RATE)
    return (1, base, variable, rate, protocol_rate(rate), 0)


def allowance(soft, raised, bps, prior, amount):
    if soft < 10_000_000 or bps == 0 or bps > 10_000:
        return None
    cap = floor_mul(max(raised, soft), bps, 10_000)
    left = cap - min(prior, cap)
    return (1, cap, left, int(amount <= left), 0, 0)


def claim(deposit, total, accepted, purchased):
    if total == 0 or deposit > total or accepted > total:
        return None
    return (1, floor_mul(deposit, purchased, total), floor_mul(deposit, total - accepted, total), 0, 0, 0)


def released(v):
    if v[6] < v[1]:
        return (1, 0, 0, 0, 0, 0)
    k = v[5] if v[2] == 0 else min(v[5], (v[6] - v[1]) // v[2])
    extra = k * v[4]
    if extra > MAX - v[3]:
        return None
    return (1, v[3] + extra, 0, 0, 0, 0)


def coverage(v):
    a, b = v[2] + v[3] + v[4], v[6] + v[7] + v[8]
    if a > v[1] or b > v[5]:
        return None
    return (1, v[1] - a, v[5] - b, 0, 0, 0)


def rent_transition(v):
    if v[2] > 10_485_760 or v[4] > 10_485_760 or v[5] > 4_294_967_295 or v[6] == 0 or v[6] > 2:
        return None
    rate = v[5] * v[6]
    old_min, new_min = (v[2] + 128) * rate, (v[4] + 128) * rate
    keep = v[1] > 0 and v[1] < old_min and v[2] == v[4] and v[3] <= v[1]
    return (1, old_min, new_min, int(v[3] == 0 or v[3] >= new_min or keep), 0, 0)


def budget_fee(v):
    if v[1] > 1 or v[2] > 4_294_967_295 or v[3] > 4_294_967_295 or (v[1] == 0 and v[3] == 0):
        return None
    if v[4] < 32_768 or v[4] > 262_144 or v[4] % 1024 != 0 or v[6] == 0 or v[6] > 65_535:
        return None
    limit, loaded = min(v[2], 1_400_000), min(v[3], 67_108_864)
    if v[1] == 1:
        priority = v[5]
    elif v[5] > MAX // 1_400_000:
        priority = MAX
    else:
        priority = _u(v[5] * limit + 999_999) // 1_000_000
    signatures = v[6] * 5000
    fee = MAX if priority > MAX - signatures else priority + signatures
    return (1, limit, loaded, priority, fee, 0)


def leader_priority(v):
    if (v[1] == 0 or v[1] > 12 or v[2] > 16_320 or v[3] > 16_320 or v[4] > 16_320
            or v[5] > 64 or v[7] > 1_400_000 or v[8] > 67_108_864):
        return None
    checks = v[1] * 720 + v[2] * 2400 + v[3] * 6690 + v[4] * 4800
    pages = 1 if v[8] == 0 else (v[8] + 32_767) // 32_768
    cost = checks + v[5] * 300 + min(v[6], 65_535) // 4 + v[7] + pages * 8
    signed = v[1] + v[2] + v[3] + v[4]
    reward = min(_u(v[9] + 2500 * signed), 1_099_511_627_775)
    return (1, cost, reward * 1_000_000 // (cost + 1), 0, 0, 0)


def block_capacity(v):
    if v[1] > 50_000_000 or v[2] > 50_000_000 or v[3] > 20_000_000 or v[4] > 4_294_967_295 or v[5] > 4_294_967_295:
        return None
    units, size, hot = v[1] + v[4], v[2] + v[5], v[3] + v[4]
    return (1, int(units <= 50_000_000 and size <= 50_000_000 and hot <= 20_000_000), units, size, hot, 0)


def reference(v):
    op = v[0]
    if op == 1:
        return allowance(*v[1:6])
    if op == 2:
        return claim(*v[1:5])
    if op in (3, 4):
        return swap(v, op == 3)
    if op == 5:
        return add_liquidity(v)
    if op == 6:
        return remove_liquidity(v)
    if op == 7:
        return pump(v[1], v[2])
    if op == 8:
        return schedule(v)
    return {9: released, 10: coverage, 11: rent_transition, 12: budget_fee,
            13: leader_priority, 14: block_capacity}.get(op, lambda _: None)(v)
