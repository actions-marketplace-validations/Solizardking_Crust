#!/usr/bin/env python3
"""PL-03 (Crust #471) exhaustive finite checker for the abstract
market-liveness / keeper-assumptions model in PracticalMarket.lean.

Synthetic fixtures only: fictitious units, no live markets, no
production parameters. Mirrors the Lean statements over finite ranges
so the claims are machine-checked even without a Lean toolchain, and
searches for counterexamples to stronger readings of the bounds.

Exit code 0 iff every check passes. Prints a JSON summary.
"""
import json
import sys

BPS_DEN = 10_000


def budget(mark, step_bps):
    return mark * step_bps // BPS_DEN


def keeper_fee(piece, liq_fee_bps, mm_bps):
    return piece * liq_fee_bps // mm_bps


def wind_down_enabled(age, max_staleness):
    return max_staleness < age


def practical(p):
    return (
        p["maxStaleness"] >= 32
        and p["maxMoveBps"] >= 2
        and p["markPrice"] * p["maxMoveBps"] >= 20_000
        and p["minKeeperFee"] > 0
        and p["minKeeperFee"] <= keeper_fee(p["minMm"], p["liqFeeBps"], p["mmBps"])
        and p["mmBps"] > 0
    )


checks = []


def record(name, ok, detail):
    checks.append({"check": name, "pass": bool(ok), "detail": detail})
    return ok


def main():
    all_ok = True

    # 1. No wind-down while fresh; K=4 censorship absorbed at >=32.
    ok = all(
        not wind_down_enabled(age, ms)
        for ms in range(0, 200)
        for age in range(0, ms + 1)
    )
    all_ok &= record("no_winddown_of_fresh (ms<200, age<=ms)", ok, "exhaustive")
    ok = all(not wind_down_enabled(4, ms) for ms in range(32, 500))
    all_ok &= record("practical_absorbs_K4 (32<=ms<500)", ok, "exhaustive")
    # Degenerate witness: maxStaleness=1, 2-slot gap enables wind-down.
    all_ok &= record("degenerate winddown witness ms=1 age=2",
                     wind_down_enabled(2, 1), "witness")

    # 2. Budget positivity: sufficient condition + full-step >= 2.
    ok = all(
        budget(mark, step) > 0
        for mark in range(0, 30001, 7)
        for step in range(0, 65)
        if mark * step >= BPS_DEN
    )
    all_ok &= record("budget_pos (mark*step>=10000)", ok, "exhaustive grid")
    ok = all(
        budget(mark, step) >= 2
        for mark in range(0, 30001, 7)
        for step in range(0, 65)
        if mark * step >= 20_000
    )
    all_ok &= record("budget_full_step_ge_two (mark*step>=20000)", ok,
                     "exhaustive grid")
    all_ok &= record("degenerate budget witness mark=100 step=1",
                     budget(100, 1) == 0, "witness")

    # 2b. Half-step caveat: 20000 <= mark*maxMoveBps does NOT imply
    # positive floored half-step budget for odd maxMoveBps; DOES for even.
    odd_counterexamples = [
        (mark, mv)
        for mv in range(3, 64, 2)
        for mark in range(0, 30001)
        if mark * mv >= 20_000 and budget(mark, mv // 2) == 0
    ]
    all_ok &= record(
        "half-step odd counterexample exists (e.g. mark=6667, mv=3)",
        (6667, 3) in odd_counterexamples and len(odd_counterexamples) > 0,
        f"{len(odd_counterexamples)} witnesses in grid; first={odd_counterexamples[:3]}",
    )
    ok = all(
        budget(mark, mv // 2) > 0
        for mv in range(2, 65, 2)
        for mark in range(0, 30001, 7)
        if mark * mv >= 20_000
    )
    all_ok &= record("half-step even case positive", ok, "exhaustive grid")

    # 3. Keeper fee monotonicity + floor.
    ok = all(
        keeper_fee(a, liq, mm) <= keeper_fee(b, liq, mm)
        for liq in (0, 1, 5, 50, 500)
        for mm in (1, 10, 1000, 10000)
        for a in range(0, 5000, 37)
        for b in range(a, 5000, 41)
    )
    all_ok &= record("keeperFee_mono", ok, "exhaustive grid")
    all_ok &= record("degenerate fee witness piece=1 liq=1 mm=10000",
                     keeper_fee(1, 1, 10000) == 0, "witness")

    # 4. PracticalMarket inhabited + promises hold on synthetic fixtures.
    fixtures = [
        {"name": "exampleParams (Lean)", "maxStaleness": 32, "markPrice": 10000,
         "maxMoveBps": 2, "minMm": 1000000, "liqFeeBps": 50, "mmBps": 1000,
         "minKeeperFee": 1000},
        {"name": "roomy", "maxStaleness": 128, "markPrice": 50000,
         "maxMoveBps": 10, "minMm": 2000000, "liqFeeBps": 100, "mmBps": 2000,
         "minKeeperFee": 5000},
        {"name": "tight-but-practical", "maxStaleness": 32, "markPrice": 10000,
         "maxMoveBps": 2, "minMm": 10000, "liqFeeBps": 100, "mmBps": 100,
         "minKeeperFee": 10000},
    ]
    fixture_results = []
    for p in fixtures:
        is_practical = practical(p)
        promises = (
            not wind_down_enabled(4, p["maxStaleness"])
            and budget(p["markPrice"], p["maxMoveBps"]) >= 2
            and all(
                keeper_fee(piece, p["liqFeeBps"], p["mmBps"]) >= p["minKeeperFee"]
                for piece in (p["minMm"], p["minMm"] * 2, p["minMm"] * 10)
            )
        )
        fixture_results.append({"fixture": p["name"], "practical": is_practical,
                                "promises_hold": promises})
        all_ok &= is_practical and promises
    record("practical fixtures inhabited + promises", all_ok, fixture_results)

    # 5. Degenerate parameter sets are NOT practical.
    degenerate = [
        {"name": "ms=1", "maxStaleness": 1, "markPrice": 10000, "maxMoveBps": 2,
         "minMm": 1000000, "liqFeeBps": 50, "mmBps": 1000, "minKeeperFee": 1000},
        {"name": "cheap mark", "maxStaleness": 32, "markPrice": 100,
         "maxMoveBps": 2, "minMm": 1000000, "liqFeeBps": 50, "mmBps": 1000,
         "minKeeperFee": 1000},
        {"name": "tiny minMm", "maxStaleness": 32, "markPrice": 10000,
         "maxMoveBps": 2, "minMm": 1, "liqFeeBps": 1, "mmBps": 10000,
         "minKeeperFee": 1},
    ]
    ok = all(not practical(p) for p in degenerate)
    all_ok &= record("degenerate sets excluded", ok,
                     [p["name"] for p in degenerate])

    summary = {"slot": "PL-03", "all_pass": bool(all_ok), "checks": checks}
    print(json.dumps(summary, indent=2))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
