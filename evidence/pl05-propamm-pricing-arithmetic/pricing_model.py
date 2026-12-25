"""PL-05: PropAMM pricing arithmetic, exact and in integers. Standard library only.

This is a model. It restates, in Python, the pricing formulas that the public page
Percolator/Matchers/Audit/PropAmm.lean of aeyakovenko/percolator-lean states at commit
8b22ba20ec602c8fe41be3a4f5d6a2fc41a1ebc9 (Quote.half, Quote.impact, Quote.distance,
Quote.price, Quote.Fits, NeverOverflows). It copies no code and runs no program.

    exact     fractions.Fraction, no rounding anywhere: the neutral reference
    bps_*     every intermediate is a whole number of basis points, as on that page
    q8_*      the same stages, intermediates in 1/256 of a basis point
    single_*  one fraction, divided once at the end

Each integer family exists with four roundings: floor, ceil, half_up, half_even.
bps_floor is the page's own rule. All other variants are comparisons made for this report.
"""

import math
from fractions import Fraction
from typing import NamedTuple, Optional

POS_SCALE = 1_000_000           # quantity scale
BPS_DEN = 10_000                # basis points in one
MAX_PRICE = 1_000_000_000_000   # largest price, in ticks (1 tick = 10^-6 of the quote unit)
SHARE_DEN = 1_000_000           # the spread is a share of the mark in millionths (0.01 bps)
U64 = 1 << 64
MAX_ASKS = 8                    # asks in one request
MAX_SIDE_VALUE = (MAX_ASKS - 1) * (U64 - 1) * MAX_PRICE

MODES = ("floor", "ceil", "half_up", "half_even")
FAMILIES = {"bps": 0, "q8": 8, "single": None}   # fractional bits of a basis point


class Inputs(NamedTuple):
    """One synthetic ask with its settings. All numbers are made up."""
    side: str          # "buy" or "sell", from the taker's point of view
    mark: int          # ticks
    real: int          # ticks, the noted price
    qty: int           # asked quantity
    max_fill: int      # largest quantity per ask
    half_spread: int   # bps
    impact: int        # bps per POS_SCALE of quantity
    rate: int          # 0.01 bps per unit of age
    age: int           # units of age
    max_age: int
    band: int          # bps around the mark
    same_extra: int    # value at the mark of the other asks on this side
    other: int         # value at the mark of the asks on the opposite side


class Variant(NamedTuple):
    family: str
    mode: str

    @property
    def name(self):
        return f"{self.family}_{self.mode}"


VARIANTS = tuple(Variant(f, m) for f in FAMILIES for m in MODES)


class Rules(NamedTuple):
    """What an integer variant does. The negative controls change one field each."""
    frac_bits: Optional[int]
    half: str
    ratio: str
    impact: str
    final: str
    offset: int = 0            # added to the final result
    engine: str = "exact"      # "exact", "wrap64" or "binary64"
    unit: int = 100            # 0.01 bps in one bps
    discount: bool = True
    outward: bool = True       # the distance is added for a buyer, taken off for a seller
    worse: bool = True         # start from the worse of mark and real price for the taker
    band: str = "floor"


class Quote(NamedTuple):
    status: str                # "ok" or why there is no quote
    distance: Optional[object]
    price: Optional[object]


def rules_for(variant):
    m = variant.mode
    return Rules(FAMILIES[variant.family], m, m, m, m)


def div(n, d, mode):
    """n / d rounded to an integer, for n >= 0 and d > 0."""
    q, r = divmod(n, d)
    if mode == "floor":
        return q
    if mode == "ceil":
        return q + (r > 0)
    if mode == "half_up":
        return q + (2 * r >= d)
    if mode == "half_even":
        return q + (2 * r > d or (2 * r == d and q & 1))
    if mode == "half_down":    # only for a negative control
        return q + (2 * r > d)
    raise ValueError(mode)


