"""Self-checks for PL-05. Offline, standard library only: python -m unittest -v test_pl05

The expected numbers in HAND are worked out by hand, not taken from the model.
"""

import csv
import json
import shutil
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

import pricing_model as pm
import run_pl05 as run
from pricing_model import BPS_DEN, MAX_PRICE, U64, VARIANTS, Inputs

HERE = Path(__file__).resolve().parent
CASES = [(name, category, note, v, pm.exact_quote(v)) for name, category, note, v in run.build_vectors()]
BY_NAME = {name: v for name, _, _, v, _ in CASES}

# case: exact distance, then floor, ceil, half_up, half_even for bps, q8 and single
HAND = {
    "anchor-001": ("400", (400, 400, 400, 400), (400, 400, 400, 400), (400, 400, 400, 400)),
    "anchor-002": ("400", (400, 400, 400, 400), (400, 400, 400, 400), (400, 400, 400, 400)),
    "anchor-003": ("40000", (40000,) * 4, (40000,) * 4, (40000,) * 4),
    "anchor-004": ("0.9999", (0, 1, 1, 1), (0, 1, 1, 1), (0, 1, 1, 1)),
    "anchor-005": ("0.5", (0, 1, 1, 0), (0, 1, 1, 0), (0, 1, 1, 0)),
    "anchor-006": ("1.5", (1, 2, 2, 2), (1, 2, 2, 2), (1, 2, 2, 2)),
    # impact 0.999999 bps: 0 or 1 whole bps, 255 or 256 of 256ths; 10^8 * 255/256 bps = 9960.9375
    "anchor-007": ("9999.99", (0, 10000, 10000, 10000), (9960, 10000, 10000, 10000), (9999, 10000, 10000, 10000)),
    # half of 3 bps is 1 or 2, times 0.999999: a discount of 0 or 2 bps where 1.4999985 is exact
    "anchor-008": ("150.00015", (300, 100, 100, 100), (150, 150, 150, 150), (150, 151, 150, 150)),
}


def table(name):
    return list(csv.DictReader((HERE / name).read_text(encoding="ascii").splitlines()))


