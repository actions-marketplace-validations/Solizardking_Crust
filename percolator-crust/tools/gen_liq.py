#!/usr/bin/env python3
"""Writes src/LiqFx.antt: fixtures for Core op 12 Liquidate (both modes). Accounts are laid out with Python
struct at the Layout.lean offsets; the expected post-state bytes are computed HERE by following
TradeAndLiqOps.lean `handleLiquidate` and the Kernels.lean helpers it calls (settleAndRefreshLeg with
writeOffShortfall, checkAllLegsFreshLoop / verifyLegMktFresh, findOrAllocLegSlot, creditLegRaw,
requirePortfolioIm, closeSingleLegSide, proportionalOiForRawU64, deriveAdlU64, debitLegRaw,
syncLegMargins, freeLegIfEmpty) and SPL TransferChecked, sequentially, independently of the AnTT model."""
import struct, os
HERE = os.path.dirname(os.path.abspath(__file__))
M64 = 2**64 - 1
TOKEN = 0xa900ff7e85f58c3a91375b5fed85b41cac79ebce46e1cbd993a165d7e1f6dd06
def u8(b, o, v): b[o] = v
def u16(b, o, v): struct.pack_into("<H", b, o, v)
def u32(b, o, v): struct.pack_into("<I", b, o, v)
def u64(b, o, v): struct.pack_into("<Q", b, o, v)
def g8(b, o): return b[o]
def g16(b, o): return struct.unpack_from("<H", b, o)[0]
def g64(b, o): return struct.unpack_from("<Q", b, o)[0]
def gkey(b, o): return int.from_bytes(b[o:o+32], "little")
def key(b, o, k): b[o:o+32] = int(k).to_bytes(32, "little")
class Fail(Exception):
    def __init__(self, code): self.code = code
OVF = 0x600000000 if False else None
def chk_add(a, b):
    if a + b > M64: raise Fail("ovf")
    return a + b
def chk_sub(a, b):
    if b > a: raise Fail("ovf")
    return a - b
def req(c, code):
    if not c: raise Fail(code)
def muldiv(a, b, d):
    if d == 0: raise Fail("div0")
    if a == 0 or b == 0: return 0
    q = a * b // d
    if q > M64: raise Fail("ovf")
    return q
def muldivceil(a, b, d):
    if d == 0: raise Fail("div0")
    if a == 0 or b == 0: return 0
    q = muldiv(a, b, d)
    return q if (a * b) % d == 0 else chk_add(q, 1)
def mulhi(a, b): return (a * b) >> 64
def muldivsat(a, b, d): return M64 if mulhi(a, b) >= d else muldiv(a, b, d)
def muldivceilsat(a, b, d):
    if mulhi(a, b) >= d: return M64
    q = muldiv(a, b, d)
    if q == M64: return M64
    return q if (a * b) % d == 0 else q + 1
POS, KS, BPS = 1_000_000, 10_000, 10_000
ADL_ONE, ADL_MIN, K_ZERO = 1_000_000_000, 1_000_000, 2**62
def effqty(rawB, oi, raw):
    if raw == 0: return 0
    if oi >= raw: return rawB
    return muldivceil(rawB, oi, raw)
def closecap(rawB, oi, raw):
    if raw == 0: return 0
    if oi >= raw: return rawB
    return muldiv(rawB, oi, raw)
def adldust(eff, oi, raw): return 0 if (raw == 0 or oi >= raw or eff == 0) else (eff - 1) // 2_000_000 + 1
def mreq(eff, mark, bps): return 0 if eff == 0 else muldivceil(muldivceil(eff, mark, POS), bps, BPS)
def marg(eff, oi, raw, mark, bps, floor):
    if eff == 0: return 0
    r = chk_add(mreq(eff, mark, bps), adldust(eff, oi, raw))
    return floor if r < floor else r
def derive_adl(oi, raw):
    if raw == 0 or oi >= raw: return ADL_ONE
    return muldiv(ADL_ONE, oi, raw)
def prop_oi(rc, oi, raw):
    if oi == 0 or raw == 0: return 0
    if oi == raw: return rc if rc < oi else oi
    c = muldivceil(rc, oi, raw); c1 = 1 if c == 0 else c
    return c1 if c1 < oi else oi

