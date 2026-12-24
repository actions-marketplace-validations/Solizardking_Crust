#!/usr/bin/env python3
"""Writes src/MatchFx.antt: fixtures for Core op 23 TradeWithMatcher. The expected post bytes are computed HERE by
following TradeAndLiqOps.lean `handleTradeWithMatcher` (prefix requires, prepMatcherOffersLoop's requires and
request bytes, the zero-signer CPI, validateMatcherHeader, settleMatcherOffersLoop / validateMatcherLeg) and,
per leg, the trade kernels of tools/gen_trade.py, sequentially and independently of the AnTT model. The matcher
programs here are fixtures: one quotes every offer at mark + bump for maxQty; one does nothing (the `noop.so`
replay); one shrinks its context (a load past data_len faults: SIMD-0460)."""
import os, struct
HERE = os.path.dirname(os.path.abspath(__file__))
_src = open(os.path.join(HERE, "gen_trade.py")).read()
_src = _src[:_src.index("def mkt(")]
# per-leg market and the op-23 freshness list / clamp flag (the kernels read them as globals)
_src = _src.replace("    mkts = [M] + keys[6:]\n", "    mkts = MKTS\n")
_src = _src.replace("        spread(m, fB, fA, qty, ex, False)\n", "        spread(m, fB, fA, qty, ex, not WIDE)\n")
T = {"__file__": os.path.join(HERE, "gen_trade.py")}
exec(_src, T)
G = T["G"]
for k in ("u8", "u32", "u64", "g8", "g64", "gkey", "key", "req", "Fail", "LBf", "mk_dex", "mk_mkt", "mk_pfl", "lit", "L_", "CORE", "D"):
    globals()[k] = T[k] if k in T else G[k]

MRET, ADL_ONE, MAX_PRICE, U64 = 0x5445524D, 1_000_000_000, 1_000_000_000_000, 2**64
TK, TO, LP, LPO, MP, CX, M1, M2, XA = 16, 17, 18, 19, 30, 31, 11, 32, 33

def offer(m, mode, long_, maxq, lim, slot):
    st, last = g8(m, 4), g64(m, 88)
    stale = st != 0 or (slot >= last and slot - last > g64(m, 112))
    adl = g64(m, 240) < ADL_ONE or g64(m, 248) < ADL_ONE
    b = bytearray(48); u8(b, 0, mode); u8(b, 1, long_); u8(b, 2, (1 if stale else 0) | (2 if adl else 0) | (4 if last == slot else 0))
    u64(b, 8, g64(m, 8)); u64(b, 16, maxq); u64(b, 24, lim); u64(b, 32, g64(m, 80)); u64(b, 40, (g64(m, 128) - g64(m, 136)) % U64)
    return bytes(b)

