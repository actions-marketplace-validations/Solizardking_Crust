#!/usr/bin/env python3
"""Random-trace check of Lean's FrontedDebtInv on the Python ports of the Core handlers (gen_liq / gen_trade /
gen_refresh / gen_oracle, each an independent sequential port of the Lean code at f216be7):

    Phi = (realizedPool + U - totalPosPnl - insFronted) * D + sum over open legs of raw * (entry - k_side) >= 0

with U the trace-defined debt: the sum, over the executed mode-0 liquidations of the market, of the uncovered
shortfall sf - min(sf, buffer) (saturation excess is asserted absent). Ops: oracle updates (any move within the
clamp), trades (open / close / hand-off / netted), refreshes, liquidations (mode 0 and mode 1). A failing op
reverts. Also checked at every state, in the form the AnTT proof carries (exact per-side raw sums turn the signed
sum into a market k mass and a sum of raw * entry): (tp + fronted) * D + kL * rawL + kS * rawS <= (rp + U) * D + E.
TARGETED mode (`--targeted`): maxFrontBps 5000/10000, no buffer, oracle moves up to 50%. Each seed opens with a
SCENARIO: a long winner realizes through fronting, then the last short is liquidated bankrupt (mode 0, uncovered
shortfall into U); that winds the market down. Every 40 steps a FLATTEN phase closes legs bilaterally (qty at the
close caps) or liquidates them; a flat market with fronted > 0 must have fronted <= U. Near the end a wind-down
(status 1), after which every oracle update must fail (op 4 requires status 0: so oiL = oiS is needed only while
ACTIVE). Limit: a wound-down market's legs close through the dead-leg clear, which has no Python port, so the
"flat with fronted > 0" state is reached only in ACTIVE markets (rarely); resolve requires a flat market, where the
AnTT side gets the legs-free inequality from `flat-zero`.
Usage: fuzz_debt.py [seeds] [steps] [--targeted]."""
import os, sys, random, copy
HERE = os.path.dirname(os.path.abspath(__file__))
NS = {"__file__": os.path.join(HERE, "gen_liq.py")}
src = open(os.path.join(HERE, "gen_liq.py")).read(); exec(src[:src.index("out = [")], NS)
src = open(os.path.join(HERE, "gen_trade.py")).read(); exec(src[src.index("MAX_PRICE, MAX_MKT_NOTIONAL"):src.index("def mkt(")], NS)
src = open(os.path.join(HERE, "gen_oracle.py")).read(); OR = {"__file__": os.path.join(HERE, "gen_oracle.py")}
exec(src[:src.index("def mk_mkt(")], OR)
g = lambda n: NS[n]
u8, u16, u64, g8, g16, g64, key, gkey = g("u8"), g("u16"), g("u64"), g("g8"), g("g16"), g("g64"), g("key"), g("gkey")
LBf, Fail, chk_add, chk_sub, muldiv, muldivceilsat, muldivsat = g("LBf"), g("Fail"), g("chk_add"), g("chk_sub"), g("muldiv"), g("muldivceilsat"), g("muldivsat")
POS, KS, BPS, M64 = g("POS"), g("KS"), g("BPS"), g("M64")
D, M, T, MINT, V, CORE = g("D"), g("M"), g("T"), g("MINT"), g("V"), g("CORE")
DP = POS * KS
AUTH = 99
LOG = {"uncov": 0, "sat": 0}