D, M, F, T, MINT, V, L, LO = 10, 11, 12, 13, 14, 15, 16, 17
CORE = 102
def LBf(i): return 144 + i * 104
SIDE_OFF = lambda side: (208, 224, 240, 256) if side == 1 else (216, 232, 248, 264)

def credit_market(d, m, x):
    fr = g64(m, 360); repay = x if x < fr else fr
    if repay > 0:
        u64(m, 360, fr - repay); u64(m, 184, chk_add(g64(m, 184), repay)); u64(d, 104, chk_add(g64(d, 104), repay))
        u64(m, 448, (g64(m, 448) + repay) & M64)
    toR = x - repay
    if toR > 0: u64(m, 176, chk_add(g64(m, 176), toR)); u64(d, 112, chk_add(g64(d, 112), toR))

def sync(m, f, lp, slot):
    oldMm, oldIm = g64(f, lp + 72), g64(f, lp + 80)
    side, rawB = g8(f, lp + 1), g64(f, lp + 48)
    act = side != 0 and rawB > 0; isLong = side == 1
    oi, raw = g64(m, 208 if isLong else 216), g64(m, 224 if isLong else 232)
    eff = effqty(rawB, oi, raw) if act else 0
    mark, minMm = g64(m, 80), g64(m, 296)
    nmm0 = marg(eff, oi, raw, mark, g64(m, 136), minMm); nim0 = marg(eff, oi, raw, mark, g64(m, 128), minMm)
    nmm = minMm if act and nmm0 < minMm else nmm0; nim = minMm if act and nim0 < minMm else nim0
    tmm, tim = g64(f, 96), g64(f, 104)
    u64(f, 96, chk_add(tmm - oldMm if tmm >= oldMm else 0, nmm)); u64(f, 104, chk_add(tim - oldIm if tim >= oldIm else 0, nim))
    u64(f, lp + 72, nmm); u64(f, lp + 80, nim); u64(f, lp + 88, slot); u8(f, lp + 2, 0); u8(f, lp + 3, 1 if g64(m, 88) == slot else 0)
    old = g64(f, lp + 96)
    if old > nmm:
        rel = old - nmm; u64(f, lp + 96, nmm); u64(f, 16, chk_sub(g64(f, 16), rel)); u64(f, 88, chk_add(g64(f, 88), rel))
    elif nmm > old:
        need = nmm - old; fc = g64(f, 88); top = need if need < fc else fc
        if top > 0: u64(f, 88, fc - top); u64(f, 16, chk_add(g64(f, 16), top)); u64(f, lp + 96, old + top)

def settle_and_refresh(d, m, f, lp, slot, allow_bankrupt):
    side, rawB = g8(f, lp + 1), g64(f, lp + 48)
    pos = g64(f, lp + 64); sf = 0
    if side != 0 and rawB > 0:
        kSide = g64(m, 256 if side == 1 else 264); entry = g64(f, lp + 56)
        if kSide > entry:
            raw_gain = muldivsat(rawB, kSide - entry, POS * KS)
            cur = g64(m, 192); room = min(M64 - pos, M64 - cur)
            gain = raw_gain if raw_gain < room else room
            u64(m, 192, cur + gain); pos = pos + gain
        elif entry > kSide:
            loss = muldivceilsat(rawB, entry - kSide, POS * KS)
            burned = loss if loss < pos else pos; pos1 = pos - burned
            if burned > 0: u64(m, 192, chk_sub(g64(m, 192), burned))
            rem1 = loss - burned; fc = g64(f, 88); fd = rem1 if rem1 < fc else fc
            if fd > 0: u64(f, 88, fc - fd)
            rem2 = rem1 - fd; ll = g64(f, lp + 96); ld = rem2 if rem2 < ll else ll
            if ld > 0: u64(f, lp + 96, ll - ld); u64(f, 16, chk_sub(g64(f, 16), ld))
            s = rem2 - ld
            if s > 0:   # writeOffShortfall
                if not allow_bankrupt: raise Fail(107)
                buf = g64(m, 400); c = s if s < buf else buf
                if c > 0:
                    u64(m, 400, buf - c); u64(d, 128, chk_sub(g64(d, 128), c)); u64(m, 456, (g64(m, 456) + c) & M64)
                    credit_market(d, m, c)
            cd = fd + ld
            if cd > 0:
                u64(d, 96, chk_sub(g64(d, 96), cd)); credit_market(d, m, cd)
            if s > 0 and g8(m, 4) == 0 and g64(m, 400) == 0: u8(m, 4, 1)
            pos = pos1; sf = s
        u64(f, lp + 56, kSide)
    # realizeWinnerPnl (only the realizedPool path is exercised here; pos is 0 in these fixtures)
    if pos != 0 and g8(m, 4) == 0:
        rp, tp = g64(m, 176), g64(m, 192)
        if rp >= tp and tp > 0:
            u64(m, 176, chk_sub(rp, pos)); u64(d, 112, chk_sub(g64(d, 112), pos)); u64(f, 88, chk_add(g64(f, 88), pos))
            u64(d, 96, chk_add(g64(d, 96), pos)); u64(m, 192, chk_sub(tp, pos)); pos = 0
        else:
            raise Exception("fixture does not exercise fronting")
    u64(f, lp + 64, pos)
    sync(m, f, lp, slot)
    return sf

