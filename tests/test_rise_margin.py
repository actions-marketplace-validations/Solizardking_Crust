import hashlib
import json
import random
import unittest

from compiler import interp
from compiler.sbpf_wide_expr import compile_wide_expr
from native.rise_margin import DEFAULT_TIERS, REFERENCE, ROOT, VECTORS, agrees, cases, generated_section, interpret, outside
from native.rise_margin_lean import PROGRAMS, generate, source

RECEIPT = ROOT / "native/receipts/rise-margin.json"


def rows(name):
    """Answers recorded from Rise's crate by `python3 -m native.rise_margin --write-vectors`."""
    split = (r.split(" | ") for r in json.loads(VECTORS.read_text(encoding="utf-8"))["cases"][name])
    return [(list(map(int, words.split())), answer) for words, answer in split]


def match(name, text):
    module = interp.load_module(text)
    return all(agrees(name, w, a, interpret(module, name, w)) for w, a in rows(name))


class RiseMargin(unittest.TestCase):
    def test_programs_match_rise(self):
        for name in PROGRAMS:
            self.assertGreater(len(rows(name)), 200, name)
            self.assertTrue(match(name, source(name)), name)

    def test_edited_rules_are_caught(self):
        for name, edits in {
            "rise_margin": (("ceildiv(", "muldiv("), ("tick_size), 1", "tick_size + 1), 1")),
            "rise_open": (("ceildiv(", "muldiv("), ("collateral - ", "collateral + 1 - ")),
            "rise_health": (("ceildiv(", "muldiv("), ("muldiv(initial", "ceildiv(initial")),
            "rise_bid": (("ceildiv(margin", "muldiv(margin"), ("+ fill_loss", "")),
            "rise_leverage": (("size - size_1", "size_2 - size"),),
        }.items():
            for old, new in edits:
                self.assertEqual(source(name).split("\nfn ")[1].count(old), 1, (name, old))
                self.assertFalse(match(name, source(name).replace(old, new)), (name, old))

    def test_sources_match_the_reference(self):
        for name in PROGRAMS:
            module = interp.load_module(source(name))
            for w in random.Random(1).sample([*cases(name, 200, 4), *outside(name, 50, 4)], 500):
                self.assertEqual(interpret(module, name, w), REFERENCE[name](*w), (name, w))

    def test_exact_leverage_never_leaves_its_tiers(self):
        exact = REFERENCE["rise_leverage"]
        for (a, top), (b, low) in zip(DEFAULT_TIERS, DEFAULT_TIERS[1:]):
            self.assertEqual((exact(a, top, b, low, a), exact(a, top, b, low, b)), (top, low))
        # The recorded example where Rise's floating point comes out one lower than the exact 25.
        self.assertEqual(exact(7119341, 54, 8220021, 19, 8031333), 25)

    def test_lean_definitions_are_generated_from_these_sources(self):
        self.assertEqual(generated_section(), generate().strip())

    def test_receipt_describes_these_programs(self):
        receipt = json.loads(RECEIPT.read_text(encoding="utf-8"))["programs"]
        self.assertEqual(set(receipt), set(PROGRAMS))
        for name, row in receipt.items():
            self.assertEqual(row["sha256"], hashlib.sha256(compile_wide_expr(source(name))).hexdigest(), name)
            self.assertEqual(row["source_sha256"], hashlib.sha256(source(name).encode()).hexdigest(), name)


if __name__ == "__main__":
    unittest.main()