def match(accts, keys, data, slot, matcher):
    n = len(keys); k = data[1]
    req(n >= 7 and len(data) >= 20, 9); req(1 <= k <= 8, 103); req(n >= 6 + k, 11); req(len(data) >= 2 + k * 18, 9)
    d, tk, lp = accts[keys[0]][1], accts[keys[1]][1], accts[keys[3]][1]
    cx = keys[5]
    req(gkey(lp, 112) != 0 and gkey(lp, 112) == cx, 131)
    req(keys[4] in EXEC and keys[4] != CORE and accts[cx][0] == keys[4] and len(accts[cx][1]) >= 16 + 16 * k, 131)
    mids = []; offers = b""
    for i in range(k):
        mk = keys[6 + i]; m = accts[mk][1]
        req(accts[mk][0] == CORE and len(m) == 464 and g64(m, 0) & 0xFFFFFFFF == 0x50544B4D and gkey(m, 16) == keys[0], 100)
        req(g64(m, 8) not in mids, 109); mids.append(g64(m, 8))
        mode, long_ = data[2 + 18 * i], data[3 + 18 * i]
        maxq, lim = struct.unpack_from("<Q", data, 4 + 18 * i)[0], struct.unpack_from("<Q", data, 12 + 18 * i)[0]
        req(mode in (0, 1, 4) and maxq > 0, 103)
        offers += offer(m, mode, long_, maxq, lim, slot)
    seq = (g64(accts[cx][1], 8) + 1) % U64
    reqb = bytes([2, k]) + bytes(6) + struct.pack("<QQQ", g64(lp, 88), slot, seq) + offers
    matcher(accts, cx, reqb)
    c = accts[cx][1]
    req(len(c) >= 16, 21474836480)
    req(struct.unpack_from("<I", c, 0)[0] == MRET and struct.unpack_from("<I", c, 4)[0] == 0 and g64(c, 8) == seq, 131)
    T["MKTS"] = [keys[6 + i] for i in range(k)] + [x for j, x in enumerate(keys) if j >= 6 + k and x not in keys[:j]]
    for i in range(k):
        mode, long_ = data[2 + 18 * i], data[3 + 18 * i]
        maxq, lim = struct.unpack_from("<Q", data, 4 + 18 * i)[0], struct.unpack_from("<Q", data, 12 + 18 * i)[0]
        c = accts[cx][1]; req(len(c) >= 32 + 16 * i, 21474836480)
        ex, q = g64(c, 16 + 16 * i), g64(c, 24 + 16 * i)
        req(0 < ex <= MAX_PRICE and 0 < q <= maxq, 131)
        buying = (mode != 1 and long_ != 0) or (mode == 1 and long_ == 0)
        if lim != 0: req(ex <= lim if buying else ex >= lim, 130)
        fL, fS = (keys[1], keys[3]) if long_ != 0 else (keys[3], keys[1])
        T["M"] = keys[6 + i]; T["WIDE"] = lim != 0
        T["trade"](accts, [keys[0], keys[6 + i], fL, 0, fS, 0], mode, q, ex, slot)

def quote(bump):
    def mt(accts, cx, reqb):
        c = accts[cx][1]; k = reqb[1]
        u32(c, 0, MRET); u32(c, 4, 0); u64(c, 8, struct.unpack_from("<Q", reqb, 24)[0])
        for i in range(k):
            o = 32 + 48 * i
            u64(c, 16 + 16 * i, struct.unpack_from("<Q", reqb, o + 32)[0] + bump); u64(c, 24 + 16 * i, struct.unpack_from("<Q", reqb, o + 16)[0])
    return mt
def noop(accts, cx, reqb): pass
def shrink(accts, cx, reqb): accts[cx] = (accts[cx][0], bytearray())

def accl(owner, b, ex):
    e = "true" if ex else "false"; bl = lit(b) if len(b) else "[]"
    return f"record {{ lamports = 1; owner = {owner}; executable = {e}; bytes = {bl} }}"
def dblit(name, accts):
    s = "empty"
    for k in sorted(accts, reverse=True):
        o, b = accts[k]; s = f"(cond (eqb k {k}) ({accl(o, b, k in EXEC)}) {s})"
    return f"abbrev pub {name} : Db\n{name} k = {s}\n"
def ixlit(name, keys, wr, sg, data):
    return (f"abbrev pub {name} : Ix\n{name} = record {{ prog = {CORE}; accs = {L_(keys)}; signers = {L_(sg)};"
            f" writable = {L_(wr)}; ixd = {lit(data)}; slot = 500; slot_ok = omega }}\n")