def find_leg(f, mid):
    for i in range(8):
        lp = LBf(i)
        if g8(f, lp) != 0 and g64(f, lp + 8) == mid: return i
    return 8

def verify_fresh(accts, f, mkts, slot, require_locked):
    for i in range(8):
        lp = LBf(i)
        if g8(f, lp) == 0 or g8(f, lp + 1) == 0: continue
        req(g64(f, lp + 88) == slot, 122)
        if require_locked: req(g8(f, lp + 2) == 0 and g64(f, lp + 96) >= g64(f, lp + 72), 107)
        mk = gkey(f, lp + 16)
        req(mk in mkts, 122)
        owner, m = accts[mk]
        req(owner == CORE, "illegalOwner"); req(len(m) == 464, "invalidAccountData"); req(struct.unpack_from("<I", m, 0)[0] == 0x50544B4D, 100)
        side = g8(f, lp + 1); kSide = g64(m, 256 if side == 1 else 264); entry = g64(f, lp + 56); bk = g8(f, lp + 2)
        if bk == 0 or require_locked:
            req(bk == 0, 107); req(entry == kSide, 122); req(g64(m, 88) != slot or g8(f, lp + 3) == 1, 122)
            rawB = g64(f, lp + 48); isL = side == 1
            oi, raw = g64(m, 208 if isL else 216), g64(m, 224 if isL else 232)
            eff = effqty(rawB, oi, raw); minMm = g64(m, 296); mark = g64(m, 80)
            e0 = marg(eff, oi, raw, mark, g64(m, 136), minMm); e = minMm if rawB > 0 and e0 < minMm else e0
            req(g64(f, lp + 72) == e, 122)
            if require_locked:
                i0 = marg(eff, oi, raw, mark, g64(m, 128), minMm); ie = minMm if rawB > 0 and i0 < minMm else i0
                req(g64(f, lp + 80) == ie, 122)
        else:
            req(entry > kSide, 122)
            loss = muldivceilsat(g64(f, lp + 48), entry - kSide, POS * KS)
            a = chk_add(chk_add(g64(f, lp + 64), g64(f, 88)), g64(f, lp + 96)); req(loss > a, 122)

def close_single_wd(m, side, rc):
    oo, ro, ao, _ = SIDE_OFF(side)
    oi, r = g64(m, oo), g64(m, ro)
    r2 = chk_sub(r, rc)
    red = 0 if (oi == 0 or r == 0) else (oi if rc == r else muldiv(rc, oi, r))
    oi2 = chk_sub(oi, red)
    u64(m, oo, oi2); u64(m, ro, r2); u64(m, ao, derive_adl(oi2, r2))

