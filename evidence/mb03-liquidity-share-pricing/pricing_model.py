#!/usr/bin/env python3
"""MB-03: liquidity share-pricing fairness model (offline, synthetic values only).

Pinned source: Solizardking/leveraged-prediction
  18d3d8dfddd5ce41c7e147033d9b953b9cdd6132
  programs/leveraged-prediction/src/math.rs
    shares_for_deposit(amount, equity_before, total_shares)
    assets_for_shares(shares, pool_balance, total_shares)
  instructions/deposit_liquidity.rs, instructions/execute_withdrawal.rs
    (equity_before = pool token account balance; is_no_risk() gate on both)

Model proof (exact integer arithmetic, no floats):
  Deposit, S>0, E>0, a>0:  s = floor(a*S/E), rejected if s == 0.
    (i)  s*E <= a*S, so price per share does not fall:
         (E+a)/(S+s) >= E/S   <=>   S*a >= E*s.
    (ii) Immediate withdrawal of all s returns
         out = floor(s*(E+a)/(S+s)) <= a,
         because s*(E+a) <= a*(S+s)  <=>  s*E <= a*S.
         Rounding loss a-out <= ceil(E/(S+s)): since s > a*S/E - 1,
         a - s*(E+a)/(S+s) = (a*S-E*s)/(S+s) < E/(S+s), and
         out > s*(E+a)/(S+s) - 1.
  Withdrawal, 0<w<=S:  out = floor(w*E/S) <= w*E/S, so remaining holders'
    price does not fall: (E-out)/(S-w) >= E/S  <=>  E*w >= S*out (w<S).
    Full exit w=S returns exactly E and leaves (0,0).
  First deposit, S=0: s = E+a (the program's own unit test pins
    shares_for_deposit(100,7,0)=107). There are no existing depositors to
    dilute, but any pre-existing pool balance E (e.g. transferred in before
    the first deposit, or left by a close-only emptying followed by a
    transfer) is credited to the first depositor. That is a stated boundary
    of the design, not a transfer from existing depositors.
  Errors, not wraps: amount==0, E==0 with S>0, s==0, w==0 or w>S are
    rejected; a*S and s*B are checked u128 multiplications in the Rust code
    (MathOverflow on overflow), and assets must fit u64.

This script checks the model exhaustively on small states, on deterministic
large values near the u64/u128 limits, and on multi-depositor sequences, and
requires deliberately broken (round-up) variants to be caught.
Label: model proof + exhaustive model check. Not a compiled-program test;
no live rollup, wallets, funds, oracle, custody or scheduler were exercised.
"""
import random
from fractions import Fraction

U64_MAX = 2**64 - 1
U128_MAX = 2**128 - 1


class Rejected(Exception):
    pass


def shares_for_deposit(a, e, s_total):
    if a == 0:
        raise Rejected("InvalidAmount")
    if s_total == 0:
        if e + a > U64_MAX:
            raise Rejected("MathOverflow")
        return e + a
    if e == 0:
        raise Rejected("InvalidConfig")
    if a * s_total > U128_MAX:
        raise Rejected("MathOverflow")
    s = (a * s_total) // e
    if s == 0:
        raise Rejected("InvalidAmount")
    return s


def assets_for_shares(w, balance, s_total):
    if w == 0 or w > s_total:
        raise Rejected("InvalidAmount")
    if w * balance > U128_MAX:
        raise Rejected("MathOverflow")
    out = (w * balance) // s_total
    if out > U64_MAX:
        raise Rejected("MathOverflow")
    return out