out = ["""-- GENERATED by tools/gen_match.py: do not edit. Core op 23 TradeWithMatcher fixtures: expected post bytes
-- computed by that script following the Lean handler sequentially, independently of the AnTT model.
from Prim.Native.Nat use suc, zero, ℕ, ◌<◌, ◌+◌, ◌*◌
from native.Bool use eqb
from std.Bool use cond, false, true
from std.List use List, [], ◌∷◌
from std.Path use refl, ◌≡◌
from svm.Account use Account, Db, Ix, Res, ok, empty, put, key
from svm.Bytes use rd

-- the fixture matchers: quote every offer at mark + bump for its maxQty; do nothing; shrink the context
unfoldable pub wLegs : Ix → ℕ → ℕ → ℕ → ℕ → Db → Db
wLegs cix C bump i zero d = d
wLegs cix C bump i (suc n) d = wLegs cix C bump (suc i) n
  (put 8 (put 8 d C (16 + 16 * i) (rd 8 cix.ixd (64 + 48 * i) + bump)) C (24 + 16 * i) (rd 8 cix.ixd (48 + 48 * i)))
unfoldable pub fxQuote : ℕ → Ix → Db → Res Db
fxQuote bump cix d = let C = key cix 0 in
  ok (wLegs cix C bump 0 (rd 1 cix.ixd 1) (put 8 (put 4 (put 4 d C 0 perc.CoreMatch.MAGIC_MRET) C 4 0) C 8 (rd 8 cix.ixd 24)))
unfoldable pub fxNoop : Ix → Db → Res Db
fxNoop cix d = ok d
unfoldable pub fxShrink : Ix → Db → Res Db
fxShrink cix d = let C = key cix 0 in ok (λ j. cond (eqb j C) (record (d C) { bytes = [] }) (d j))

pub unfolding K = (perc.TradeFx.K, perc.CoreMatch.tradeWithMatcher, perc.CoreMatch.matchHead, perc.CoreMatch.matchPre, perc.CoreMatch.prepCs,
  perc.CoreMatch.prepOne, perc.CoreMatch.distinctCs, perc.CoreMatch.offerB, perc.CoreMatch.offersB, perc.CoreMatch.reqB, perc.CoreMatch.matchCix,
  perc.CoreMatch.hdrCs, perc.CoreMatch.legCs, perc.CoreMatch.legRun, perc.CoreMatch.legsRun, perc.CoreMatch.mktsN,
  svm.Cpi.invoke, svm.Cpi.okAll, svm.Cpi.okChange, svm.Cpi.restrict, svm.Cpi.beqL, svm.Account.loads, svm.Bytes.le, wLegs, fxQuote, fxNoop, fxShrink)
"""]
def pflM(owner, cap, legs, mctx=0):
    b = mk_pfl(owner, cap, sum(l[6] for l in legs), sum(l[4] for l in legs), sum(l[5] for l in legs), legs)
    key(b, 112, mctx); return b
def mktM(mid, oiL, rawL, oiS, rawS, active):
    b = mk_mkt(0, 1_000_000_000, oiL, rawL, oiS, rawS, 1_000_000, active)
    u64(b, 152, 10); u64(b, 168, 1_000_000_000_000); u64(b, 344, 1); u64(b, 160, 500); u64(b, 8, mid); return b