def refusal(v):
    """Why these inputs are outside the stated bounds, or None."""
    if v.side not in ("buy", "sell"):
        return "side"
    if not 1 <= v.mark <= MAX_PRICE:
        return "mark"
    if not 1 <= v.real <= MAX_PRICE:
        return "real"
    if not 1 <= v.qty < U64:
        return "qty"
    if not 1 <= v.max_fill < U64:
        return "max_fill"
    if not 0 <= v.half_spread <= BPS_DEN:
        return "half_spread"
    if not 0 <= v.impact <= BPS_DEN:
        return "impact"
    if not 0 <= v.band <= BPS_DEN:
        return "band"
    if not 0 <= v.rate < U64 or not 1 <= v.max_age < U64:
        return "rate_or_max_age"
    if not 0 <= v.age <= v.max_age:
        return "age"
    if not 0 <= v.same_extra <= MAX_SIDE_VALUE or not 0 <= v.other <= MAX_SIDE_VALUE:
        return "side_value"
    if 100 * (v.half_spread + v.max_fill * v.impact // POS_SCALE) + v.rate * v.max_age >= U64:
        return "settings_overflow"
    return None


def filled(v):
    return min(v.qty, v.max_fill)


def side_values(v):
    return filled(v) * v.mark + v.same_extra, v.other


def two_sided(v):
    """True if the discount can round: asks on both sides and a half-spread above 0."""
    return v.other > 0 and v.half_spread > 0


# ---------------------------------------------------------------- the reference

def exact_distance(v):
    """The spread in ticks, with no rounding. Uses Fraction only, and none of the integer code."""
    mine, other = side_values(v)
    half = Fraction(v.half_spread)
    if other > 0:
        half -= Fraction(v.half_spread, 2) * min(Fraction(1), Fraction(other, mine))
    impact = Fraction(filled(v) * v.impact, POS_SCALE)
    share = 100 * (half + impact) + v.rate * v.age
    return v.mark * share / SHARE_DEN


def exact_quote(v, distance=None):
    why = refusal(v)
    if why:
        return Quote("input:" + why, None, None)
    x = exact_distance(v) if distance is None else distance
    price = max(v.mark, v.real) + x if v.side == "buy" else min(v.mark, v.real) - x
    if not 0 < price <= MAX_PRICE:
        return Quote("range", x, price)
    if abs(price - v.mark) > Fraction(v.mark * v.band, BPS_DEN):
        return Quote("band", x, price)
    return Quote("ok", x, price)


# ---------------------------------------------------------------- the integer variants

def int_distance(v, r, widths=None):
    """The spread in ticks under rules r. widths, if given, collects the widest numerators in bits."""
    mine, other = side_values(v)
    fill_impact = filled(v) * v.impact
    both = r.discount and other > 0
    if r.frac_bits is None:
        # one fraction: half-spread hn/hd bps, impact fill_impact/POS_SCALE bps
        hn, hd = (2 * mine * v.half_spread - v.half_spread * min(other, mine), 2 * mine) if both else (v.half_spread, 1)
        n = v.mark * (r.unit * (hn * POS_SCALE + fill_impact * hd) + v.rate * v.age * hd * POS_SCALE)
        d = hd * POS_SCALE * SHARE_DEN
        if widths is not None:
            widths["final"] = max(widths.get("final", 0), n.bit_length(), d.bit_length())
    else:
        f = r.frac_bits
        cut = 0
        if both:
            half = div(v.half_spread << f, 2, r.half)
            cut = half if mine <= other else div(half * other, mine, r.ratio)
            if widths is not None and mine > other:
                widths["discount"] = max(widths.get("discount", 0), (half * other).bit_length())
        move = div(fill_impact << f, POS_SCALE, r.impact)
        n = v.mark * (r.unit * ((v.half_spread << f) - cut + move) + ((v.rate * v.age) << f))
        d = SHARE_DEN << f
        if widths is not None:
            widths["impact"] = max(widths.get("impact", 0), (fill_impact << f).bit_length())
            widths["final"] = max(widths.get("final", 0), n.bit_length())
    if r.engine == "wrap64":
        n %= U64
    elif r.engine == "binary64":
        return round(n / d) + r.offset
    return div(n, d, r.final) + r.offset


def int_quote(v, r, widths=None):
    why = refusal(v)
    if why:
        return Quote("input:" + why, None, None)
    d = int_distance(v, r, widths)
    if (v.side == "buy") == r.worse:
        base = max(v.mark, v.real)
    else:
        base = min(v.mark, v.real)
    if (v.side == "buy") == r.outward:
        price = base + d
    else:
        price = base - d if base > d else 0
    if d >= U64 or price >= U64:
        return Quote("overflow", d, price)
    if not 0 < price <= MAX_PRICE:
        return Quote("range", d, price)
    if abs(price - v.mark) > div(v.mark * v.band, BPS_DEN, r.band):
        return Quote("band", d, price)
    return Quote("ok", d, price)


# ---------------------------------------------------------------- what each variant must satisfy

def error_interval(variant, v):
    """Bounds of (integer distance - exact distance), in ticks: (low, low_open, high, high_open).

    u is one unit of the intermediates (1 bps, or 1/256 bps) at this mark, in ticks. Each stage
    adds its own rounding, and the discount is subtracted, so its rounding acts the other way.
    The derivation is in REPORT.md.
    """
    m = variant.mode
    half = Fraction(1, 2)
    if variant.family == "single":
        return {"floor": (Fraction(-1), True, Fraction(0), False),
                "ceil": (Fraction(0), False, Fraction(1), True),
                "half_up": (-half, True, half, False),
                "half_even": (-half, False, half, False)}[m]
    bits = FAMILIES[variant.family]
    u = Fraction(v.mark, BPS_DEN << bits)
    odd = half if bits == 0 else Fraction(0)      # half_spread / 2 is exact from one fractional bit on
    cut = two_sided(v)
    if m == "floor":
        return (-(u + 1), True, (1 + odd) * u, True) if cut else (-(u + 1), True, Fraction(0), False)
    if m == "ceil":
        return (-(1 + odd) * u, True, u + 1, True) if cut else (Fraction(0), False, u + 1, True)
    if m == "half_up":
        return (-(1 + odd) * u - half, False, u + half, False) if cut else (-(u + 1) / 2, False, (u + 1) / 2, False)
    wide = (1 + odd) * u + half if cut else (u + 1) / 2
    return -wide, False, wide, False


def inside(value, interval):
    low, low_open, high, high_open = interval
    return (value > low if low_open else value >= low) and (value < high if high_open else value <= high)


def page_distance(v):
    """Quote.distance of the page, written out again with plain floor divisions."""
    mine, other = side_values(v)
    h = v.half_spread
    if mine != 0 and other != 0:
        h -= h // 2 if mine <= other else h // 2 * other // mine
    impact = filled(v) * v.impact // 1000000
    return v.mark * (100 * (h + impact) + v.rate * v.age) // 1000000


ROUND = {"floor": math.floor, "ceil": math.ceil, "half_up": lambda x: math.floor(x + Fraction(1, 2)), "half_even": round}


def second_distance(variant, v, x):
    """The same integer computed a second way: Fraction stages and Python's own rounding, without div()."""
    to_int = ROUND[variant.mode]
    if variant.family == "single":
        return to_int(x)
    one = 1 << FAMILIES[variant.family]
    mine, other = side_values(v)
    cut = to_int(Fraction(v.half_spread * one, 2)) if other else 0
    if mine > other:
        cut = to_int(cut * Fraction(other, mine))
    move = to_int(Fraction(filled(v) * v.impact * one, POS_SCALE))
    share = 100 * Fraction(v.half_spread * one - cut + move, one) + v.rate * v.age
    return to_int(v.mark * share / SHARE_DEN)


def violations(variant, v, q, x):
    """Names of the rules that quote q breaks, if it claims to be this variant."""
    broken = []
    if q.distance is None:
        return broken
    if not inside(q.distance - x, error_interval(variant, v)):
        broken.append("error_interval")
    if second_distance(variant, v, x) != q.distance:
        broken.append("second_computation")
    if variant.name == "bps_floor" and page_distance(v) != q.distance:
        broken.append("page_formula")
    if q.status == "ok":
        if (q.price < max(v.mark, v.real)) if v.side == "buy" else (q.price > min(v.mark, v.real)):
            broken.append("worse_of_two_prices")
        if abs(q.price - v.mark) * BPS_DEN > v.mark * v.band:
            broken.append("band_exceeded")
    if q.status == "band" and abs(q.price - v.mark) * BPS_DEN <= v.mark * v.band:
        broken.append("band_refused_inside")
    return broken


# ---------------------------------------------------------------- negative controls

def _v(name):
    return next(x for x in VARIANTS if x.name == name)


def _mutant(claims, **change):
    variant = _v(claims)
    return variant, rules_for(variant)._replace(**change)


# name: (what is wrong, (the variant it claims to be, its rules))
NEGATIVE_CONTROLS = {
    "NC01_ceil_sold_as_floor": ("rounds up, claims floor", _mutant("single_floor", final="ceil")),
    "NC02_floor_sold_as_ceil": ("rounds down, claims ceil", _mutant("single_ceil", final="floor")),
    "NC03_truncation_sold_as_nearest": ("rounds down, claims nearest", _mutant("single_half_up", final="floor")),
    "NC04_tie_rounded_down": ("only ties go the wrong way", _mutant("single_half_up", final="half_down")),
    "NC05_half_up_sold_as_half_even": ("ties always go up", _mutant("single_half_even", final="half_up")),
    "NC06_page_rule_final_ceil": ("last step rounds up", _mutant("bps_floor", final="ceil")),
    "NC07_page_rule_impact_ceil": ("impact rounds up", _mutant("bps_floor", impact="ceil")),
    "NC08_floor_minus_one": ("one tick too low", _mutant("single_floor", offset=-1)),
    "NC09_binary64_division": ("divides in 64-bit floating point", _mutant("single_half_even", engine="binary64")),
    "NC10_wrapping_u64_product": ("mark * share kept to 64 bits", _mutant("bps_floor", engine="wrap64")),
    "NC11_distance_wrong_way": ("spread given to the taker", _mutant("bps_floor", outward=False)),
    "NC12_better_of_two_prices": ("starts from the better price for the taker", _mutant("bps_floor", worse=False)),
    "NC13_bps_unit_slip": ("bps taken as hundredths of a bps", _mutant("bps_floor", unit=1)),
    "NC14_band_limit_rounded_up": ("band limit rounds up", _mutant("bps_floor", band="ceil")),
    "NC15_discount_left_out": ("no discount for two sides", _mutant("single_floor", discount=False)),
}
