#!/usr/bin/env python3
"""Independent exact-integer reference for the fictional Crust LP pool.

Written directly from research/liquidity-pools/README.md with Python integers and
fractions. It does not import or execute the Crust model. Offline only: no network,
no files other than the fixture list passed by the caller, no real assets.
"""
from __future__ import annotations

import math
from fractions import Fraction

MAX = 2**32 - 1

OK = 0
ZERO_AMOUNT = 1
ABOVE_MAX = 2
NOT_EMPTY = 3
EMPTY = 4
BAD_STATE = 5
RESULT_ABOVE_MAX = 6
ZERO_SHARES = 7
ABOVE_MAX_B = 8
OVER_POSITION = 9
ZERO_OUTPUT = 10
BELOW_MIN_OUT = 11

STATUS_NAMES = {
    0: "accepted", 1: "zero_amount", 2: "above_max", 3: "pool_not_empty",
    4: "pool_empty", 5: "inconsistent_state", 6: "result_above_max",
    7: "zero_shares", 8: "matching_above_max_b", 9: "shares_above_position",
    10: "zero_output", 11: "below_min_out",
}

STATE_KEYS = ("reserve_a", "reserve_b", "lp_supply", "protocol_bucket_a", "protocol_bucket_b")


def ceil_fraction(value: Fraction) -> int:
    return -((-value.numerator) // value.denominator)


def pool_state(raw: dict) -> dict:
    state = {k: int(raw.get(k, 0)) for k in STATE_KEYS}
    state["fee_bps"] = int(raw.get("fee_bps", 0))
    state["protocol_bps"] = int(raw.get("protocol_bps", 0))
    state["positions"] = {k: int(v) for k, v in sorted(raw.get("positions", {}).items())}
    return state


def state_problem(s: dict) -> int:
    """Validate a pool record before an operation that needs an open pool."""
    nums = [s[k] for k in STATE_KEYS] + list(s["positions"].values())
    if any(n < 0 for n in nums):
        raise ValueError("negative value in pool state")
    if any(n > MAX for n in nums):
        return ABOVE_MAX
    if sum(s["positions"].values()) != s["lp_supply"]:
        return BAD_STATE
    if s["lp_supply"] == 0:
        return EMPTY if s["reserve_a"] == 0 and s["reserve_b"] == 0 else BAD_STATE
    if s["reserve_a"] == 0 or s["reserve_b"] == 0:
        return BAD_STATE
    return OK


def rejected(s: dict, code: int) -> dict:
    return {"status": code, "state": s, "outputs": {}}


def initial_deposit(s: dict, who: str, amount_a: int, amount_b: int) -> dict:
    if any(n > MAX for n in (s["reserve_a"], s["reserve_b"], s["lp_supply"], amount_a, amount_b)):
        return rejected(s, ABOVE_MAX)
    if s["lp_supply"] or s["reserve_a"] or s["reserve_b"] or s["positions"]:
        opened = s["lp_supply"] and s["reserve_a"] and s["reserve_b"]
        return rejected(s, NOT_EMPTY if opened else BAD_STATE)
    if amount_a == 0 or amount_b == 0:
        return rejected(s, ZERO_AMOUNT)
    shares = math.isqrt(amount_a * amount_b)
    if shares == 0:
        return rejected(s, ZERO_SHARES)
    new = dict(s, reserve_a=amount_a, reserve_b=amount_b, lp_supply=shares, positions={who: shares})
    return {"status": OK, "state": new, "outputs": {"shares": shares}}


def deposit(s: dict, who: str, amount_a: int, max_b: int) -> dict:
    if amount_a > MAX or max_b > MAX:
        return rejected(s, ABOVE_MAX)
    problem = state_problem(s)
    if problem:
        return rejected(s, problem)
    if amount_a == 0:
        return rejected(s, ZERO_AMOUNT)
    matched = ceil_fraction(Fraction(amount_a * s["reserve_b"], s["reserve_a"]))
    shares = (amount_a * s["lp_supply"]) // s["reserve_a"]
    if max(matched, s["reserve_a"] + amount_a, s["reserve_b"] + matched, s["lp_supply"] + shares) > MAX:
        return rejected(s, RESULT_ABOVE_MAX)
    if shares == 0:
        return rejected(s, ZERO_SHARES)
    if matched > max_b:
        return rejected(s, ABOVE_MAX_B)
    positions = dict(s["positions"])
    positions[who] = positions.get(who, 0) + shares
    new = dict(s, reserve_a=s["reserve_a"] + amount_a, reserve_b=s["reserve_b"] + matched,
               lp_supply=s["lp_supply"] + shares, positions=dict(sorted(positions.items())))
    return {"status": OK, "state": new, "outputs": {
        "matched_b": matched,
        "shares": shares,
        "residue_b_numerator": matched * s["reserve_a"] - amount_a * s["reserve_b"],
        "share_residue_numerator": (amount_a * s["lp_supply"]) % s["reserve_a"],
    }}


def redeem(s: dict, who: str, shares: int) -> dict:
    position = s["positions"].get(who, 0)
    if position > MAX or shares > MAX:
        return rejected(s, ABOVE_MAX)
    problem = state_problem(s)
    if problem:
        return rejected(s, problem)
    if position > s["lp_supply"]:
        return rejected(s, BAD_STATE)
    if shares == 0:
        return rejected(s, ZERO_AMOUNT)
    if shares > position:
        return rejected(s, OVER_POSITION)
    out_a = (shares * s["reserve_a"]) // s["lp_supply"]
    out_b = (shares * s["reserve_b"]) // s["lp_supply"]
    if out_a == 0 and out_b == 0:
        return rejected(s, ZERO_OUTPUT)
    positions = dict(s["positions"])
    positions[who] = position - shares
    if positions[who] == 0:
        del positions[who]
    new = dict(s, reserve_a=s["reserve_a"] - out_a, reserve_b=s["reserve_b"] - out_b,
               lp_supply=s["lp_supply"] - shares, positions=positions)
    return {"status": OK, "state": new, "outputs": {
        "out_a": out_a,
        "out_b": out_b,
        "residue_a_numerator": (shares * s["reserve_a"]) % s["lp_supply"],
        "residue_b_numerator": (shares * s["reserve_b"]) % s["lp_supply"],
    }}


def swap(s: dict, direction: str, amount_in: int, min_out: int) -> dict:
    if direction not in ("a_to_b", "b_to_a"):
        raise ValueError("unknown swap direction")
    side_in, side_out = ("a", "b") if direction == "a_to_b" else ("b", "a")
    rin, rout, bucket = s["reserve_" + side_in], s["reserve_" + side_out], s["protocol_bucket_" + side_in]
    if bucket > MAX or amount_in > MAX or min_out > MAX:
        return rejected(s, ABOVE_MAX)
    problem = state_problem(s)
    if problem:
        return rejected(s, problem)
    fee_bps, protocol_bps = s["fee_bps"], s["protocol_bps"]
    if fee_bps > 1000 or protocol_bps > fee_bps:
        return rejected(s, BAD_STATE)
    if amount_in == 0:
        return rejected(s, ZERO_AMOUNT)
    fee = ceil_fraction(Fraction(amount_in * fee_bps, 10000)) if fee_bps else 0
    protocol = (fee * protocol_bps) // fee_bps if fee_bps else 0
    net = amount_in - fee
    out = (rout * net) // (rin + net)
    if rin + amount_in - protocol > MAX or bucket + protocol > MAX:
        return rejected(s, RESULT_ABOVE_MAX)
    if out == 0:
        return rejected(s, ZERO_OUTPUT)
    if out < min_out:
        return rejected(s, BELOW_MIN_OUT)
    new = dict(s)
    new["reserve_" + side_in] = rin + amount_in - protocol
    new["reserve_" + side_out] = rout - out
    new["protocol_bucket_" + side_in] = bucket + protocol
    return {"status": OK, "state": new, "outputs": {
        "fee": fee,
        "protocol_fee": protocol,
        "lp_fee": fee - protocol,
        "net_in": net,
        "amount_out": out,
        "residue_out_numerator": (rout * net) % (rin + net),
    }}


def apply(s: dict, step: dict) -> dict:
    op = step["op"]
    if op == "initial_deposit":
        return initial_deposit(s, step["who"], int(step["amount_a"]), int(step["amount_b"]))
    if op == "deposit":
        return deposit(s, step["who"], int(step["amount_a"]), int(step["max_b"]))
    if op == "redeem":
        return redeem(s, step["who"], int(step["shares"]))
    if op == "swap":
        return swap(s, step["direction"], int(step["amount_in"]), int(step["min_out"]))
    raise ValueError("unknown operation: %s" % op)
