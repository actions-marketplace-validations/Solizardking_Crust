import hashlib
import json
import random
import unittest

from compiler import interp
from compiler.sbpf_wide_expr import compile_wide_expr
from native.raydium_quote import QUOTE
from native.meteora_compare import VECTORS, compare
from native.swap_route import REFERENCE, ROOT, RouteError, bin_price, cases, function, generated_section, interpret
from native.swap_route_lean import PROGRAMS, generate, source

RECEIPT = ROOT / "native/receipts/swap-route.json"


def matches(name, text, sample):
    module = interp.load_module(text)
    return all(interpret(module, name, w) == REFERENCE[name](*w) for w in sample)


class SwapRoute(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sample = {n: random.Random(1).sample(list(cases(n, 150, 4)), 1500) for n in PROGRAMS}

    def test_sources_match_the_reference(self):
        for name in PROGRAMS:
            self.assertTrue(matches(name, source(name), self.sample[name]), name)

    def test_edited_rules_are_caught(self):
        for name, edits in {
            "dlmm_sell_x": (("ceildiv(gross", "muldiv(gross"), ("(left + low) / 4294967296", "0"),
                            ("bin_out - out", "bin_out"), ("out - minimum", "out"), ("1 / out", "1")),
            "dlmm_sell_y": (("% price_lo + 1", "% price_lo"), ("bin_out - out", "bin_out"), ("1 / out", "1")),
            "round_trip": (("x + first", "x + spent"), ("- spent - cost", "- spent"),
                           ("profit - minimum", "profit"), ("bin_out - back", "bin_out")),
            "settle_swap": (("max_in - spent", "max_in"), ("received - min_out", "received")),
        }.items():
            for old, new in edits:
                self.assertEqual(source(name).split("fn ")[1].count(old), 1, old)
                self.assertFalse(matches(name, source(name).replace(old, new), self.sample[name]), (name, old))

    def test_round_trip_is_the_two_quotes_in_a_row(self):
        raydium, sell = interp.load_module(QUOTE.read_text(encoding="utf-8")), interp.load_module(source("dlmm_sell_x"))
        trip, met = interp.load_module(source("round_trip")), 0
        for w in self.sample["round_trip"]:
            x, y, spent, r, hi, lo, most, s, cost, _ = w
            got = interpret(trip, "round_trip", w)
            # The quotes alone refuse a 0% Raydium rate and a zero output; an all-zero trip has profit 0.
            if got is None or not r or not spent + cost + got:
                continue
            middle = interp.call(raydium, "exact_in", x, y, spent, r, 0, 1, 0)
            self.assertEqual(interp.call(sell, function("dlmm_sell_x"), middle, s, hi, lo, most, 0),
                             spent + cost + got)
            met += 1
        self.assertGreater(met, 50)

    def test_a_fair_price_never_shows_a_profit(self):
        """Selling into the bin at exactly the first pool's price loses to fees and rounding."""
        rng = random.Random(3)
        for _ in range(500):
            x, y = rng.randint(10 ** 6, 10 ** 12), rng.randint(10 ** 6, 10 ** 12)
            price = (x << 64) // y
            self.assertIsNone(REFERENCE["round_trip"](x, y, rng.randint(1, x), 2500, price >> 64, price % (1 << 64),
                                                      (1 << 64) - 1, 100_000, 0, 1))
        self.assertEqual(bin_price(25, 0), 1 << 64)

    def test_lean_definitions_are_generated_from_these_sources(self):
        self.assertEqual(generated_section(), generate().strip())

    def test_receipt_describes_these_programs(self):
        receipt = json.loads(RECEIPT.read_text(encoding="utf-8"))["programs"]
        self.assertEqual(set(receipt), set(PROGRAMS))
        for name, row in receipt.items():
            self.assertEqual(row["sha256"], hashlib.sha256(compile_wide_expr(source(name))).hexdigest(), name)
            self.assertEqual(row["source_sha256"], hashlib.sha256(source(name).encode()).hexdigest(), name)


class MeteoraAnswers(unittest.TestCase):
    """Answers recorded from Meteora's client by `python3 -m native.meteora_compare --write-vectors`."""

    def setUp(self):
        rows = [r.split() for r in json.loads(VECTORS.read_text(encoding="utf-8"))["cases"]]
        self.asked = [(r[0], *map(int, r[1:5])) for r in rows]
        self.answers = [tuple(map(int, r[5:])) for r in rows]

    def run_with(self, edit=lambda text: text):
        modules = {n: interp.load_module(edit(source(n))) for n in ("dlmm_sell_x", "dlmm_sell_y")}
        return compare(self.asked, self.answers, lambda name, words: interpret(modules[name], name, words))

    def test_quotes_match(self):
        tally = self.run_with()
        self.assertEqual(sum(tally.values()), len(self.asked))
        self.assertGreater(tally["same output"], 500)
        self.assertEqual(len(tally), 5)

    def test_wrong_rounding_is_caught(self):
        for old, new in (("ceildiv(gross", "muldiv(gross"), ("    out\n}", "    out + 1\n}")):
            with self.assertRaises(RouteError):
                self.run_with(lambda text: text.replace(old, new))


class CutPoints(unittest.TestCase):
    """Cuts are hints: wrong ones may lose a proof, never create one."""

    def setUp(self):
        try:
            from verify.wide_expr import Unproved, prove
        except ImportError:
            self.skipTest("z3 is not installed")
        self.Unproved, self.prove = Unproved, prove
        self.text, self.cuts = source("dlmm_sell_y"), []
        self.image = compile_wide_expr(self.text, cuts=self.cuts)

    def test_cuts_do_not_change_the_bytes_or_the_verdict(self):
        self.assertEqual(self.image, compile_wide_expr(self.text))
        with_cuts = self.prove(self.text, self.image, cuts=self.cuts)["result"]
        self.assertEqual(with_cuts["status"], self.prove(self.text, self.image)["result"]["status"])

    def test_wrong_hints_are_refused(self):
        c = self.cuts
        for bad in (c[:-1], [c[1], c[0], *c[2:]], [(p, c[0][1]) for p, _ in c], [(p - 1, s) for p, s in c]):
            with self.assertRaises(self.Unproved):
                self.prove(self.text, self.image, cuts=bad)

    def test_a_different_program_is_refused(self):
        for old, new in (("ceildiv(gross", "muldiv(gross"), ("% price_lo + 1", "% price_lo"),
                         ("out - minimum", "out - minimum - 1")):
            cuts, wrong = [], self.text.replace(old, new)
            with self.assertRaises(self.Unproved):
                self.prove(self.text, compile_wide_expr(wrong, cuts=cuts), cuts=cuts)


if __name__ == "__main__":
    unittest.main()
