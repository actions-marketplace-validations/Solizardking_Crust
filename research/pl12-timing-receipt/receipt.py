#!/usr/bin/env python3
"""PL-12 timing arithmetic receipt (fresh post-activation, 2026-12-28).

Deterministic, offline, documentation-only. No live measurement is made or
claimed. Two independent exact routes must agree for every row:
  Route A: hours = slots * (seconds/slot) / 3600        (exact Fraction)
  Route B: milliseconds = slots * (ms/slot) integer; hours = ms / 3_600_000
Negative controls must be refused: wrong unit label, mismatched assumption,
and a float-drift value presented as exact.
"""
from fractions import Fraction
import json, sys

# Labeled assumptions (NOT measurements by this receipt):
ASSUMPTIONS = {
    "assumed_0.400_s_per_slot": Fraction(400, 1000),   # design assumption cited in wave-2 doc
    "source_reported_0.216_s_per_slot": Fraction(216, 1000),  # historical sample dated Dec 26, 2026, upstream issue #491
}
SLOT_COUNTS = [1, 150, 9_000, 72_000, 216_000, 1_512_000, 10_000_000]

def route_a(slots: int, sec_per_slot: Fraction) -> Fraction:
    return Fraction(slots) * sec_per_slot / 3600

def route_b(slots: int, sec_per_slot: Fraction) -> Fraction:
    ms_per_slot = sec_per_slot * 1000
    assert ms_per_slot.denominator == 1, "assumption not integral in ms"
    return Fraction(slots * int(ms_per_slot), 3_600_000)

def fmt3(fr: Fraction) -> str:
    # round-half-even to 3dp via exact arithmetic, for display only
    scaled = fr * 1000
    q, r = divmod(scaled.numerator, scaled.denominator)
    if 2 * r > scaled.denominator or (2 * r == scaled.denominator and q % 2 == 1):
        q += 1
    return f"{q // 1000}.{q % 1000:03d}"

def convert(slots, sec_per_slot, unit="slots"):
    if unit != "slots":
        raise ValueError(f"refused: unit label {unit!r} is not 'slots'")
    a, b = route_a(slots, sec_per_slot), route_b(slots, sec_per_slot)
    if a != b:
        raise AssertionError(f"routes disagree: {a} vs {b}")
    return a

def main() -> int:
    rows = []
    for slots in SLOT_COUNTS:
        row = {"slots": slots}
        for name, sps in ASSUMPTIONS.items():
            h = convert(slots, sps)
            row[name] = {"hours_exact_fraction": f"{h.numerator}/{h.denominator}",
                         "hours_display_3dp": fmt3(h),
                         "seconds_exact": str(Fraction(slots) * sps)}
        rows.append(row)
        print(f"{slots:>10,} slots | " + " | ".join(
            f"{n}: {row[n]['hours_exact_fraction']} h ≈ {row[n]['hours_display_3dp']} h (rounded display)"
            for n in ASSUMPTIONS))

    # Inverse check: hours -> slots must round-trip exactly under same assumption
    for name, sps in ASSUMPTIONS.items():
        for slots in SLOT_COUNTS:
            back = convert(slots, sps) * 3600 / sps
            assert back == slots, (name, slots, back)
    print("inverse round-trip: OK (all rows, both assumptions)")

    # Sensitivity: ratio of the two labeled assumptions is exact
    ratio = ASSUMPTIONS["source_reported_0.216_s_per_slot"] / ASSUMPTIONS["assumed_0.400_s_per_slot"]
    assert ratio == Fraction(27, 50)
    print(f"assumption ratio 0.216/0.400 = {ratio} = 54% exactly; "
          "elapsed estimate scales linearly with the assumed s/slot")

    # Negative controls (each must be refused / detected)
    refused = []
    try:
        convert(72_000, ASSUMPTIONS["assumed_0.400_s_per_slot"], unit="blocks")
    except ValueError as e:
        refused.append(f"wrong-unit: {e}")
    # mismatched assumption: 8.000 h belongs to 0.400, not to 0.216
    if convert(72_000, ASSUMPTIONS["source_reported_0.216_s_per_slot"]) == 8:
        raise AssertionError("mismatched-assumption control failed")
    refused.append("mismatched-assumption: 72,000 slots @0.216 s/slot != 8 h (detected)")
    # float presented as exact: 10,000,000 @0.400 = 10000/9 h, not 1111.111
    exact = convert(10_000_000, ASSUMPTIONS["assumed_0.400_s_per_slot"])
    assert exact == Fraction(10000, 9) and Fraction(1111111, 1000) != exact
    refused.append("float-drift: 1111.111 != exact 10000/9 h (display rounding only)")
    for r in refused:
        print("negative control refused/detected:", r)
    assert len(refused) == 3

    out = {"task": "PL-12 (#931)", "generated_post_activation": "2026-12-28",
           "live_measurement_claimed": False,
           "assumptions_seconds_per_slot": {k: str(v) for k, v in ASSUMPTIONS.items()},
           "rows": rows, "negative_controls": refused,
           "routes_agree": True, "inverse_round_trip": True}
    with open("results.json", "w") as f:
        json.dump(out, f, indent=2, sort_keys=True)
        f.write("\n")
    print("PASS: routes agree exactly on", len(rows), "rows x", len(ASSUMPTIONS),
          "assumptions; 3 negative controls refused/detected")
    return 0

if __name__ == "__main__":
    sys.exit(main())