def credit_market(d, m, x): return NS["credit_market"](d, m, x)
def settle_full(d, m, f, lp, slot, ab):
    """settleAndRefreshLeg with the complete realizeWinnerPnl (realizedPool path and the fronting path)"""
    side, rawB = g8(f, lp + 1), g64(f, lp + 48); pos = g64(f, lp + 64); sf = 0
    if side != 0 and rawB > 0:
        kSide = g64(m, 256 if side == 1 else 264); entry = g64(f, lp + 56)
        if kSide > entry:
            if rawB * (kSide - entry) // DP > M64: LOG["sat"] += 1
            raw_gain = muldivsat(rawB, kSide - entry, DP)
            cur = g64(m, 192); room = min(M64 - pos, M64 - cur); gain = min(raw_gain, room)
            u64(m, 192, cur + gain); pos += gain
        elif entry > kSide:
            if -(-rawB * (entry - kSide) // DP) > M64: LOG["sat"] += 1
            loss = muldivceilsat(rawB, entry - kSide, DP)
            burned = min(loss, pos); pos1 = pos - burned
            if burned > 0: u64(m, 192, chk_sub(g64(m, 192), burned))
            rem1 = loss - burned; fc = g64(f, 88); fd = min(rem1, fc)
            if fd > 0: u64(f, 88, fc - fd)
            rem2 = rem1 - fd; ll = g64(f, lp + 96); ld = min(rem2, ll)
            if ld > 0: u64(f, lp + 96, ll - ld); u64(f, 16, chk_sub(g64(f, 16), ld))
            s = rem2 - ld
            if s > 0:
                if not ab: raise Fail(107)
                buf = g64(m, 400); c = min(s, buf)
                if c > 0:
                    u64(m, 400, buf - c); u64(d, 128, chk_sub(g64(d, 128), c)); u64(m, 456, (g64(m, 456) + c) & M64)
                    credit_market(d, m, c)
                LOG["pending_uncov"] = LOG.get("pending_uncov", 0) + (s - c)
            cd = fd + ld
            if cd > 0: u64(d, 96, chk_sub(g64(d, 96), cd)); credit_market(d, m, cd)
            if s > 0 and g8(m, 4) == 0 and g64(m, 400) == 0: u8(m, 4, 1)
            pos = pos1; sf = s
        u64(f, lp + 56, kSide)
    if pos != 0 and g8(m, 4) == 0:
        rp, tp = g64(m, 176), g64(m, 192)
        if rp >= tp and tp > 0:
            u64(m, 176, chk_sub(rp, pos)); u64(d, 112, chk_sub(g64(d, 112), pos)); u64(f, 88, chk_add(g64(f, 88), pos))
            u64(d, 96, chk_add(g64(d, 96), pos)); u64(m, 192, chk_sub(tp, pos)); pos = 0
        else:
            mfb = g16(m, 6)
            if mfb > 0 and tp > 0:
                ins, fr = g64(m, 184), g64(m, 360)
                nav = M64 if ins > M64 - fr else ins + fr
                capIns = nav if mfb == BPS else muldiv(nav, mfb, BPS)
                avail = (capIns - fr if capIns - fr < ins else ins) if capIns > fr else 0
                tot = chk_add(rp, avail)
                if tot >= tp and pos <= tp:
                    fromR = min(pos, rp); fromI = pos - fromR
                    if fromR > 0: u64(m, 176, rp - fromR); u64(d, 112, chk_sub(g64(d, 112), fromR))
                    if fromI > 0:
                        u64(m, 184, chk_sub(ins, fromI)); u64(d, 104, chk_sub(g64(d, 104), fromI))
                        u64(m, 360, chk_add(fr, fromI)); u64(m, 440, (g64(m, 440) + fromI) & M64)
                        LOG["fronted"] = LOG.get("fronted", 0) + 1
                    u64(f, 88, chk_add(g64(f, 88), pos)); u64(d, 96, chk_add(g64(d, 96), pos)); u64(m, 192, chk_sub(tp, pos)); pos = 0
    u64(f, lp + 64, pos)
    NS["sync"](m, f, lp, slot)
    return sf
NS["settle_and_refresh"] = settle_full

def refresh_op(accts, Fk, slot):
    d, m, f = accts[D][1], accts[M][1], accts[Fk][1]
    j = NS["find_leg"](f, g64(m, 8)); NS["req"](j < 8, 125); lp = LBf(j)
    settle_full(d, m, f, lp, slot, False)
    if g8(f, lp) != 0 and g8(f, lp + 1) == 0 and g64(f, lp + 48) == 0 and g64(f, lp + 64) == 0 and g64(f, lp + 96) == 0:
        f[lp:lp + 104] = bytes(104)

PF = [20, 22, 24, 26]; OWN = {20: 21, 22: 23, 24: 25, 26: 27}
def genesis(rng):
    caps = {p: rng.choice([2_000_000, 5_000_000, 20_000_000, 100_000_000]) for p in PF}
    C = sum(caps.values()); I = rng.choice([0, 1_000_000, 10_000_000]); B = rng.choice([0, 500_000, 5_000_000]); R = 0
    d = NS["mk_dex"](C, I, R, B)
    m = NS["mk_mkt"](0, 2**62, 0, 0, 0, 0, B, 0)
    u64(m, 256, 2**62); u64(m, 264, 2**62); u64(m, 176, 0); u64(m, 184, I); u64(m, 192, 0); u64(m, 400, B)
    u16(m, 6, rng.choice([0, 2500, 5000, 10000])); key(m, 48, AUTH)
    u64(m, 152, 10); u64(m, 168, 10**12); u64(m, 160, 1000); u64(m, 112, 10**6); u64(m, 344, 0)
    accts = {D: (CORE, d), M: (CORE, m), T: (0, NS["tok165"](MINT, 0, 0)), V: (0, NS["tok165"](MINT, 0, C + I + B)), MINT: (0, NS["mint82"]())}
    for p in PF: accts[p] = (CORE, NS["mk_pfl"](OWN[p], caps[p], 0, 0, 0, []))
    return accts

def eform(accts, U):
    m = accts[M][1]; E = 0
    for p in PF:
        f = accts[p][1]
        for i in range(8):
            lp = LBf(i)
            if g8(f, lp) == 0 or g8(f, lp + 1) == 0: continue
            E += g64(f, lp + 48) * g64(f, lp + 56)
    lhs = (g64(m, 192) + g64(m, 360)) * DP + g64(m, 256) * g64(m, 224) + g64(m, 264) * g64(m, 232)
    return lhs <= (g64(m, 176) + U) * DP + E

def legraw(accts, p, s):
    f = accts[p][1]; r = 0
    for i in range(8):
        lp = LBf(i)
        if g8(f, lp) != 0 and g8(f, lp + 1) == s: r += g64(f, lp + 48)
    return r

def sides(accts):
    out = {1: [], 2: []}
    for p in PF:
        f = accts[p][1]
        for i in range(8):
            lp = LBf(i)
            if g8(f, lp) != 0 and g8(f, lp + 1) in (1, 2) and g64(f, lp + 48) > 0: out[g8(f, lp + 1)].append(p)
    return out

def phi(accts, U):
    m = accts[M][1]; debt = 0; raws = {1: 0, 2: 0}
    for p in PF:
        f = accts[p][1]
        for i in range(8):
            lp = LBf(i)
            if g8(f, lp) == 0 or g8(f, lp + 1) == 0: continue
            s = g8(f, lp + 1); raw = g64(f, lp + 48); k = g64(m, 256 if s == 1 else 264)
            debt += raw * (g64(f, lp + 56) - k); raws[s] += raw
    rp, tp, fr = g64(m, 176), g64(m, 192), g64(m, 360)
    return (rp + U - tp - fr) * DP + debt, raws

TARGETED = "--targeted" in sys.argv
def run(seed, steps):
    rng = random.Random(seed); accts = genesis(rng); slot = 401; U = 0; stats = {}
    if TARGETED: u16(accts[M][1], 6, rng.choice([5000, 10000])); u64(accts[M][1], 160, 5000); u64(accts[M][1], 400, 0)
    for step in range(steps):
        op = rng.choice(["oracle", "oracle", "open", "open", "close", "hand", "net", "refresh", "liq0", "liq1"])
        if TARGETED and step % 40 >= 30: op = rng.choice(["flatten", "flatten", "liq0", "liq1", "refresh"])
        if TARGETED and step % 40 == 20: op = "scenario"
        if TARGETED and step < 2: op = "oracle"
        if TARGETED and step == 2: op = "scenario"
        if TARGETED and step == steps - 5: op = "winddown"
        if TARGETED and step > steps - 5: op = "oracle"
        save = copy.deepcopy(accts); LOG["pending_uncov"] = 0
        m = accts[M][1]; mark = g64(m, 80)
        try:
            if op == "winddown":
                m[4] = 1
            elif op == "oracle":
                slot += rng.choice([1, 2, 5]); u64(m, 88, g64(m, 88))
                mv = rng.randint(-mark // 10, mark // 10) if not TARGETED else rng.randint(-mark // 2, mark // 2)
                st0 = m[4]
                OR["oracle"](m, slot, 50_000_000 if (TARGETED and step < 2) else max(1, mark + mv), 0, 0, AUTH)
                if st0 != 0: return ("ORACLE-IN-WINDDOWN", seed, step, op, None, U, None, stats)
            elif op == "scenario":
                # a winner realizes through fronting, then the last loser goes bankrupt (mode 0, ADL hits the winners)
                sd = sides(accts)
                if sd[1] or sd[2]: raise Fail(0)
                a, b = rng.sample(PF, 2); keys = [D, M, a, OWN[a], b, OWN[b]]
                NS["trade"](accts, keys, 0, rng.choice([10_000, 50_000, 200_000]), mark, slot)
                for _ in range(rng.choice([1, 2, 3])):
                    slot += 1; mk = g64(m, 80)
                    OR["oracle"](m, slot, mk + mk // 5, 0, 0, AUTH)
                refresh_op(accts, a, slot)
                NS["F"] = b; NS["L"] = a; NS["LO"] = OWN[a]
                NS["liquidate"](accts, [D, M, b, T, MINT, V, 0, M], [OWN[a]], 0, 0, slot)
                U += LOG["pending_uncov"]; LOG["pending_uncov"] = 0
                # the bankrupt loss winds the market down; the winner's leg is then closed at the wind-down price
                save2 = copy.deepcopy(accts)
                try:
                    NS["F"] = a; NS["L"] = b; NS["LO"] = OWN[b]
                    NS["liquidate"](accts, [D, M, a, T, MINT, V, 0, M], [OWN[b]], 0, 0, slot)
                except Fail:
                    accts = save2
            elif op == "flatten":
                sd = sides(accts)
                if sd[1] and sd[2]:
                    a, b = rng.choice(sd[1]), rng.choice(sd[2])
                    keys = [D, M, a, OWN[a], b, OWN[b]]
                    q = min(legraw(accts, a, 1), legraw(accts, b, 2))
                    for qq in (q, q // 2, q // 10):
                        try:
                            NS["trade"](accts, keys, 1, max(1, qq), mark, slot); break
                        except Fail: pass
                    else: raise Fail(103)
                elif sd[1] or sd[2]:
                    a = rng.choice(sd[1] or sd[2]); b = rng.choice([p for p in PF if p != a])
                    NS["F"] = a; NS["L"] = b; NS["LO"] = OWN[b]
                    NS["liquidate"](accts, [D, M, a, T, MINT, V, 0, M], [OWN[b]], 0, 0, slot)
            else:
                a, b = rng.sample(PF, 2)
                keys = [D, M, a, OWN[a], b, OWN[b]]
                qty = rng.choice([10_000, 100_000, 1_000_000, 5_000_000, 20_000_000])
                ex = mark + rng.randint(-mark // 200, mark // 200)
                if op == "open": NS["trade"](accts, keys, 0, qty, ex, slot)
                elif op == "close": NS["trade"](accts, keys, 1, qty, ex, slot)
                elif op == "hand": NS["trade"](accts, keys, rng.choice([2, 3]), qty, ex, slot)
                elif op == "net": NS["trade"](accts, keys, 4, qty, ex, slot)
                elif op == "refresh": refresh_op(accts, a, slot)
                else:
                    NS["F"] = a; NS["L"] = b; NS["LO"] = OWN[b]
                    mode = 0 if op == "liq0" else 1
                    ixk = [D, M, a, T, MINT, V, 0, M] if mode == 0 else [D, M, a, T, MINT, V, 0, b, OWN[b], M]
                    NS["liquidate"](accts, ixk, [OWN[b]], mode, rng.choice([0, qty]), slot)
            U += LOG["pending_uncov"]; stats[op] = stats.get(op, 0) + 1
        except (Fail, KeyError, struct_error) as e:
            accts = save
        except Exception as e:
            if "fixture" in str(e) or isinstance(e, (AssertionError,)): raise
            accts = save
        P, raws = phi(accts, U); mm = accts[M][1]
        bal = (g64(mm, 208) == g64(mm, 216), raws[1] == g64(mm, 224), raws[2] == g64(mm, 232))
        if not all(bal):
            LOG["unbal"] = LOG.get("unbal", 0) + 1
            if mm[4] == 0 and not bal[0]: LOG["unbal_active_oi"] = LOG.get("unbal_active_oi", 0) + 1
            if not (bal[1] and bal[2]): return ("RAW-SUM-MISMATCH", seed, step, op, None, U, bal, stats)
        if not (g64(mm, 176) == 0 or g64(mm, 360) == 0): LOG["mutex"] = LOG.get("mutex", 0) + 1
        if raws[1] == 0 and raws[2] == 0:
            LOG["flat"] = LOG.get("flat", 0) + 1
            if g64(mm, 360) > U: return ("FRONTED>U", seed, step, op, g64(mm, 360), U, bal, stats)
            if g64(mm, 360) > 0: LOG["flat_fronted"] = LOG.get("flat_fronted", 0) + 1
        if P < 0:
            return ("FAIL", seed, step, op, P, U, bal, stats)
        if all(bal) and not eform(accts, U):
            return ("EFORM-FAIL", seed, step, op, None, U, bal, stats)
    return ("ok", seed, steps, None, None, U, None, stats)

import struct; struct_error = struct.error
if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    seeds = int(args[0]) if len(args) > 0 else 200; steps = int(args[1]) if len(args) > 1 else 300
    tot = {}; fails = 0; Us = 0
    for s in range(seeds):
        r = run(s, steps)
        for k, v in r[7].items(): tot[k] = tot.get(k, 0) + v
        if r[0] != "ok": fails += 1; print(r)
        if r[5]: Us += 1
        if fails >= 5: break
    print("successful ops:", tot, "runs with U>0:", Us, "fronting realizes:", LOG.get("fronted", 0), "saturations:", LOG["sat"], "fails:", fails,
          "unbalanced states:", LOG.get("unbal", 0), "mutex breaks:", LOG.get("mutex", 0), "flat states:", LOG.get("flat", 0),
          "flat states with fronted > 0 (fronted <= U checked):", LOG.get("flat_fronted", 0),
          "OI unbalanced while ACTIVE:", LOG.get("unbal_active_oi", 0))