class HandWorked(unittest.TestCase):
    def test_distances(self):
        for name, (exact, *families) in HAND.items():
            v = BY_NAME[name]
            self.assertEqual(pm.exact_distance(v), Fraction(exact), name)
            for family, row in zip(pm.FAMILIES, families):
                for mode, want in zip(pm.MODES, row):
                    variant = pm.Variant(family, mode)
                    self.assertEqual(pm.int_distance(v, pm.rules_for(variant)), want, (name, variant.name))

    def test_the_example_of_the_page(self):
        """2 bps, 0.5 bps per unit of age, 4 units old: the real price and 4 bps of the mark."""
        floor = pm.rules_for(pm.Variant("bps", "floor"))
        self.assertEqual(pm.int_quote(BY_NAME["anchor-001"], floor), ("ok", 400, 1_000_100 + 1_000_000 * 4 // 10_000))
        self.assertEqual(pm.int_quote(BY_NAME["anchor-002"], floor), ("ok", 400, 1_000_000 - 400))


class Refusals(unittest.TestCase):
    def test_each_bound_is_enforced_by_name(self):
        named = [(note, v) for _, category, note, v, _ in CASES if category == "refused"]
        self.assertEqual(len(named), 20)
        for why, v in named:
            self.assertEqual(pm.refusal(v), why)
            self.assertEqual(pm.exact_quote(v).status, "input:" + why)
            for variant in VARIANTS:
                self.assertEqual(pm.int_quote(v, pm.rules_for(variant)).status, "input:" + why)

    def test_the_bounds_themselves_are_accepted(self):
        ok = Inputs(**run.BASE)
        for change in (dict(mark=1), dict(mark=MAX_PRICE), dict(real=1), dict(real=MAX_PRICE), dict(qty=1), dict(qty=U64 - 1),
                       dict(max_fill=1), dict(max_fill=U64 - 1), dict(half_spread=0), dict(half_spread=BPS_DEN),
                       dict(impact=0), dict(impact=BPS_DEN), dict(band=0), dict(band=BPS_DEN), dict(age=0), dict(age=60),
                       dict(half_spread=0, rate=U64 - 1, max_age=1), dict(same_extra=pm.MAX_SIDE_VALUE), dict(other=pm.MAX_SIDE_VALUE)):
            self.assertIsNone(pm.refusal(ok._replace(**change)), change)

    def test_overflow_is_refused_and_never_wraps(self):
        floor = pm.rules_for(pm.Variant("bps", "floor"))
        at = {note: v for _, category, note, v, _ in CASES if category == "edge" and v.side == "sell"}
        below, above = at["distance just below 2^64"], at["distance first at 2^64 or above"]
        self.assertEqual(pm.int_quote(below, floor), ("range", U64 - 1, 0))
        self.assertEqual(pm.int_quote(above, floor).status, "overflow")
        self.assertEqual(pm.int_quote(below._replace(side="buy"), floor).status, "overflow")
        for v in (below, above):
            self.assertEqual(pm.exact_quote(v).status, "range")

    def test_both_sides_of_the_largest_price(self):
        """The exact price is 0.0256 ticks below the limit at one mark and 0.9748 above it at the next."""
        inside, outside = (next(v for _, _, note, v, _ in CASES if v.side == "buy" and note.startswith(start))
                           for start in ("exact price just below the largest", "exact price just above the largest"))
        self.assertEqual(MAX_PRICE - pm.exact_quote(inside).price, Fraction("0.0256"))
        self.assertEqual(pm.exact_quote(outside).price - MAX_PRICE, Fraction("0.9748"))
        floor, ceil = (pm.rules_for(pm.Variant("single", m)) for m in ("floor", "ceil"))
        self.assertEqual([pm.int_quote(v, r).status for v in (inside, outside) for r in (floor, ceil)], ["ok", "ok", "ok", "range"])


class Rules(unittest.TestCase):
    def test_no_variant_breaks_a_rule_on_any_vector(self):
        for name, _, _, v, x in CASES:
            for variant in VARIANTS:
                self.assertEqual(pm.violations(variant, v, pm.int_quote(v, pm.rules_for(variant)), x.distance), [], (name, variant.name))

    def test_the_bounds_are_not_loose(self):
        """In the committed sweep each staged variant comes within 2% of the bound's width of both ends."""
        rows = [r for r in table("summary.csv") if r["scope"] == "sweep"]
        self.assertEqual(len(rows), len(VARIANTS))
        for row in rows:
            self.assertLess(Fraction(row["bound_used_from"]), Fraction("0.02"), row["variant"])
            self.assertGreater(Fraction(row["bound_used_to"]), Fraction("0.98"), row["variant"])

    def test_the_widest_numerators_are_reached(self):
        """The width of each family at the stated limits, from the limits themselves, and the width the run saw."""
        side = pm.MAX_ASKS * (U64 - 1) * MAX_PRICE
        want = {"bps": (BPS_DEN // 2) * pm.MAX_SIDE_VALUE, "q8": (BPS_DEN // 2 << 8) * pm.MAX_SIDE_VALUE,
                "single": MAX_PRICE * (U64 + 100) * 2 * side * pm.POS_SCALE}
        want = {family: n.bit_length() for family, n in want.items()}
        self.assertEqual(want, {"bps": 119, "q8": 127, "single": 232})
        seen = json.loads((HERE / "summary.json").read_text(encoding="ascii"))["widest_numerator_bits_seen"]
        for variant in VARIANTS:
            self.assertEqual(max(seen[variant.name].values()), want[variant.family], variant.name)

    def test_rounding_the_band_limit_down_loses_nothing(self):
        """A whole number of ticks is within a limit exactly when it is within the limit rounded down."""
        for n in range(200):
            for d in range(1, 30):
                for far in range(12):
                    self.assertEqual(far <= Fraction(n, d), far <= pm.div(n, d, "floor"))

    def test_floor_everywhere_is_not_one_sided(self):
        floor = pm.rules_for(pm.Variant("bps", "floor"))
        above, below = BY_NAME["anchor-008"], BY_NAME["anchor-007"]
        self.assertGreater(pm.int_distance(above, floor), pm.exact_distance(above))
        self.assertLess(pm.int_distance(below, floor), pm.exact_distance(below))


class NegativeControls(unittest.TestCase):
    controls = run.run_controls(CASES)

    def test_every_control_is_caught(self):
        self.assertEqual(len(self.controls), 15)
        self.assertEqual([c["control"] for c in self.controls if not c["caught"]], [])

    def test_a_control_differs_from_its_original_in_one_field(self):
        for name, (_, (variant, rules)) in pm.NEGATIVE_CONTROLS.items():
            self.assertEqual(sum(a != b for a, b in zip(rules, pm.rules_for(variant))), 1, name)

    def test_random_vectors_alone_would_miss_the_tie_controls(self):
        for control in self.controls:
            tie = control["control"][:4] in ("NC04", "NC05")
            self.assertEqual("random" not in control["caught_by_category"], tie, control["control"])
            self.assertTrue(not tie or control["caught_by_category"]["residue"] > 0)


class Files(unittest.TestCase):
    def fresh(self):
        return {name: (HERE / name).read_bytes() for name in run.OUTPUTS}

    def test_hashes_match(self):
        self.assertEqual((HERE / "SHA256SUMS").read_bytes().decode("ascii"), run.sums(self.fresh()))
        self.assertEqual(run.compare(HERE, self.fresh()), [])

    def test_a_changed_byte_is_noticed(self):
        fresh = self.fresh()
        for name in run.SOURCES + run.OUTPUTS + ["SHA256SUMS"]:
            with tempfile.TemporaryDirectory() as folder:
                for each in run.SOURCES + run.OUTPUTS + ["SHA256SUMS"]:
                    shutil.copy(HERE / each, folder)
                self.assertEqual(run.compare(Path(folder), fresh), [])
                data = bytearray((Path(folder) / name).read_bytes())
                data[len(data) // 2] ^= 1
                (Path(folder) / name).write_bytes(bytes(data))
                self.assertNotEqual(run.compare(Path(folder), fresh), [], name)

    def test_results_follow_from_the_stored_vectors(self):
        """Read the JSON back as a third party would, and recompute the reference and the CSV rows from it."""
        stored = json.loads((HERE / "vectors.json").read_text(encoding="ascii"))["vectors"]
        self.assertEqual([s["case"] for s in stored], [name for name, *_ in CASES])
        rows = iter(table("results.csv"))
        for s in stored:
            v = Inputs(**{k: n if k == "side" else int(n) for k, n in s["input"].items()})
            x = pm.exact_quote(v)
            self.assertEqual((x.status, None if x.distance is None else run.frac(x.distance)), (s["exact_status"], s["exact_distance"]))
            for variant in VARIANTS:
                row, q = next(rows), pm.int_quote(v, pm.rules_for(variant))
                self.assertEqual((row["case"], row["variant"], row["status"], row["distance"]),
                                 (s["case"], variant.name, q.status, "" if q.distance is None else str(q.distance)))
        self.assertIsNone(next(rows, None))

    def test_files_are_plain(self):
        for name in run.SOURCES + run.OUTPUTS + ["SHA256SUMS"]:
            data = (HERE / name).read_bytes()
            self.assertNotIn(b"\r", data, name)
            self.assertTrue(data.isascii() and data.endswith(b"\n"), name)

    def test_the_number_source_is_pinned(self):
        d = run.Draw("pin")
        self.assertEqual([d.below(1000) for _ in range(5)], [93, 633, 547, 461, 645])


if __name__ == "__main__":
    unittest.main()