def liquidate(accts, ixkeys, signers, mode, qty, slot):
    d, m, f = accts[D][1], accts[M][1], accts[F][1]
    req(mode <= 1, 103)
    req(g8(m, 4) == 0, 101)
    last = g64(m, 88); age = slot - last if slot >= last else 0; req(age <= g64(m, 112), 106)
    mid = g64(m, 8); j = find_leg(f, mid); req(j < 8, 125); lp = LBf(j)
    req(gkey(f, lp + 16) == M, 110)
    side, rawB = g8(f, lp + 1), g64(f, lp + 48); req(side != 0 and rawB > 0, 121)
    oo, ro, ao, ko = SIDE_OFF(side)
    req(g64(m, oo) > 0, 115)
    sf = settle_and_refresh(d, m, f, lp, slot, mode == 0)
    freeCap, legLock, legMm, pos = g64(f, 88), g64(f, lp + 96), g64(f, lp + 72), g64(f, lp + 64)
    rc = rawB if (sf > 0 or (freeCap == 0 and legLock == 0) or qty == 0 or qty >= rawB) else qty
    rem = rawB - rc
    mkts = [M] + [k for k in ixkeys[(9 if mode == 1 else 7):]]
    verify_fresh(accts, f, mkts, slot, False)
    avail = chk_add(freeCap, legLock); eq = chk_add(avail, pos)
    req(sf > 0 or eq < legMm, 116); req(mode == 1 or sf > 0, 103)
    mark = g64(m, 80)
    ceff = effqty(rc, g64(m, oo), g64(m, ro)); notional = muldivceil(ceff, mark, POS)
    maxFee = muldiv(notional, g64(m, 144), BPS); fee = maxFee if maxFee < avail else avail
    if rem > 0:
        oi, rs = g64(m, oo), g64(m, ro); minMm = g64(m, 296)
        reff = effqty(rem, oi, rs); rcap = closecap(rem, oi, rs); rmm = marg(reff, oi, rs, mark, g64(m, 136), minMm)
        pa = avail - fee; pe = chk_add(pa, pos)
        req(rcap > 0 and reff > 0 and pa > 0 and pe >= rmm and rmm >= minMm, 103)
    if fee > 0:
        ff = fee if fee < freeCap else freeCap; fl = fee - ff
        if ff > 0: u64(f, 88, freeCap - ff)
        if fl > 0: u64(f, lp + 96, legLock - fl); u64(f, 16, chk_sub(g64(f, 16), fl))
        u64(d, 96, chk_sub(g64(d, 96), fee)); u64(d, 88, chk_sub(g64(d, 88), fee))
        # TransferChecked from the vault to liqTok, signed by the vault PDA
        vt, lt = accts[V][1], accts[T][1]
        u64(vt, 64, chk_sub(g64(vt, 64), fee)); u64(lt, 64, chk_add(g64(lt, 64), fee))
    if mode == 1:
        req(sf == 0, 107)
        lf = accts[L][1]
        req(LO in signers, "missingRequiredSignature"); req(gkey(lf, 24) == D, 127); req(gkey(lf, 56) == LO, 111)
        req(g64(m, oo) > 0, 115)
        e = find_leg(lf, mid)
        if e < 8:
            req(gkey(lf, LBf(e) + 16) == M, 110); k = e
        else:
            k = next((i for i in range(8) if g8(lf, LBf(i)) == 0), 8); req(k < 8, 124)
            q = LBf(k)
            u8(lf, q, 1); u8(lf, q + 1, 0); u64(lf, q + 8, mid); key(lf, q + 16, M); u64(lf, q + 48, 0); u64(lf, q + 56, K_ZERO)
            u64(lf, q + 64, 0); u64(lf, q + 72, 0); u64(lf, q + 80, 0); u64(lf, q + 88, 0); u64(lf, q + 96, 0)
        q = LBf(k); ls = g8(lf, q + 1); req(ls == 0 or ls == side, 121)
        settle_and_refresh(d, m, lf, q, slot, False)
        if g8(lf, q + 1) == 0:
            u8(lf, q + 1, side); u64(lf, q + 56, g64(m, ko)); u64(m, 288, chk_add(g64(m, 288), 1))
        u64(lf, q + 48, chk_add(g64(lf, q + 48), rc))
        sync(m, lf, q, slot)
        verify_fresh(accts, lf, mkts, slot, True)
        req(chk_add(g64(lf, 88), g64(lf, 16)) >= g64(lf, 104), 107)
    else:
        if g8(m, 4) == 1:
            close_single_wd(m, side, rc)
        else:
            oiL, oiS, rL, rS = g64(m, 208), g64(m, 216), g64(m, 224), g64(m, 232)
            minOi = min(oiL, oiS); oiSide = oiL if side == 1 else oiS; rawSide = rL if side == 1 else rS
            eff = min(prop_oi(rc, oiSide, rawSide), minOi)
            rL2 = chk_sub(rL, rc if side == 1 else 0); rS2 = chk_sub(rS, rc if side == 2 else 0)
            remOi = minOi - eff; same = rL2 if side == 1 else rS2
            aL, aS = derive_adl(remOi, rL2), derive_adl(remOi, rS2)
            below = (eff == minOi and same > 0) or (eff < minOi and ((rL2 > 0 and aL < ADL_MIN) or (rS2 > 0 and aS < ADL_MIN)))
            if below:
                u8(m, 4, 1); close_single_wd(m, side, rc)
            else:
                oiL2, oiS2 = oiL - eff, oiS - eff
                req(oiL2 <= rL2 and oiS2 <= rS2, 103)
                u64(m, 208, oiL2); u64(m, 216, oiS2); u64(m, 224, rL2); u64(m, 232, rS2)
                u64(m, 240, derive_adl(oiL2, rL2)); u64(m, 248, derive_adl(oiS2, rS2))
    # debitLegRaw + freeLegIfEmpty
    rRem = g64(f, lp + 48) - rc; u64(f, lp + 48, rRem)
    if rRem == 0:
        u8(f, lp + 1, 0); u64(m, 288, chk_sub(g64(m, 288), 1))
    sync(m, f, lp, slot)
    if g8(f, lp) != 0 and g8(f, lp + 1) == 0 and g64(f, lp + 48) == 0 and g64(f, lp + 64) == 0 and g64(f, lp + 96) == 0:
        f[lp:lp + 104] = bytes(104)
    return fee