def ceil_div(x, y):
    return -((-x) // y)


def check_state(e, s_total, a):
    s = shares_for_deposit(a, e, s_total)
    # (i) existing holders not diluted by the deposit
    assert (e + a) * s_total >= e * (s_total + s)
    # (ii) round trip cannot extract; loss bound holds
    out = assets_for_shares(s, e + a, s_total + s)
    assert out <= a, (e, s_total, a, s, out)
    assert a - out <= ceil_div(e, s_total + s), (e, s_total, a, s, out)
    return s, out


def main():
    # Program's own unit vectors (math.rs tests at the pinned revision).
    assert shares_for_deposit(100, 0, 0) == 100
    assert shares_for_deposit(100, 7, 0) == 107
    assert shares_for_deposit(50, 200, 100) == 25
    assert assets_for_shares(25, 250, 125) == 50
    print("unit vectors from math.rs: 100, 107, 25, 50 OK")

    # Exhaustive small states: deposit fairness + round trip + loss bound,
    # and withdrawal fairness for every partial withdrawal size.
    n = 0
    for e in range(1, 301):
        for s_total in range(1, 301):
            for a in range(1, 301):
                if (a * s_total) // e == 0:
                    continue
                check_state(e, s_total, a)
                n += 1
    print(f"exhaustive deposit/round-trip E,S,a in 1..300: {n} cases OK")
    m = 0
    for e in range(1, 201):
        for s_total in range(1, 201):
            for w in range(1, s_total + 1):
                out = assets_for_shares(w, e, s_total)
                assert out * s_total <= w * e
                if w < s_total:
                    assert Fraction(e - out, s_total - w) >= Fraction(e, s_total)
                else:
                    assert out == e
                m += 1
    print(f"exhaustive withdrawals E,S in 1..200, all w<=S: {m} cases OK")

    # Deterministic large values, including near u64/u128 limits.
    rng = random.Random(420)
    big = 0
    cases = [
        (U64_MAX, U128_MAX // U64_MAX, 1),
        (1, U128_MAX, 1),
        (U64_MAX, 1, U64_MAX),
        (100_000_000_000, 100_000_000_000, 100_000_000_000),  # MIN_MARKET_EQUITY scale
        (100_000_000_000_000, 100_000_000_000_000, 1),        # MAX_MARKET_EQUITY scale
    ]
    for _ in range(200_000):
        # Exponents chosen so a*S usually fits u128 (as in reachable states,
        # where S is bounded by total deposits), while still spanning limits.
        cases.append((rng.randint(1, U64_MAX),
                      rng.randint(1, 2 ** rng.randint(1, 64)),
                      rng.randint(1, 2 ** rng.randint(1, 64))))
    for e, s_total, a in cases:
        try:
            check_state(e, s_total, a)
            big += 1
        except Rejected:
            pass  # dust (s==0) or checked-overflow rejection, never a wrap
    print(f"large/limit values: {big} accepted cases OK, rest rejected")

    # Multi-depositor sequences: price per share never falls across a
    # deposit or withdrawal (no external P&L in this model).
    seq = 0
    for trial in range(2_000):
        r = random.Random(10_000 + trial)
        pool, total, holders = 0, 0, {}
        for step in range(60):
            price_before = Fraction(pool, total) if total else None
            if total == 0 or r.random() < 0.55:
                a = r.randint(1, 10**6)
                try:
                    s = shares_for_deposit(a, pool, total)
                except Rejected:
                    continue
                pool += a
                total += s
                holders[step] = holders.get(step, 0) + s
            else:
                owner = r.choice([k for k, v in holders.items() if v > 0])
                w = r.randint(1, holders[owner])
                out = assets_for_shares(w, pool, total)
                pool -= out
                total -= w
                holders[owner] -= w
            if price_before is not None and total > 0:
                assert Fraction(pool, total) >= price_before
            assert sum(holders.values()) == total
            seq += 1
    print(f"multi-depositor sequences: {seq} steps OK, price never fell")

    # Error cases are rejections, not silent wraps or zero-share mints.
    for fn, args in [
        (shares_for_deposit, (0, 100, 100)),
        (shares_for_deposit, (1, 100, 50)),        # would mint 0 shares
        (shares_for_deposit, (100, 0, 50)),        # equity 0, shares exist
        (shares_for_deposit, (U64_MAX, 1, U128_MAX)),  # checked overflow
        (assets_for_shares, (0, 100, 100)),
        (assets_for_shares, (101, 100, 100)),
    ]:
        try:
            fn(*args)
        except Rejected:
            continue
        raise AssertionError(f"expected rejection: {fn.__name__}{args}")
    print("error cases: 6/6 rejected")

    # First-deposit boundary: pre-existing balance credited to first LP.
    assert shares_for_deposit(100, 7, 0) == 107
    assert assets_for_shares(107, 107, 107) == 107
    print("first deposit S=0,E=7,a=100: s=107, full exit returns 107 (boundary)")

    # Negative controls: round-up variants MUST extract value somewhere,
    # proving the checks above can actually fail.
    def shares_ceil(a, e, s_total):
        return ceil_div(a * s_total, e)

    def assets_ceil(w, balance, s_total):
        return ceil_div(w * balance, s_total)

    found_mint = found_out = None
    for e in range(1, 200):
        for s_total in range(1, 200):
            for a in range(1, 200):
                s = shares_ceil(a, e, s_total)
                if assets_for_shares(s, e + a, s_total + s) > a and not found_mint:
                    found_mint = (e, s_total, a, s,
                                  assets_for_shares(s, e + a, s_total + s))
                # Ceil withdrawal alone cannot beat the round-trip bound
                # (ceil of a value <= a is <= a), but it pays out more than
                # the exact share w*E/S, diluting the remaining holders.
                w = a % s_total + 1
                if w < s_total and assets_ceil(w, e, s_total) * s_total > w * e \
                        and not found_out:
                    found_out = (e, s_total, w, assets_ceil(w, e, s_total))
    assert found_mint and found_out
    print(f"negative control ceil-mint extracts (E,S,a,s,out)={found_mint}")
    print(f"negative control ceil-withdraw dilutes remaining (E,S,w,out)={found_out}")
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
