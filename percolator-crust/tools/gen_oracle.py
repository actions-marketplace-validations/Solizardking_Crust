#!/usr/bin/env python3
"""Writes src/OracleFx.antt: fixtures for Core op 4 UpdateOracle. The market is laid out with Python struct at
the percolator-lean Layout.lean offsets; the expected post-state bytes (or the error code) are computed HERE by
following SimpleOps.lean `handleUpdateOracle` / `applySidePay` / `oraclePremium` (f216be7) step by step with
UInt64 semantics, independently of the AnTT model."""
import struct, os
HERE = os.path.dirname(os.path.abspath(__file__))
M64 = 2**64
def u8(b, o, v): b[o] = v
def u16(b, o, v): struct.pack_into("<H", b, o, v)
def u32(b, o, v): struct.pack_into("<I", b, o, v)
def u64(b, o, v): struct.pack_into("<Q", b, o, v)
def g64(b, o): return struct.unpack_from("<Q", b, o)[0]
def key(b, o, k): b[o:o+32] = int(k).to_bytes(32, "little")
M, AUTH, CORE = 11, 13, 102
INVALID_STATUS = None  # set below
POS, KS, BPS, S8H = 10**6, 10**4, 10**4, 72000
MAX_PRICE, MAX_NOT, P0 = 10**12, 10**17, 2**62
class Fail(Exception): pass
def req(c, code):
    if not c: raise Fail(code)
AO = None
def md(a, b, d):
    q = a * b // d
    req(q < M64, AO); return q
def mdc(a, b, d):
    q = a * b // d
    req(q < M64, AO)
    if (a * b) % d: req(q + 1 < M64, AO); q += 1
    return q
