"""PL-05 runner. Offline, standard library only, no clock, no random module, no floats in results.

    python run_pl05.py --check       recompute everything in a temporary folder and compare it with
                                     the files here and with SHA256SUMS (writes nothing here)
    python run_pl05.py --write       recompute everything and replace the result files here
    python run_pl05.py --out DIR     recompute everything into DIR

Exit code 0 means: every variant kept its rules on every case, every negative control was caught,
and (with --check) every file is byte-identical.
"""

import argparse
import csv
import hashlib
import io
import json
import platform
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
from pathlib import Path

import pricing_model as pm
from pricing_model import BPS_DEN, MAX_PRICE, POS_SCALE, U64, VARIANTS, Inputs

HERE = Path(__file__).resolve().parent
SOURCES = ["pricing_model.py", "run_pl05.py", "test_pl05.py"]
OUTPUTS = ["vectors.json", "results.csv", "summary.csv", "summary.json", "negative_controls.json"]
SEED = "PL-05/v1"
SWEEP_CHUNKS = 8
SWEEP_CHUNK_SIZE = 5_000
WORKERS = 4

BASE = dict(side="buy", mark=1_000_000, real=1_000_000, qty=1_000_000, max_fill=1_000_000_000, half_spread=4,
            impact=0, rate=0, age=0, max_age=60, band=BPS_DEN, same_extra=0, other=0)
RULES = {v.name: pm.rules_for(v) for v in VARIANTS}


# ---------------------------------------------------------------- deterministic numbers

class Draw:
    """Numbers from SHA-256 of a label and a counter: the same on every Python version and system."""

    def __init__(self, label):
        self.label, self.count = label, 0

    def below(self, n):
        self.count += 1
        digest = hashlib.sha256(f"{SEED}|{self.label}|{self.count}".encode()).digest()
        return int.from_bytes(digest, "big") % n

    def between(self, low, high):
        return low + self.below(high - low + 1)

    def spread_out(self, high):
        """From 1 to high, about as many small numbers as large ones."""
        return min(high, self.between(1, 1 << self.between(0, high.bit_length())))

    def pick(self, items):
        return items[self.below(len(items))]


def dec(x, places=9):
    """A Fraction as a decimal string, rounded half to even. No floats."""
    n = round(Fraction(x) * 10 ** places)
    whole, rest = divmod(abs(n), 10 ** places)
    return f"{'-' if n < 0 else ''}{whole}.{rest:0{places}d}"


def frac(x):
    x = Fraction(x)
    return f"{x.numerator}/{x.denominator}"


# ---------------------------------------------------------------- the committed vectors