def mk_dex(C, I, R, B):
    b = bytearray(136); u32(b, 0, 0x58454450); u8(b, 6, 6); key(b, 8, MINT); key(b, 40, V)
    u64(b, 88, C + I + R + B); u64(b, 96, C); u64(b, 104, I); u64(b, 112, R); u64(b, 128, B); return b
def mk_mkt(st, kL, oiL, rawL, oiS, rawS, buf, active):
    b = bytearray(464); u32(b, 0, 0x50544B4D); u8(b, 4, st); u64(b, 8, 77); key(b, 16, D)
    u64(b, 80, 50_000_000); u64(b, 88, 400); u64(b, 112, 1_000); u64(b, 128, 1_000); u64(b, 136, 500); u64(b, 144, 50)
    u64(b, 176, 200_000); u64(b, 184, 500_000); u64(b, 208, oiL); u64(b, 216, oiS); u64(b, 224, rawL); u64(b, 232, rawS)
    u64(b, 256, kL); u64(b, 264, 1_000_000_000); u64(b, 288, active); u64(b, 296, 100); u64(b, 400, buf); return b
def mk_mkt_short(kS, oiL, rawL, oiS, rawS, buf, active):
    b = mk_mkt(0, 1_000_000_000, oiL, rawL, oiS, rawS, buf, active); u64(b, 264, kS); return b
def mk_pfl(owner, cap, tl, tmm, tim, legs):
    b = bytearray(976); u32(b, 0, 0x4F4C4650); u64(b, 16, tl); key(b, 24, D); key(b, 56, owner); u64(b, 88, cap); u64(b, 96, tmm); u64(b, 104, tim)
    for i, (side, rawB, entry, pos, cmm, cim, lock, rslot) in enumerate(legs):
        q = LBf(i); u8(b, q, 1); u8(b, q + 1, side); u64(b, q + 8, 77); key(b, q + 16, M); u64(b, q + 48, rawB); u64(b, q + 56, entry)
        u64(b, q + 64, pos); u64(b, q + 72, cmm); u64(b, q + 80, cim); u64(b, q + 88, rslot); u64(b, q + 96, lock)
    return b
def tok165(mint, owner, amount):
    b = bytearray(165); key(b, 0, mint); key(b, 32, owner); u64(b, 64, amount); u8(b, 108, 1); return b
def mint82():
    b = bytearray(82); u8(b, 44, 6); u8(b, 45, 1); return b