LEG = (1, 3_000_000, 1_000_000_000, 0, 7_500_000, 15_000_000, 7_500_000, 400)
SLEG = (2,) + LEG[1:]
cases = [
  # name, matcher (python, AnTT), offers [(mode, takerIsLong, maxQty, limit)], taker legs, LP legs, markets, LP pins the ctx
  ("Open1", (quote(0), "(fxQuote 0)"), [(0, 1, 1_000_000, 0)], [], [], [(77, 0, 0, 0, 0, 0)], True),
  ("OpenLimit", (quote(20_000), "(fxQuote 20000)"), [(0, 1, 1_000_000, 50_050_000)], [], [], [(77, 0, 0, 0, 0, 0)], True),
  ("LimitMiss", (quote(60_000), "(fxQuote 60000)"), [(0, 1, 1_000_000, 50_050_000)], [], [], [(77, 0, 0, 0, 0, 0)], True),
  ("Cross2", (quote(0), "(fxQuote 0)"), [(0, 1, 1_000_000, 0), (0, 0, 1_000_000, 0)], [], [], [(77, 0, 0, 0, 0, 0), (78, 0, 0, 0, 0, 0)], True),
  ("CloseClamp", (quote(3_000_000), "(fxQuote 3000000)"), [(1, 1, 3_000_000, 0)], [LEG], [SLEG], [(77, 3_000_000, 3_000_000, 3_000_000, 3_000_000, 2)], True),
  ("CloseWide", (quote(3_000_000), "(fxQuote 3000000)"), [(1, 1, 3_000_000, 1)], [LEG], [SLEG], [(77, 3_000_000, 3_000_000, 3_000_000, 3_000_000, 2)], True),
  ("Net", (quote(0), "(fxQuote 0)"), [(4, 0, 2_000_000, 0)], [LEG], [SLEG], [(77, 3_000_000, 3_000_000, 3_000_000, 3_000_000, 2)], True),
  # netted with exec off mark: the sub-close inherits the clamp flag (no limit: clamped, fails; a limit: wide)
  ("NetClamp", (quote(3_000_000), "(fxQuote 3000000)"), [(4, 0, 2_000_000, 0)], [LEG], [SLEG], [(77, 3_000_000, 3_000_000, 3_000_000, 3_000_000, 2)], True),
  ("NetWide", (quote(3_000_000), "(fxQuote 3000000)"), [(4, 0, 2_000_000, 1)], [LEG], [SLEG], [(77, 3_000_000, 3_000_000, 3_000_000, 3_000_000, 2)], True),
  # any nonzero takerIsLong byte makes the taker the long side
  ("Long5", (quote(0), "(fxQuote 0)"), [(0, 5, 1_000_000, 0)], [], [], [(77, 0, 0, 0, 0, 0)], True),
  ("Noop", (noop, "fxNoop"), [(0, 1, 1_000_000, 0)], [], [], [(77, 0, 0, 0, 0, 0)], True),
  ("Shrink", (shrink, "fxShrink"), [(0, 1, 1_000_000, 0)], [], [], [(77, 0, 0, 0, 0, 0)], True),
  ("Unpinned", (quote(0), "(fxQuote 0)"), [(0, 1, 1_000_000, 0)], [], [], [(77, 0, 0, 0, 0, 0)], False),
]
MK = [M1, M2]
EXEC = {MP}
# with an extraAcc (account 6 + k): the CPI passes [ctx, extraAcc, LP]
cases.append(("Extra", (quote(0), "(fxQuote 0)"), [(0, 1, 1_000_000, 0)], [], [], [(77, 0, 0, 0, 0, 0)], True))
for (name, (pm, am), offs, lt, ll, mks, pinned) in cases:
    k = len(offs)
    G["M"] = M1
    tk, lp = pflM(TO, 50_000_000, lt), pflM(LPO, 50_000_000, ll, CX if pinned else 0)
    cap = 100_000_000 + sum(l[6] for l in lt + ll)
    dex = mk_dex(cap, 500_000, 200_000, 1_000_000)
    ctx = bytearray(16 + 16 * k); u64(ctx, 8, 5)
    acc0 = {D: (CORE, dex), TK: (CORE, tk), LP: (CORE, lp), MP: (2, bytearray()), CX: (MP, ctx)}
    for i, mk in enumerate(mks): acc0[MK[i]] = (CORE, mktM(*mk))
    keys = [D, TK, TO, LP, MP, CX] + MK[:k] + ([XA] if name == "Extra" else [])
    data = bytearray(2 + 18 * k); u8(data, 0, 23); u8(data, 1, k)
    for i, (mode, long_, maxq, lim) in enumerate(offs):
        u8(data, 2 + 18 * i, mode); u8(data, 3 + 18 * i, long_); u64(data, 4 + 18 * i, maxq); u64(data, 12 + 18 * i, lim)
    out.append(dblit(f"db{name}", acc0))
    out.append(ixlit(f"ix{name}", keys, [D, TK, LP, CX] + MK[:k], [TO], data))
    acc1 = {kk: (o, bytearray(b)) for kk, (o, b) in acc0.items()}
    run = f"perc.CoreMatch.tradeWithMatcher {am} ix{name} db{name}"
    try:
        match(acc1, keys, bytes(data), 500, pm)
        for kk in sorted(acc1):
            if acc1[kk][1] != acc0[kk][1]:
                out.append(f"pub fx-match-{name.lower()}-{kk} : perc.RefreshFx.after ({run}) {kk} ≡ {lit(acc1[kk][1])}\nunfolding K\nfx-match-{name.lower()}-{kk} = refl\n")
        out.append(f"pub fx-match-{name.lower()}-world : perc.RefreshFx.after (perc.Global.coreRun (λ i d. []) {am} ix{name} db{name}) {TK} ≡ {lit(acc1[TK][1])}\nunfolding K perc.Global.coreRun perc.CoreAll.ownRun\nfx-match-{name.lower()}-world = refl\n")
        print(name, "ok")
    except Fail as e:
        assert isinstance(e.code, int), e.code
        out.append(f"pub fx-match-{name.lower()}-fails : perc.LiqFx.codeOf ({run}) ≡ {e.code}\nunfolding K\nfx-match-{name.lower()}-fails = refl\n")
        print(name, "fails", e.code)
open(os.path.join(HERE, "..", "src", "MatchFx.antt"), "w").write("\n".join(out))