def random_quote(d):
    """Mostly answerable asks: spreads of up to some hundred bps, a real price inside the band."""
    mark = d.spread_out(MAX_PRICE)
    impact, band = d.between(0, 50), d.between(0, 2000)
    max_fill = d.spread_out(500_000_000 // max(impact, 1))
    age = d.between(0, 120)
    gap = mark * d.between(0, band) // BPS_DEN
    real = min(MAX_PRICE, max(1, mark + d.pick((-1, 1)) * gap))
    v = Inputs(d.pick(("buy", "sell")), mark, real, d.between(1, 2 * max_fill), max_fill, d.between(0, 100), impact,
               d.between(0, 200), age, max(1, age + d.between(0, 120)), band, 0, 0)
    if d.below(3):
        mine = pm.filled(v) * mark
        v = v._replace(same_extra=d.below(mine + 1), other=d.between(1, 3 * mine))
    return v


def random_wide(d):
    """Anywhere inside the stated bounds, up to the 64-bit limits."""
    while True:
        rate = d.spread_out(U64 - 1) if d.below(2) else 0
        max_age = d.spread_out((U64 - 1) // max(rate, 1))
        v = Inputs(d.pick(("buy", "sell")), d.spread_out(MAX_PRICE), d.spread_out(MAX_PRICE), d.spread_out(U64 - 1),
                   d.spread_out(U64 - 1), d.between(0, BPS_DEN), d.pick((0, 1, d.between(0, BPS_DEN))), rate,
                   d.between(0, max_age), max_age, d.between(0, BPS_DEN),
                   d.pick((0, d.spread_out(pm.MAX_SIDE_VALUE))), d.pick((0, d.spread_out(pm.MAX_SIDE_VALUE))))
        if pm.refusal(v) is None:
            return v


def with_final_residue(d, residue, large):
    """mark * share leaves exactly this remainder modulo 10^6, with no other rounding on the way."""
    while True:
        half, rate = d.between(0, 60), d.between(1, 99)
        share = 100 * half + rate
        if share % 2 and share % 5:
            break
    mark = residue * pow(share, -1, pm.SHARE_DEN) % pm.SHARE_DEN
    mark += pm.SHARE_DEN * (d.between(10_000, 900_000) if large else d.between(1, 9))
    return dict(mark=mark, real=mark, half_spread=half, rate=rate, age=1)


def with_impact_residue(d, residue):
    while True:
        impact = d.between(1, 99)
        if impact % 2 and impact % 5:
            break
    quantity = residue * pow(impact, -1, POS_SCALE) % POS_SCALE + POS_SCALE * d.between(1, 4)
    mark = BPS_DEN * d.between(1, 10 ** 6)
    return dict(mark=mark, real=mark, qty=quantity, impact=impact)


def build_vectors():
    out = []

    def add(category, note="", **change):
        out.append((f"{category}-{sum(c == category for _, c, _, _ in out) + 1:03d}", category, note,
                    Inputs(**dict(BASE, **change))))

    # worked by hand; the expected numbers are literals in test_pl05.py
    add("anchor", "page example: 2 bps and 0.5 bps for each of 4 units of age", half_spread=2, rate=50, age=4, real=1_000_100)
    add("anchor", "the same for a seller", side="sell", half_spread=2, rate=50, age=4, real=1_000_100)
    add("anchor", "nothing to round", mark=100_000_000, real=100_000_000)
    add("anchor", "0.9999 ticks", mark=9_999, real=9_999, half_spread=1)
    add("anchor", "0.5 ticks, even below", mark=5_000, real=5_000, half_spread=1)
    add("anchor", "1.5 ticks, odd below", mark=15_000, real=15_000, half_spread=1)
    add("anchor", "impact just under 1 bps", mark=100_000_000, real=100_000_000, qty=999_999, half_spread=0, impact=1)
    add("anchor", "3 bps, two sides of nearly equal value", half_spread=3, other=999_999_000_000)

    for side in ("buy", "sell"):
        add("edge", "smallest price", side=side, mark=1, real=1)
        add("edge", "smallest price, zero spread", side=side, mark=1, real=1, half_spread=0)
        add("edge", "largest price, zero spread", side=side, mark=MAX_PRICE, real=MAX_PRICE, half_spread=0)
        add("edge", "largest price, 1 bps", side=side, mark=MAX_PRICE, real=MAX_PRICE, half_spread=1)
        add("edge", "real price one tick above", side=side, real=1_000_001)
        add("edge", "real price one tick below", side=side, real=999_999)
        add("edge", "real price at the far end", side=side, mark=1, real=MAX_PRICE)
        add("edge", "quantity 1", side=side, qty=1, impact=BPS_DEN)
        add("edge", "largest quantity, cut to the fill limit", side=side, qty=U64 - 1, impact=7)
        add("edge", "largest quantity and fill limit, impact 1", side=side, qty=U64 - 1, max_fill=U64 - 1, impact=1)
        add("edge", "half-spread 100%", side=side, half_spread=BPS_DEN)
        add("edge", "half-spread 99.99%", side=side, half_spread=BPS_DEN - 1)
        add("edge", "band 0, zero spread", side=side, half_spread=0, band=0)
        add("edge", "band 0, some spread", side=side, band=0)
        add("edge", "age at its limit", side=side, rate=100, age=60)
        add("edge", "share 2^64-1 at the smallest price", side=side, mark=1, real=1, half_spread=0, rate=U64 - 1, age=1, max_age=1)
        add("edge", "share 2^64-1 at the largest price", side=side, mark=MAX_PRICE, real=MAX_PRICE, half_spread=0,
            rate=U64 - 1, age=1, max_age=1)
        add("edge", "distance just below 2^64", side=side, mark=SHARE_ONE, real=SHARE_ONE, half_spread=0, rate=U64 - 1, age=1, max_age=1)
        add("edge", "distance first at 2^64 or above", side=side, mark=SHARE_ONE + 1, real=SHARE_ONE + 1, half_spread=0,
            rate=U64 - 1, age=1, max_age=1)
        add("edge", "largest values on both sides", side=side, mark=MAX_PRICE, real=MAX_PRICE, qty=U64 - 1, max_fill=U64 - 1,
            half_spread=BPS_DEN - 1, same_extra=pm.MAX_SIDE_VALUE, other=pm.MAX_SIDE_VALUE)
        add("edge", "exact price just below the largest, for a buyer", side=side, mark=999_600_159_936, real=999_600_159_936)
        add("edge", "exact price just above the largest, for a buyer", side=side, mark=999_600_159_937, real=999_600_159_937)
        add("edge", "seller distance about the whole price", side=side, mark=3, real=3, half_spread=BPS_DEN - 1)

    for side in ("buy", "sell"):
        add("edge", "share 2^64-1, largest price and largest values on both sides", side=side, mark=MAX_PRICE, real=MAX_PRICE,
            qty=U64 - 1, max_fill=U64 - 1, half_spread=0, rate=U64 - 1, age=1, max_age=1,
            same_extra=pm.MAX_SIDE_VALUE, other=pm.MAX_SIDE_VALUE)

    refused = [("mark", dict(mark=0)), ("mark", dict(mark=MAX_PRICE + 1)), ("real", dict(real=0)),
               ("real", dict(real=MAX_PRICE + 1)), ("qty", dict(qty=0)), ("qty", dict(qty=U64)),
               ("max_fill", dict(max_fill=0)), ("max_fill", dict(max_fill=U64)), ("half_spread", dict(half_spread=BPS_DEN + 1)),
               ("half_spread", dict(half_spread=-1)), ("impact", dict(impact=BPS_DEN + 1)), ("band", dict(band=BPS_DEN + 1)),
               ("rate_or_max_age", dict(max_age=0)), ("rate_or_max_age", dict(rate=U64)), ("age", dict(age=61)),
               ("side", dict(side="hold")), ("side_value", dict(other=pm.MAX_SIDE_VALUE + 1)),
               ("settings_overflow", dict(half_spread=0, rate=1 << 63, max_age=2)),
               ("settings_overflow", dict(half_spread=1, rate=U64 - 1, max_age=1)),
               ("settings_overflow", dict(max_fill=U64 - 1, impact=BPS_DEN))]
    for why, change in refused:
        add("refused", why, **change)

    d = Draw("residue")
    for residue in (0, 1, 499_999, 500_000, 500_001, 999_999):
        for large in (False, True):
            for side in ("buy", "sell"):
                for _ in range(4):
                    add("residue", f"final remainder {residue}", side=side, **with_final_residue(d, residue, large))
    d = Draw("impact")
    for residue in (0, 1, 499_999, 500_000, 500_001, 999_999):
        for side in ("buy", "sell"):
            for _ in range(3):
                add("impact", f"impact remainder {residue}", side=side, **with_impact_residue(d, residue))

    d = Draw("two-sided")
    for half in (1, 2, 3, 4, 5, 7, 9, 25, 99, BPS_DEN - 1):
        for side in ("buy", "sell"):
            mark = BPS_DEN * d.between(100, 10 ** 7)
            mine = BASE["qty"] * mark
            for note, other in (("equal values", mine), ("just under", mine - 1), ("just over", mine + 1),
                                ("a third", mine // 3), ("one tick on the other side", 1)):
                add("two-sided", f"half-spread {half}, {note}", side=side, mark=mark, real=mark, half_spread=half, other=other)

    d = Draw("band")
    for side in ("buy", "sell"):
        for _ in range(6):
            half = d.between(1, 40)
            mark = d.between(10 ** 5, 10 ** 8)
            mark += mark % 10 == 0                       # so that the band's edge is rarely a whole tick
            limit = mark * half // BPS_DEN
            sign = 1 if side == "buy" else -1
            add("band", "spread equal to the band", side=side, mark=mark, real=mark, half_spread=half, band=half)
            add("band", "spread 0.01 bps above the band", side=side, mark=mark, real=mark, half_spread=half, band=half, rate=1, age=1)
            add("band", "spread 0.01 bps below the band", side=side, mark=mark, real=mark, half_spread=half - 1, band=half, rate=99, age=1)
            add("band", "real price on the last tick inside", side=side, mark=mark, real=mark + sign * limit, half_spread=0, band=half)
            add("band", "real price on the first tick outside", side=side, mark=mark, real=mark + sign * (limit + 1), half_spread=0, band=half)

    d = Draw("random-quote")
    for _ in range(140):
        add("random", "ordinary range", **random_quote(d)._asdict())
    d = Draw("random-wide")
    for _ in range(60):
        add("random", "whole range", **random_wide(d)._asdict())
    return out


SHARE_ONE = pm.SHARE_DEN    # at this mark the distance in ticks is the share itself


# ---------------------------------------------------------------- statistics

class Stats:
    """Errors of one variant over a set of cases. The error is integer minus exact, in the maker's favour."""

    def __init__(self):
        self.cases = self.both = self.only_int = self.only_exact = self.neither = self.exact_hits = self.above = self.below = 0
        self.low = self.high = self.bps = self.of_mark = (Fraction(0), "")
        self.use_low, self.use_high = Fraction(1), Fraction(0)
        self.widths = {}

    def add(self, name, variant, v, q, x):
        self.cases += 1
        if q.status == "ok" and x.status == "ok":
            self.both += 1
            error = q.distance - x.distance
            self.exact_hits += error == 0
            self.above += error > 0
            self.below += error < 0
            if error < self.low[0]:
                self.low = (error, name)
            if error > self.high[0]:
                self.high = (error, name)
            bps = abs(error) * BPS_DEN / x.price
            if bps > self.bps[0]:
                self.bps = (bps, name)
            of_mark = abs(error) * BPS_DEN / v.mark
            if of_mark > self.of_mark[0]:
                self.of_mark = (of_mark, name)
        elif q.status == "ok":
            self.only_int += 1
        elif x.status == "ok":
            self.only_exact += 1
        else:
            self.neither += 1
        if x.distance is not None:
            error = q.distance - x.distance
            low, _, high, _ = pm.error_interval(variant, v)
            place = (error - low) / (high - low)
            self.use_low, self.use_high = min(self.use_low, place), max(self.use_high, place)

    def merge(self, other):
        for key in ("cases", "both", "only_int", "only_exact", "neither", "exact_hits", "above", "below"):
            setattr(self, key, getattr(self, key) + getattr(other, key))
        self.low = min(self.low, other.low, key=lambda e: e[0])
        self.high = max(self.high, other.high, key=lambda e: e[0])
        self.bps = max(self.bps, other.bps, key=lambda e: e[0])
        self.of_mark = max(self.of_mark, other.of_mark, key=lambda e: e[0])
        self.use_low, self.use_high = min(self.use_low, other.use_low), max(self.use_high, other.use_high)
        for key, bits in other.widths.items():
            self.widths[key] = max(self.widths.get(key, 0), bits)

    def row(self, scope, name):
        worst = max((-self.low[0], self.low[1]), self.high, key=lambda e: e[0])
        return {"scope": scope, "variant": name, "cases": self.cases, "quoted_by_both": self.both,
                "quoted_only_by_integer": self.only_int, "quoted_only_by_exact": self.only_exact,
                "refused_by_both": self.neither, "distance_exact": self.exact_hits,
                "distance_above_exact": self.above, "distance_below_exact": self.below,
                "max_abs_error_ticks": dec(worst[0]), "max_abs_error_case": worst[1],
                "most_below_exact_ticks": dec(self.low[0]), "most_above_exact_ticks": dec(self.high[0]),
                "max_abs_error_bps_of_mark": dec(self.of_mark[0]), "max_bps_of_mark_case": self.of_mark[1],
                "max_abs_error_bps_of_price": dec(self.bps[0]), "max_bps_of_price_case": self.bps[1],
                "bound_used_from": dec(self.use_low, 6), "bound_used_to": dec(self.use_high, 6)}


def magnitude(mark):
    """1-2 digits, 3-4 digits, ... of the mark: small prices make one tick large in bps."""
    k = (len(str(mark)) - 1) // 2
    return f"sweep, mark 10^{2 * k} to 10^{2 * k + 2}" if k < 6 else "sweep, mark 10^12"


# ---------------------------------------------------------------- the checks

def check_residues(mode):
    """div(n, 10^6, mode) against its definition, on every remainder and both parities of the quotient.

    div(n + 2d, d) = div(n, d) + 2 for every mode here, so this covers every n for this divisor.
    """
    d, div, bad = pm.SHARE_DEN, pm.div, 0
    for parity in (0, 1):
        base = parity * d
        for r in range(d):
            got = div(base + r, d, mode) - parity
            if mode == "floor":
                want = 0
            elif mode == "ceil":
                want = 1 if r else 0
            elif 2 * r != d:
                want = 1 if 2 * r > d else 0
            else:
                want = 1 if mode == "half_up" else parity
            bad += got != want
    return {"check": f"rounding primitive, {mode}, divisor 10^6, every remainder, both parities", "cases": 2 * d, "failures": bad}


def check_small_divisors(_):
    cases = bad = 0
    oracle = {"floor": lambda n, d: n // d, "ceil": lambda n, d: -(-n // d),
              "half_up": lambda n, d: (2 * n + d) // (2 * d), "half_even": lambda n, d: round(Fraction(n, d))}
    for d in range(1, 41):
        for n in range(4 * d):
            for mode, f in oracle.items():
                cases += 1
                bad += pm.div(n, d, mode) != f(n, d)
    return {"check": "rounding primitive, divisors 1 to 40, all n below 4 times the divisor", "cases": cases, "failures": bad}


def check_small_grid(part):
    """Every combination of small half-spreads, side values and impact remainders, at four marks."""
    cases = bad = 0
    staged = [v for v in VARIANTS if v.family != "single"]
    for half in range(part, 17, 4):
        for mine in range(1, 13):
            for other in range(0, 13):
                for fill in (1, 499_999, 500_000, 500_001, 999_999, 1_000_000):
                    for mark in (1, 9_999, 10_000, 1_000_000):
                        # one unit of value is fill * mark, so that mine : other is a ratio of small numbers
                        unit = fill * mark
                        v = Inputs("buy", mark, mark, fill, fill, half, 1, 0, 0, 1, BPS_DEN, (mine - 1) * unit, other * unit)
                        x = pm.exact_distance(v)
                        for variant in staged:
                            cases += 1
                            got = pm.int_distance(v, RULES[variant.name])
                            bad += not pm.inside(got - x, pm.error_interval(variant, v))
                            if variant.name == "bps_floor":
                                bad += got != pm.page_distance(v)
    return {"check": "error bounds of bps_* and q8_*, small grid", "cases": cases, "failures": bad}


def check_sweep(chunk):
    """Deterministic pseudo-random cases: four in five ordinary, one in five over the whole range."""
    d = Draw(f"sweep-{chunk}")
    stats, failures, properties, broken = {}, 0, 0, 0
    for i in range(SWEEP_CHUNK_SIZE):
        v = random_wide(d) if i % 5 == 4 else random_quote(d)
        name = f"sweep-{chunk}-{i}"
        x = pm.exact_quote(v)
        scopes = ("sweep", magnitude(v.mark))
        for variant in VARIANTS:
            total = stats.setdefault((scopes[0], variant.name), Stats())
            q = pm.int_quote(v, RULES[variant.name], total.widths)
            failures += len(pm.violations(variant, v, q, x.distance))
            total.add(name, variant, v, q, x)
            stats.setdefault((scopes[1], variant.name), Stats()).add(name, variant, v, q, x)
        if i % 5 == 0:
            n, b = page_properties(v)
            properties, broken = properties + n, broken + b
    return stats, failures, properties, broken


def page_properties(v):
    """Two sentences of the page, asked of every variant: OlderIsNeverCheaper and the widest distance."""
    cases = bad = 0
    widest = v._replace(qty=v.max_fill, age=v.max_age, same_extra=0, other=0)
    for variant in VARIANTS:
        r = RULES[variant.name]
        now = pm.int_distance(v, r)
        for age in {0, v.age // 2, max(v.age - 1, 0)}:
            cases += 1
            bad += pm.int_distance(v._replace(age=age), r) > now
        cases += 1
        bad += now > pm.int_distance(widest, r)
    return cases, bad


def run_controls(cases):
    out = []
    for name, (wrong, (variant, rules)) in pm.NEGATIVE_CONTROLS.items():
        caught, differs, by_rule, by_category, first = 0, 0, {}, {}, None
        for case, category, _, v, x in cases:
            q = pm.int_quote(v, rules)
            differs += q != pm.int_quote(v, RULES[variant.name])
            broken = pm.violations(variant, v, q, x.distance)
            for rule in broken:
                by_rule[rule] = by_rule.get(rule, 0) + 1
            if broken:
                caught += 1
                by_category[category] = by_category.get(category, 0) + 1
                first = first or {"case": case, "broken_rules": broken, "distance": str(q.distance),
                                  "status": q.status, "exact_distance": dec(x.distance)}
        out.append({"control": name, "what_is_wrong": wrong, "claims_to_be": variant.name, "caught": caught > 0,
                    "vectors_where_it_differs": differs, "vectors_that_catch_it": caught,
                    "caught_by_rule": dict(sorted(by_rule.items())), "caught_by_category": dict(sorted(by_category.items())),
                    "first_catch": first})
    return out


# ---------------------------------------------------------------- putting it together

def compute(progress=print):
    """All result files as {name: bytes}, and the list of problems found."""
    problems = []
    cases = [(name, category, note, v, pm.exact_quote(v)) for name, category, note, v in build_vectors()]
    names = [c[0] for c in cases]
    if len(set(names)) != len(names) or len({c[3] for c in cases}) != len(cases):
        problems.append("two vectors are the same")

    stats, rows, failures, properties, broken = {}, [], 0, 0, 0
    for name, category, _, v, x in cases:
        for variant in VARIANTS:
            total = stats.setdefault(("vectors", variant.name), Stats())
            q = pm.int_quote(v, RULES[variant.name], total.widths)
            failures += len(pm.violations(variant, v, q, x.distance))
            total.add(name, variant, v, q, x)
            both = q.status == x.status == "ok"
            error = None if x.distance is None else q.distance - x.distance
            rows.append({"case": name, "category": category, "side": v.side, "variant": variant.name, "status": q.status,
                         "exact_status": x.status, "distance": "" if q.distance is None else q.distance,
                         "price": q.price if q.status == "ok" else "",
                         "distance_error_ticks": "" if error is None else dec(error),
                         "price_error_bps": dec(error * BPS_DEN / x.price) if both else ""})
        if x.distance is not None:
            n, b = page_properties(v)
            properties, broken = properties + n, broken + b
        elif any(pm.int_quote(v, RULES[variant.name]).status != x.status for variant in VARIANTS):
            problems.append(f"{name}: an input refusal differs between variants")
    vector_failures = failures
    progress(f"vectors: {len(cases)} cases x {len(VARIANTS)} variants, rule violations {failures}")

    controls = run_controls(cases)
    missed = [c["control"] for c in controls if not c["caught"]]
    progress(f"negative controls: {len(controls) - len(missed)} of {len(controls)} caught")

    with ProcessPoolExecutor(WORKERS) as pool:
        sweeps = [pool.submit(check_sweep, k) for k in range(SWEEP_CHUNKS)]
        grids = [pool.submit(check_small_grid, k) for k in range(4)]
        exhaustive = [pool.submit(check_residues, mode) for mode in pm.MODES] + [pool.submit(check_small_divisors, 0)]
        exhaustive = [f.result() for f in exhaustive]
        grids = [f.result() for f in grids]
        exhaustive.append(dict(grids[0], cases=sum(g["cases"] for g in grids), failures=sum(g["failures"] for g in grids)))
        sweep_failures = 0
        for future in sweeps:                      # always merged in the same order
            part, bad, n, b = future.result()
            sweep_failures, properties, broken = sweep_failures + bad, properties + n, broken + b
            for key, value in part.items():
                stats.setdefault(key, Stats()).merge(value)
    progress(f"sweep: {SWEEP_CHUNKS * SWEEP_CHUNK_SIZE} cases x {len(VARIANTS)} variants, rule violations {sweep_failures}")
    for e in exhaustive:
        progress(f"{e['check']}: {e['cases']} cases, failures {e['failures']}")
    progress(f"page properties: {properties} comparisons, failures {broken}")

    problems += [f"negative control not caught: {m}" for m in missed]
    problems += [f"failed: {e['check']}" for e in exhaustive if e["failures"]]
    for label, count in (("vectors", vector_failures), ("sweep", sweep_failures), ("page properties", broken)):
        if count:
            problems.append(f"{label}: {count} rule violations")

    order = {v.name: i for i, v in enumerate(VARIANTS)}
    scopes = ["vectors", "sweep"] + sorted({s for s, _ in stats} - {"vectors", "sweep"}, key=lambda s: int(s.split("^")[1].split()[0]))
    table = [stats[s, n].row(s, n) for s in scopes for n in order if (s, n) in stats]
    widths = {n: {k: max(stats["vectors", n].widths.get(k, 0), stats["sweep", n].widths.get(k, 0))
                  for k in sorted({*stats["vectors", n].widths, *stats["sweep", n].widths})} for n in order}

    categories = {}
    for _, category, _, _, _ in cases:
        categories[category] = categories.get(category, 0) + 1
    vectors = {"schema": "pl05/vectors/v1", "note": "Synthetic. Whole numbers are strings, because some exceed 2^53.",
               "seed": SEED, "categories": categories,
               "vectors": [{"case": name, "category": category, "note": note,
                            "input": {k: n if isinstance(n, str) else str(n) for k, n in v._asdict().items()},
                            "exact_status": x.status, "exact_distance": None if x.distance is None else frac(x.distance),
                            "exact_price": None if x.price is None else frac(x.price)} for name, category, note, v, x in cases]}
    summary = {
        "schema": "pl05/summary/v1", "slot": "PL-05", "issue": "https://github.com/Solizardking/Crust/issues/471",
        "label": "model-level arithmetic check, synthetic inputs, no program was run",
        "pinned": {"crust": "70cb54b6d86a9ab56465de844a9b5a422a8e7ef7",
                   "percolator_lean": "8b22ba20ec602c8fe41be3a4f5d6a2fc41a1ebc9",
                   "formula_page": "Percolator/Matchers/Audit/PropAmm.lean",
                   "formula_page_git_blob": "7b179a3de0be24c9aca5eb2e1353e3ecd6b07780",
                   "formula_page_sha256": "6dc6ecc3f47ccece8bce956e6969dd043f16d0b46e5b9455da629d68e449bac2"},
        "constants": {"POS_SCALE": POS_SCALE, "BPS_DEN": BPS_DEN, "MAX_PRICE": MAX_PRICE, "SHARE_DEN": pm.SHARE_DEN},
        "tally": {"vectors": len(cases), "vector_categories": categories, "variants": len(VARIANTS),
                  "vector_checks": len(rows), "vector_rule_violations": vector_failures,
                  "sweep_cases": SWEEP_CHUNKS * SWEEP_CHUNK_SIZE, "sweep_checks": SWEEP_CHUNKS * SWEEP_CHUNK_SIZE * len(VARIANTS),
                  "sweep_rule_violations": sweep_failures, "page_property_comparisons": properties,
                  "page_property_failures": broken, "negative_controls": len(controls),
                  "negative_controls_caught": len(controls) - len(missed)},
        "exhaustive": exhaustive, "widest_numerator_bits_seen": widths,
        "results": [r for r in table if r["scope"] in ("vectors", "sweep")], "problems": problems}

    def as_json(data):
        return (json.dumps(data, indent=1, ensure_ascii=True) + "\n").encode("ascii")

    def as_csv(data):
        text = io.StringIO()
        writer = csv.DictWriter(text, list(data[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(data)
        return text.getvalue().encode("ascii")

    files = {"vectors.json": as_json(vectors), "results.csv": as_csv(rows), "summary.csv": as_csv(table),
             "summary.json": as_json(summary),
             "negative_controls.json": as_json({"schema": "pl05/negative-controls/v1", "controls": controls})}
    return files, problems


def sums(files, source=HERE):
    digests = {name: hashlib.sha256((source / name).read_bytes()).hexdigest() for name in SOURCES}
    digests.update({name: hashlib.sha256(files[name]).hexdigest() for name in OUTPUTS})
    return "".join(f"{digests[name]}  {name}\n" for name in SOURCES + OUTPUTS)


def compare(folder, files):
    """Differences between the freshly computed files and those in folder."""
    wrong = []
    for name in OUTPUTS:
        path = folder / name
        if not path.is_file():
            wrong.append(f"{name}: missing")
        elif path.read_bytes() != files[name]:
            wrong.append(f"{name}: differs from the recomputed file")
    path = folder / "SHA256SUMS"
    if not path.is_file():
        wrong.append("SHA256SUMS: missing")
    else:
        listed = path.read_bytes().decode("ascii").splitlines()
        for line in sums(files, folder).splitlines():
            if line not in listed:
                wrong.append(f"SHA256SUMS: no matching line for {line.split()[1]}")
        if len(listed) != len(SOURCES + OUTPUTS):
            wrong.append("SHA256SUMS: unexpected number of lines")
    return wrong


def save(folder, files):
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (folder / name).write_bytes(data)
    (folder / "SHA256SUMS").write_bytes(sums(files).encode("ascii"))


def main(argv=None):
    parser = argparse.ArgumentParser(description="PL-05 PropAMM pricing arithmetic: recompute and compare.")
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--check", action="store_true", help="recompute and compare with the files here")
    what.add_argument("--write", action="store_true", help="recompute and replace the result files here")
    what.add_argument("--out", type=Path, help="recompute into this folder")
    args = parser.parse_args(argv)

    print(f"Python {platform.python_version()} ({platform.python_implementation()}), {platform.platform()}, {platform.machine()}")
    start = time.perf_counter()
    files, problems = compute()
    if args.check:
        with tempfile.TemporaryDirectory(prefix="pl05-") as folder:
            save(Path(folder), files)
            fresh = {name: (Path(folder) / name).read_bytes() for name in OUTPUTS}
        problems += compare(HERE, fresh)
    else:
        save(HERE if args.write else args.out, files)
    print(sums(files), end="")
    print(f"time: {time.perf_counter() - start:.1f} s")
    for problem in problems:
        print("PROBLEM:", problem)
    print("RESULT:", "FAIL" if problems else "PASS")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