def lit(b): return "[ " + ", ".join(str(x) for x in b) + " ]"
def accl(owner, b): return f"record {{ lamports = 1; owner = {owner}; executable = false; bytes = {lit(b)} }}"
def dblit(name, accts):
    s = "empty"
    for k in sorted(accts, reverse=True):
        o, b = accts[k]; s = f"(cond (eqb k {k}) ({accl(o, b)}) {s})"
    return f"abbrev pub {name} : Db\n{name} k = {s}\n"
def L_(xs): return "[ " + ", ".join(str(k) for k in xs) + " ]" if xs else "[]"
def ixlit(name, keys, wr, sg, data):
    return (f"abbrev pub {name} : Ix\n{name} = record {{ prog = {CORE}; accs = {L_(keys)}; signers = {L_(sg)};"
            f" writable = {L_(wr)}; ixd = {lit(data)}; slot = 500; slot_ok = omega }}\n")

out = ["""-- GENERATED by tools/gen_liq.py: do not edit. Core op 12 Liquidate fixtures: expected post bytes computed
-- by that script following the Lean handler sequentially, independently of the AnTT model.
from Prim.Native.Nat use suc, zero, ℕ, ◌<◌
from native.Bool use eqb
from std.Bool use cond, false, true
from std.List use List, [], ◌∷◌
from std.Path use refl, ◌≡◌
from svm.Account use Account, Db, Ix, Res, ok, err, empty

unfoldable pub codeOf : Res Db → ℕ
codeOf (ok d) = 0
codeOf (err c) = c

abbrev pub liq : Ix → Db → Res Db
liq = perc.CoreLiq.liquidate svm.Spl.tokenProgram

pub unfolding K = (perc.RefreshFx.K, codeOf, perc.CoreLiq.liquidate, perc.CoreLiq.liqHead, perc.CoreLiq.feeV, perc.CoreLiq.feeCs, perc.CoreLiq.feeEffects,
  perc.CoreLiq.takeover, perc.CoreLiq.takeHead, perc.CoreLiq.allocChecks, perc.CoreLiq.allocEffects, perc.CoreLiq.findEmpty, perc.CoreLiq.emptyAt,
  perc.CoreLiq.creditChecks, perc.CoreLiq.creditEffects, perc.CoreLiq.imChecks, perc.CoreLiq.adlStage, perc.CoreLiq.adlV, perc.CoreLiq.closeWD,
  perc.CoreLiq.debitChecks, perc.CoreLiq.debitEffects, perc.CoreLiq.syncStep, perc.CoreLiq.syncChecks, perc.CoreLiq.syncEffects, perc.CoreLiq.freeStep,
  perc.CoreLiq.sarEffects, perc.CoreLiq.freshAt, perc.CoreLiq.legFresh, perc.CoreLiq.legMktFresh, perc.CoreLiq.trailN, perc.CoreLiq.expM, perc.CoreLiq.expMOk,
  perc.CoreLiq.closeCap, perc.CoreLiq.closeCapOk, perc.CoreLiq.adlOf, perc.CoreLiq.adlOk, perc.CoreLiq.propOi, perc.CoreLiq.propOiOk, perc.CoreLiq.feeTransfer,
  perc.Ins.Module.tokProgOk, svm.Account.isSigner, svm.Account.bind, svm.Cpi.invoke, svm.Cpi.restrict, svm.Spl.tokenProgram,
  native.List.replicate, svm.Spl.transferChecked, svm.Spl.tcChecks, svm.Cpi.okAll, svm.Cpi.okChange, svm.Spl.tcEffects, svm.Cpi.beqL)
"""]
def base(victim, liqp, mkt, dex):
    return {D: (CORE, dex), M: (CORE, mkt), F: (CORE, victim), L: (CORE, liqp),
            T: (TOKEN, tok165(MINT, 30, 5_000)), V: (TOKEN, tok165(MINT, V, 1_000_000_000)), MINT: (TOKEN, mint82())}
def data(mode, qty):
    b = bytearray(10 if qty is not None else 2); u8(b, 0, 12); u8(b, 1, mode)
    if qty is not None: u64(b, 2, qty)
    return b