def premium(empty, cfg, dt, stored):
    slots = (cfg >> 48) & 0xFFFF
    if empty: return P0
    if slots == 0 or dt == 0: return stored
    if dt >= slots or stored == 0: return P0
    if stored >= P0: return (P0 + ((stored - P0) * (slots - dt) % M64) // slots) % M64
    return (P0 - ((P0 - stored) * (slots - dt) % M64) // slots) % M64
def oracle(m, slot, np, fs, fe, signer=AUTH):
    """sequential port of handleUpdateOracle (after the account-shape checks)"""
    req(m[4] == 0, INVALID_STATUS)
    req(int.from_bytes(m[48:80], "little") == signer, 102)
    last = g64(m, 88)
    req(slot > last, 126)
    req(0 < np <= MAX_PRICE, 103)
    op = g64(m, 80); diff = np - op if np >= op else op - np
    oiL, oiS, rL, rS = g64(m, 208), g64(m, 216), g64(m, 224), g64(m, 232)
    empty = oiL == 0 and oiS == 0 and rL == 0 and rS == 0
    if empty: req(fs == 0 and fe == 0, 104)
    else:
        raw = g64(m, 160)
        eff = raw >> 1 if (slot == last + 1 and raw > 1) else raw
        maxA = md(op, eff, BPS)
        req(diff <= maxA, 104)
        cfg = g64(m, 344)
        if cfg == 0: req(fs == 0 and fe == 0, 104)
        else:
            mfE = ((cfg >> 32) & 0xFFFF) * 100
            rem = maxA - diff
            dt = slot - last
            dtCap = dt if dt < S8H * 10 else S8H * 10
            mfd = 0 if (dtCap == 0 or rem == 0) else md(op, (mfE * dtCap) % M64, POS * S8H)
            fundCap = mfd if mfd < rem else rem
            req(fs <= 1 and fe <= fundCap, 104)
    mo = oiL if oiL > oiS else oiS
    if mo > 0: req(mdc(mo, np, POS) <= MAX_NOT, 114)
    if np > op:
        if fe == 0: wl, dl = True, diff
        elif fs != 0: wl, dl = True, (diff + fe) % M64
        elif diff >= fe: wl, dl = True, diff - fe
        else: wl, dl = False, fe - diff
    elif op > np:
        if fe == 0: wl, dl = False, diff
        elif fs == 0: wl, dl = False, (diff + fe) % M64
        elif diff >= fe: wl, dl = False, diff - fe
        else: wl, dl = True, fe - diff
    else: wl, dl = fs != 0, fe
    if dl > 0:
        oiW, rW = (oiL, rL) if wl else (oiS, rS)
        oiO, rO = (oiS, rS) if wl else (oiL, rL)
        dK = dl * KS; req(dK < M64, AO)
        gain = dK if (rW == 0 or oiW >= rW) else md(oiW, dK, rW)
        wo, oo = (256, 264) if wl else (264, 256)
        kw = g64(m, wo) + gain; req(kw < M64, AO); u64(m, wo, kw)
        loss = dK if rO == 0 else mdc(oiO, dK, rO)
        ko = g64(m, oo); req(loss <= ko, AO); u64(m, oo, ko - loss)
    cfg = g64(m, 344)
    u64(m, 352, premium(empty, cfg, (slot - last) % M64, g64(m, 352)))
    u64(m, 80, np); u64(m, 88, slot)
AO = 0x1800000000  # arithmeticOverflow
INVALID_STATUS = int(open(os.path.join(HERE, "..", "src", "Errors.antt")).read().split("invalidStatus = ")[1].split()[0], 0)
def mk_mkt(st, mark, last, maxMove, oiL, oiS, rL, rS, kL, kS, cfg, prem):
    b = bytearray(464); u32(b, 0, 0x50544B4D); u8(b, 4, st); u64(b, 8, 77); key(b, 16, 10); key(b, 48, AUTH)
    u64(b, 80, mark); u64(b, 88, last); u64(b, 160, maxMove); u64(b, 208, oiL); u64(b, 216, oiS); u64(b, 224, rL); u64(b, 232, rS)
    u64(b, 256, kL); u64(b, 264, kS); u64(b, 344, cfg); u64(b, 352, prem); return b
def lit(b): return "[ " + ", ".join(str(x) for x in b) + " ]"
def ixd(np, fs, fe): return bytes([4]) + np.to_bytes(8, "little") + bytes([fs]) + fe.to_bytes(8, "little")
K0 = 2**62
cfgF = (30 << 48) | (50 << 32)  # premium decay 30 slots, max funding 50*100 E6 per 8h
cases = {
  # long side wins a 5% move, OI = raw both sides: exact pay on both sides
  "Up": (mk_mkt(0, 50_000_000, 400, 1000, 3_000_000, 3_000_000, 3_000_000, 3_000_000, K0, K0, 0, P0), 500, 52_500_000, 0, 0),
  # short side wins a 4% move after an ADL haircut on the long side (oi < raw): loser pays ceil(oi*dK/raw)
  "Down": (mk_mkt(0, 50_000_000, 400, 1000, 2_000_000, 3_000_000, 3_000_000, 3_000_000, K0, K0, 0, P0), 401, 48_000_000, 0, 0),
  # funding market: price up 1%, longs pay funding (fs 0) smaller than the move; premium decays
  "Fund": (mk_mkt(0, 50_000_000, 400, 1000, 3_000_000, 3_000_000, 3_000_000, 3_000_000, K0, K0, cfgF, P0 + 3000), 410, 50_500_000, 0, 30),
  # funding (longs pay, fs 0) larger than a 10-unit up move flips the net: the shorts receive 20
  "FundFlip": (mk_mkt(0, 50_000_000, 400, 1000, 3_000_000, 3_000_000, 3_000_000, 3_000_000, K0, K0, cfgF, P0 - 3000), 410, 50_000_010, 0, 30),
  # empty market: the mark snaps to spot, any distance
  "Empty": (mk_mkt(0, 50_000_000, 400, 1000, 0, 0, 0, 0, K0, K0, 0, P0), 401, 90_000_000, 0, 0),
  # same slot: refused
  "Same": (mk_mkt(0, 50_000_000, 400, 1000, 3_000_000, 3_000_000, 3_000_000, 3_000_000, K0, K0, 0, P0), 400, 50_100_000, 0, 0),
  # back-to-back slot halves maxMoveBps: a 6% move one slot after the last update is clamped (it would pass at 10%)
  "Halve": (mk_mkt(0, 50_000_000, 400, 1000, 3_000_000, 3_000_000, 3_000_000, 3_000_000, K0, K0, 0, P0), 401, 53_000_000, 0, 0),
  # down 1% with funding fs 1 (shorts pay) smaller than the move: shorts win diff - fe
  "DownFs1": (mk_mkt(0, 50_000_000, 400, 1000, 3_000_000, 3_000_000, 3_000_000, 3_000_000, K0, K0, cfgF, P0), 410, 49_500_000, 1, 30),
  # price unchanged, funding only (fs 1): the longs receive fe
  "FundOnly": (mk_mkt(0, 50_000_000, 400, 1000, 3_000_000, 3_000_000, 3_000_000, 3_000_000, K0, K0, cfgF, P0), 410, 50_000_000, 1, 20),
  # a market in wind-down takes no oracle update
  "NotActive": (mk_mkt(1, 50_000_000, 400, 1000, 3_000_000, 3_000_000, 3_000_000, 3_000_000, K0, K0, 0, P0), 500, 50_100_000, 0, 0),
  # beyond maxMoveBps (10%): clamped
  "Clamp": (mk_mkt(0, 50_000_000, 400, 1000, 3_000_000, 3_000_000, 3_000_000, 3_000_000, K0, K0, 0, P0), 500, 56_000_000, 0, 0),
}
out = ["""-- GENERATED by tools/gen_oracle.py: do not edit. Core op 4 UpdateOracle fixtures: the market laid out with
-- Python struct at the Layout.lean offsets, expected post-state bytes (or error codes) computed by that script
-- following the Lean handler step by step (sequential writes), independently of the AnTT final-values model.
from Prim.Native.Nat use suc, zero, ℕ, ◌<◌
from native.Bool use eqb
from std.Bool use cond, false, true
from std.List use List, [], ◌∷◌
from std.Path use refl, ◌≡◌
from svm.Account use Account, Db, Ix, Res, ok, err, empty

unfoldable pub after : Res Db → ℕ → List ℕ
after (ok d) k = (d k).bytes
after (err c) k = []

unfoldable pub code : Res Db → ℕ
code (ok d) = 0
code (err c) = c

pub unfolding K = (after, code, perc.CoreOracle.updateOracle, perc.CoreOracle.oracleV, perc.CoreOracle.oracleChecks, perc.CoreOracle.oracleEffects,
  perc.CoreOracle.premium, perc.CoreRefresh.mdc, perc.CoreRefresh.mdOk, perc.CoreRefresh.mdcOk,
  svm.Account.key, svm.Account.isWritable, svm.Account.isSigner, svm.Account.isDup, svm.Account.mem,
  svm.Account.fld, svm.Account.put, svm.Account.setData, svm.Account.upd, svm.Bytes.rd, svm.Bytes.wr, svm.Bytes.byte,
  svm.Account.allOk, svm.Account.guard, svm.Contract.step, svm.Contract.apply, svm.Contract.apply1, perc.Ins.Module.len)
"""]
cases["WrongAuth"] = (mk_mkt(0, 50_000_000, 400, 1000, 3_000_000, 3_000_000, 3_000_000, 3_000_000, K0, K0, 0, P0), 500, 50_100_000, 0, 0, 14)
for name, cs in cases.items():
    m0, slot, np, fs, fe = cs[:5]; signer = cs[5] if len(cs) > 5 else AUTH
    ix = f"record {{ prog = {CORE}; accs = [ {M}, {signer} ]; signers = [ {signer} ]; writable = [ {M} ]; ixd = {lit(ixd(np, fs, fe))}; slot = {slot}; slot_ok = omega }}"
    out.append(f"abbrev pub ix{name} : Ix\nix{name} = {ix}\n")
    out.append(f"abbrev pub db{name} : Db\ndb{name} k = cond (eqb k {M}) (record {{ lamports = 1; owner = {CORE}; executable = false; bytes = {lit(m0)} }}) empty\n")
    m = bytearray(m0)
    try:
        oracle(m, slot, np, fs, fe, signer)
        out.append(f"pub fx-oracle-{name.lower()} : after (perc.CoreOracle.updateOracle ix{name} db{name}) {M} ≡ {lit(m)}\nunfolding K\nfx-oracle-{name.lower()} = refl\n")
        print(name, "ok", "kL", g64(m, 256) - K0, "kS", g64(m, 264) - K0, "prem", g64(m, 352) - P0)
    except Fail as f:
        out.append(f"pub fx-oracle-{name.lower()} : code (perc.CoreOracle.updateOracle ix{name} db{name}) ≡ {f.args[0]}\nunfolding K\nfx-oracle-{name.lower()} = refl\n")
        print(name, "err", f.args[0])
open(os.path.join(HERE, "..", "src", "OracleFx.antt"), "w").write("\n".join(out))
