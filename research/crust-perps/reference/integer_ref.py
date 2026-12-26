# SPDX-License-Identifier: Apache-2.0
"""Independent integer reference for fictional Crust Perps accounting.

This module does not import Crust. It uses Python integers only.
"""
from __future__ import annotations

U64_MAX = 18446744073709551615
FEE_DENOM = 10_000
FUNDING_DENOM = 1_000_000
MAX_LOTS = 1_000_000
MAX_TICKS = 1_000_000
MAX_FEE_BPS = 10_000
MAX_FUNDING_PPM = 1_000_000
MAX_EVENTS = 64
MAX_TS_MS = 1_000_000_000
KIND_FEE = 1
KIND_FUNDING = 2


def _u64(name: str, value: object) -> int:
    if type(value) is not int or isinstance(value, bool):
        raise ValueError(f"{name} must be an int")
    if value < 0 or value > U64_MAX:
        raise ValueError(f"{name} is outside u64")
    return value


def mul_fits(a: int, b: int) -> bool:
    a = _u64("a", a)
    b = _u64("b", b)
    return a == 0 or b <= U64_MAX // a


def add_fits(a: int, b: int) -> bool:
    return _u64("b", b) <= U64_MAX - _u64("a", a)


def fee_price_error(lots: int, ticks: int, fee_bps: int) -> int:
    lots = _u64("lots", lots)
    ticks = _u64("ticks", ticks)
    fee_bps = _u64("fee_bps", fee_bps)
    if lots == 0 or lots > MAX_LOTS:
        return 1
    if ticks == 0 or ticks > MAX_TICKS:
        return 2
    if fee_bps > MAX_FEE_BPS:
        return 3
    if not mul_fits(lots, ticks):
        return 5
    if not mul_fits(lots * ticks, fee_bps):
        return 6
    return 0


def funding_price_error(lots: int, ticks: int, funding_ppm: int) -> int:
    lots = _u64("lots", lots)
    ticks = _u64("ticks", ticks)
    funding_ppm = _u64("funding_ppm", funding_ppm)
    if lots == 0 or lots > MAX_LOTS:
        return 1
    if ticks == 0 or ticks > MAX_TICKS:
        return 2
    if funding_ppm > MAX_FUNDING_PPM:
        return 4
    if not mul_fits(lots, ticks):
        return 5
    if not mul_fits(lots * ticks, funding_ppm):
        return 7
    return 0


def price_error(lots: int, ticks: int, fee_bps: int, funding_ppm: int) -> int:
    fee_err = fee_price_error(lots, ticks, fee_bps)
    if fee_err:
        return fee_err
    return funding_price_error(lots, ticks, funding_ppm)


def fee_floor(notional: int, fee_bps: int) -> int:
    return (_u64("notional", notional) * _u64("fee_bps", fee_bps)) // FEE_DENOM


def fee_remainder_num(notional: int, fee_bps: int) -> int:
    return (_u64("notional", notional) * _u64("fee_bps", fee_bps)) % FEE_DENOM


def funding_floor(notional: int, funding_ppm: int) -> int:
    return (_u64("notional", notional) * _u64("funding_ppm", funding_ppm)) // FUNDING_DENOM


def funding_remainder_num(notional: int, funding_ppm: int) -> int:
    return (_u64("notional", notional) * _u64("funding_ppm", funding_ppm)) % FUNDING_DENOM


def conserved_book(before: tuple[int, int, int], after: tuple[int, int, int]) -> bool:
    b_long, b_short, b_fee = (_u64("before", x) for x in before)
    a_long, a_short, a_fee = (_u64("after", x) for x in after)
    if not add_fits(b_long, b_short) or not add_fits(b_long + b_short, b_fee):
        return False
    if not add_fits(a_long, a_short) or not add_fits(a_long + a_short, a_fee):
        return False
    return (b_long + b_short + b_fee) == (a_long + a_short + a_fee)


def fee_apply(lots: int, ticks: int, fee_bps: int, funding_ppm: int, funding_dir: int,
              long_cash: int, short_cash: int, fee_pot: int) -> dict:
    funding_dir = _u64("funding_dir", funding_dir)
    long_cash = _u64("long_cash", long_cash)
    short_cash = _u64("short_cash", short_cash)
    fee_pot = _u64("fee_pot", fee_pot)
    if funding_dir > 1:
        return {"ok": False, "code": 8}
    priced = fee_price_error(lots, ticks, fee_bps)
    if priced:
        return {"ok": False, "code": priced}
    fee = fee_floor(lots * ticks, fee_bps)
    payer = long_cash if funding_dir == 0 else short_cash
    if fee > payer:
        return {"ok": False, "code": 9}
    if not add_fits(fee_pot, fee):
        return {"ok": False, "code": 10}
    next_long = long_cash - fee if funding_dir == 0 else long_cash
    next_short = short_cash - fee if funding_dir == 1 else short_cash
    next_fee = fee_pot + fee
    if not conserved_book((long_cash, short_cash, fee_pot), (next_long, next_short, next_fee)):
        return {"ok": False, "code": 11}
    return {
        "ok": True,
        "code": 0,
        "fee": fee,
        "fee_remainder_num": fee_remainder_num(lots * ticks, fee_bps),
        "long_cash": next_long,
        "short_cash": next_short,
        "fee_pot": next_fee,
    }


def funding_apply(lots: int, ticks: int, fee_bps: int, funding_ppm: int, funding_dir: int,
                  long_cash: int, short_cash: int, fee_pot: int) -> dict:
    funding_dir = _u64("funding_dir", funding_dir)
    long_cash = _u64("long_cash", long_cash)
    short_cash = _u64("short_cash", short_cash)
    fee_pot = _u64("fee_pot", fee_pot)
    if funding_dir > 1:
        return {"ok": False, "code": 8}
    priced = funding_price_error(lots, ticks, funding_ppm)
    if priced:
        return {"ok": False, "code": priced}
    pay = funding_floor(lots * ticks, funding_ppm)
    payer = long_cash if funding_dir == 0 else short_cash
    receiver = short_cash if funding_dir == 0 else long_cash
    if pay > payer:
        return {"ok": False, "code": 9}
    if not add_fits(receiver, pay):
        return {"ok": False, "code": 12}
    next_long = long_cash - pay if funding_dir == 0 else long_cash + pay
    next_short = short_cash + pay if funding_dir == 0 else short_cash - pay
    if not conserved_book((long_cash, short_cash, fee_pot), (next_long, next_short, fee_pot)):
        return {"ok": False, "code": 11}
    return {
        "ok": True,
        "code": 0,
        "funding": pay,
        "funding_remainder_num": funding_remainder_num(lots * ticks, funding_ppm),
        "long_cash": next_long,
        "short_cash": next_short,
        "fee_pot": fee_pot,
    }


def admit_error(kind: int, seq: int, ts_ms: int, prev_seq: int, prev_ts_ms: int,
                event_count: int) -> int:
    kind = _u64("kind", kind)
    seq = _u64("seq", seq)
    ts_ms = _u64("ts_ms", ts_ms)
    prev_seq = _u64("prev_seq", prev_seq)
    prev_ts_ms = _u64("prev_ts_ms", prev_ts_ms)
    event_count = _u64("event_count", event_count)
    if seq == 0:
        return 6
    if kind not in (KIND_FEE, KIND_FUNDING):
        return 1
    if prev_seq == U64_MAX or seq != prev_seq + 1:
        return 2
    if ts_ms < prev_ts_ms:
        return 3
    if ts_ms > MAX_TS_MS:
        return 4
    if event_count >= MAX_EVENTS:
        return 5
    return 0