# victim: LONG 3.0 at entry k 1e9, MM 7.5e6, all of it locked; k fell to 9.9e8 -> loss 30_000 -> under MM
vict = lambda lock, kfall_ok=True: mk_pfl(20, 0, lock, 7_500_000, 15_000_000, [(1, 3_000_000, 1_000_000_000, 0, 7_500_000, 15_000_000, lock, 400)])
liqp = mk_pfl(LO, 100_000_000, 0, 0, 0, [])
cases = [
  # name, mode, qty, kL, victim lock, oiL, rawL, oiS, rawS, buffer
  ("Take", 1, None, 990_000_000, 7_500_000, 6_000_000, 6_000_000, 6_000_000, 6_000_000, 1_000_000),
  ("TakePart", 1, 1_000_000, 990_000_000, 7_500_000, 6_000_000, 6_000_000, 6_000_000, 6_000_000, 1_000_000),
  ("Adl", 0, None, 500_000_000, 100_000, 6_000_000, 6_000_000, 6_000_000, 6_000_000, 1_000_000),
  ("Wd", 0, None, 500_000_000, 100_000, 6_000_000, 6_000_000, 6_000_000, 6_000_000, 30_000),
  ("Healthy", 1, None, 1_000_000_000, 7_500_000, 6_000_000, 6_000_000, 6_000_000, 6_000_000, 1_000_000),
]
# SHORT victims (k_short rises against them): a takeover and a bankrupt close
cases += [("ShortTake", 1, None, 990_000_000, 7_500_000, 6_000_000, 6_000_000, 6_000_000, 6_000_000, 1_000_000),
          ("ShortAdl", 0, None, 500_000_000, 100_000, 6_000_000, 6_000_000, 6_000_000, 6_000_000, 1_000_000),
          # below the ADL floor: the victim's long side is the whole long OI against a much larger short raw basis
          ("Floor", 0, None, 500_000_000, 100_000, 3_000_000, 3_000_000, 3_000_000, 3_000_000_000_000, 1_000_000)]
for (name, mode, qty, kL, lock, oiL, rL, oiS, rS, buf) in cases:
    short = name.startswith("Short")
    v = vict(lock) if not short else mk_pfl(20, 0, lock, 7_500_000, 15_000_000, [(2, 3_000_000, 1_000_000_000, 0, 7_500_000, 15_000_000, lock, 400)])
    lpf = bytearray(liqp)
    dex = mk_dex(100_000_000 + lock, 500_000, 200_000, buf)
    mkt = mk_mkt(0, kL, oiL, rL, oiS, rS, buf, 2) if not short else mk_mkt_short(kL, oiL, rL, oiS, rS, buf, 2)
    acc0 = base(v, lpf, mkt, dex)
    keys = [D, M, F, T, MINT, V, TOKEN] + ([L, LO] if mode == 1 else [])
    wr = [D, M, F, T, V] + ([L] if mode == 1 else [])
    sg = [LO] if mode == 1 else []
    out.append(dblit(f"db{name}", acc0))
    out.append(ixlit(f"ix{name}", keys, wr, sg, data(mode, qty)))
    acc1 = {k: (o, bytearray(b)) for k, (o, b) in acc0.items()}
    try:
        fee = liquidate(acc1, keys, sg, mode, qty or 0, 500)
        for k in sorted(acc1):
            if acc1[k][1] != acc0[k][1]:
                out.append(f"pub fx-liq-{name.lower()}-{k} : perc.RefreshFx.after (liq ix{name} db{name}) {k} ≡ {lit(acc1[k][1])}\nunfolding K\nfx-liq-{name.lower()}-{k} = refl\n")
        # the same op through Core's dispatcher (what the world runs): the victim's portfolio
        out.append(f"pub fx-liq-{name.lower()}-world : perc.RefreshFx.after (perc.Global.coreRun (λ i d. []) (λ c d. svm.Account.err 0) ix{name} db{name}) {F} ≡ {lit(acc1[F][1])}\nunfolding K perc.Global.coreRun perc.CoreAll.ownRun\nfx-liq-{name.lower()}-world = refl\n")
        print(name, "fee", fee)
    except Fail as e:
        assert isinstance(e.code, int), e.code
        out.append(f"pub fx-liq-{name.lower()}-fails : codeOf (liq ix{name} db{name}) ≡ {e.code}\nunfolding K\nfx-liq-{name.lower()}-fails = refl\n")
        print(name, "fails", e.code)
open(os.path.join(HERE, "..", "src", "LiqFx.antt"), "w").write("\n".join(out))
