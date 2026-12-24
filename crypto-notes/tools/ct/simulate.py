#!/usr/bin/env python3
"""Tests judge.py on simulated times (drift, clock steps, heavy tails, a counter that advances
by two, or by 100 with "simulate.py coarse"): no flags without a difference, and about nine of ten differences of the size of the
stated limit are flagged.  Takes about two minutes."""
import json, os, sys, tempfile
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import inputs, judge

_, NAMES = inputs.table("-", "sim", "Key:48,Other:48", 0)
GRAIN = 100 if "coarse" in sys.argv else 2
FIRST = inputs.REFERENCE + len(inputs.DELAYS)
SHIFTED, LATE = range(FIRST, FIRST + 8), range(FIRST + 8, FIRST + 16)


def process(seed, shift, late, odd, effect=None):
    r, n = np.random.default_rng(seed), len(NAMES) * inputs.MEMBERS
    record = np.repeat(np.concatenate([r.permutation(n) for _ in range(150)]), 2)
    group, calls = record // inputs.MEMBERS, len(record)
    shared = np.repeat(r.random(calls // 500 + 1) < r.uniform(0.1, 0.6), 500)[:calls]
    cycles = 6000 + r.uniform(2, 6) * r.standard_t(4, calls) + 40 * (r.random(calls) < 0.03) + shared * r.normal(900, 60, calls)
    cycles += 5000 * r.exponential(1, calls) * (r.random(calls) < 0.002)
    for name, (_, steps, share) in inputs.DELAYS.items():
        cycles += steps * (group == NAMES.index(name)) * (r.random(calls) < share)
    cycles += shift * np.isin(group, SHIFTED) * (-1) ** group + 64 * np.isin(group, LATE) * (r.random(calls) < late / 100)
    cycles += 300 * (record == 5) * odd  # one unusual input in one process
    one = group == FIRST
    if effect == "quiet share":
        shared = shared | np.roll(one, 1) & (r.random(calls) < 0.2)
    cycles += {"mean90 rms": 3 * (-1) ** seed * one, "next": 3 * np.roll(one, 1), "early": -30 * one * (r.random(calls) < 0.05),
               "all classes": 0.25 * (-1) ** group * (group >= FIRST), "ref:scatter": r.normal(size=n)[record]}.get(effect, 0)
    clock = np.repeat(r.choice((1.3, 1.27), calls // 3000 + 1), 3000)[:calls] + np.cumsum(r.normal(0, 1e-6, calls))
    head = dict(lib="sim", set="-", op="sim", out=8, varies=0, distinct=128, records=n, calls=calls, seed=seed, ssbd=0, nops=180,
                stamp=36, cycles_per_tick=1.3, step=1.0, unit=1, extra=0, grain=GRAIN, counter="sim")
    with tempfile.NamedTemporaryFile(delete=False) as f:
        f.write(json.dumps(head).encode() + b"\n")
        for a in (np.zeros(n, "i4"), np.arange(n, dtype="u8"), (GRAIN * np.floor(cycles / clock / GRAIN + (r.random(calls) if GRAIN > 2 else 0.5)) + 36).astype("u4"),
                  ((440 + 450 * shared + r.exponential(10, calls)) / 1.3 + 36).astype("u2"), record.astype("u2")):
            a.tofile(f)
    result = judge.reduce(f.name, len(NAMES), 440)
    os.remove(f.name)
    return result


def series(seed, shift=0.0, late=0.0, odd=False, effect=None):
    return judge.judge([process(1000 * seed + i, shift, late, odd and i == 0, effect) for i in range(8)], NAMES)


def rule():
    """What becomes of a flag, and of an operation."""
    row = lambda e, error, z: dict(cls="c", history="other", state="quiet", figure="f", estimate=e, error=error, z=z, flag="flagged")
    cases = [(row(5, 1, 5), row(4, 1, 4), "stands"), (row(-5, 1, -5), row(-4, 1, -4), "stands"), (row(5, 1, 5), row(-4, 1, -4), "open"),
             (row(5, 1, 5), row(3, 1, 3), "open"), (row(5, 1, 5), row(1, 1, 1), "cleared"), (row(5, 1, 5), row(4, 2, 2), "open"),
             (row(5, 0, 5), row(1, 0, 2), "open"), (row(5, 0, 5), row(1, 0, 1), "cleared")]
    for first, repeat, _ in cases:
        judge.confirm([first], [repeat])
    limits = lambda **k: {f"limit_{a}_{s}": k.get(a, 1) for a in ("shift", "late", "scatter") for s in judge.STATES}
    verdicts = [judge.verdict([dict(flag=f)], c) for f, c in (("stands", limits()), ("open", limits()), ("flagged", limits()), ("cleared", limits()),
                                                              ("", limits(late=np.inf)), ("", limits(scatter=np.inf)), ("", limits(shift=np.inf)))]
    right = all(first["flag"] == want for first, _, want in cases) and verdicts == [
        "differs", "open", "open", "pass", "pass, no late limit", "pass, shift only", "noisy"]
    print("rule:", "as stated" if right else "WRONG")
    return right


if __name__ == "__main__":
    with ProcessPoolExecutor(4) as pool:
        null = list(pool.map(series, range(24)))
        shift, late = (np.median([c[k] for _, c in null]) for k in ("limit_shift_quiet", "limit_late_quiet"))
        found = list(pool.map(series, range(100, 124), [shift] * 24, [late] * 24))
        odd = list(pool.map(series, range(200, 212), [0] * 12, [0] * 12, [True] * 12))
        effects = ("mean90 rms", "next", "early", "all classes", "ref:scatter", "quiet share") * (GRAIN == 2)
        each = list(pool.map(series, range(300, 306), [0] * 6, [0] * 6, [False] * 6, effects))
    missed = [e for e, (rows, _) in zip(effects, each) if not any(r["flag"] and e in (r["cls"], r["history"], r["figure"]) for r in rows)]
    print("effects that one figure has to see: missed", missed)
    z = np.array([r["z"] for rows, _ in null for r in rows if r["figure"] in judge.FIGURES and not r["cls"].startswith("delay")])
    flags = sum(c["flags"] for _, c in null)
    print(f"no difference: {sum(c['figures'] for _, c in null)} figures, {flags} flagged; z has deviation {z.std():.3f}, "
          f"{(abs(z) > 3).mean():.4f} beyond 3 (normal law 0.0027)")
    seen = lambda groups, figures: np.mean([any(r["flag"] and r["cls"] == NAMES[g] and r["history"] == h and r["state"] == "quiet" and r["figure"] in figures
                                                for r in rows) for rows, _ in found for g in groups for h in ("other", "same")])
    a, b = seen(SHIFTED, ("median", "mean90")), seen(LATE, ("late", "mean90", "median"))
    print(f"shift of {shift:.3f} cycles, either way: flagged in {a:.2f}; " + (f"{late:.3f}% of the calls late: flagged in {b:.2f}" if late < 100 else "no limit for late calls"))
    single = np.mean([any(r["flag"] and r["cls"] == "single input" and r["note"] == "ref:0" for r in rows) for rows, _ in odd])
    print(f"one input of one process always 300 cycles late: flagged in {single:.2f}")
    r = np.random.default_rng(0)
    means = lambda size: [(y, np.stack([y, y])) for y in r.normal(size=(8, 256)) + size]
    limit = judge.finer(means(0))["limit"]
    none, half, twice = (np.mean([judge.finer(means(k * limit * r.normal(size=256)))["z"] > judge.FLAG for _ in range(2000)]) for k in (0, 1, 2))
    print(f"finer test: flagged in {none:.4f} without a difference, {half:.2f} at the limit, {twice:.2f} at twice the limit")
    sys.exit(not (rule() and not missed and single > 0.9 and flags <= 2 and 0.9 < z.std() < 1.1 and a > 0.8 and b > 0.8 and none < 0.002 and 0.35 < half < 0.65 and twice > 0.99))
