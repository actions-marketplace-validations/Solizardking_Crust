"""Checks that need neither Rust nor a network: they use the stored Rust output.

Run from the repository root (Linux):
PYTHONPATH=. python3 -B -m unittest discover -s research/crust-anything/ca05-ryu -p 'test_*.py' -v
"""
import csv
import hashlib
import json
import lzma
import random
import unittest
from collections import Counter
from pathlib import Path

import lower as translator
import mutation
from compare import compare, python_backend, rows

HERE = Path(__file__).resolve().parent
RECEIPT = json.loads((HERE / "receipt.json").read_text(encoding="utf-8"))
FILES = {n: (HERE / "upstream" / n).read_bytes().decode() for n in translator.SELECTED}
CRUST = (HERE / "ryu.crust").read_bytes().decode()
NORMAL_TEXT = lzma.decompress((HERE / "rust_output.tsv.xz").read_bytes()).decode()
NORMAL = rows(NORMAL_TEXT)
TRAPS = rows((HERE / "rust_traps.tsv").read_text(encoding="ascii"))
# Each one leaves the behaviour unchanged: another check still traps for the same inputs.
EQUIVALENT = {
    ("log2_pow5", "6:24 3528 -> 3529"),  # 3529 * 1217359 already overflows u32
    ("pow5bits", "6:24 3528 -> 3529"),
    ("multiple_of_power_of_2", "3:21 < -> <="),  # 1u64 << 64 already panics
    ("multiple_of_power_of_2", "3:23 64 -> 65"),
}
# Not equivalent, but ryu always multiplies by the same constant. test_wrapping_mul catches it.
OTHER_TEST = {("wrapping_mul_u64", "4:35 4294967296 -> 4294967297")}


def table(name):
    with (HERE / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t", quoting=csv.QUOTE_NONE))


def translate(body):
    return translator.Function(translator.Parser(body).function(), {}, set()).text()


class Ca05Tests(unittest.TestCase):
    def test_hashes(self):
        for name, want in RECEIPT["sha256"].items():
            if name == "python_backend":
                continue
            data = NORMAL_TEXT.encode() if name == "rust_output.tsv" else (HERE / name).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), want, name)

    def test_regeneration_is_identical(self):
        self.assertEqual(translator.lower(FILES)[0], CRUST)

    def test_inventory_counts(self):
        listing = table("inventory.tsv")
        counts = RECEIPT["counts"]
        self.assertEqual(len({r["id"] for r in listing}), counts["active"])
        self.assertEqual(Counter(r["status"] for r in listing),
                         {"generated": counts["generated"], "blocked": counts["blocked"]})
        self.assertEqual(Counter(r["reason"] for r in listing if r["status"] == "blocked"),
                         RECEIPT["blocked_reasons"])
        self.assertEqual({r["id"].rsplit("::", 1)[1] for r in listing if r["status"] == "generated"},
                         {n for names in translator.SELECTED.values() for n in names})

    def test_every_row_against_rust(self):
        report = compare(CRUST, NORMAL, TRAPS)
        self.assertEqual(report, RECEIPT["comparison"])
        self.assertEqual([r["mismatches"] for r in report.values()], [0, 0])

    def test_mutants(self):
        found = mutation.run(FILES, NORMAL, TRAPS)
        self.assertEqual([list(m) for m in found], [list(r.values()) for r in table("mutations.tsv")])
        self.assertEqual({m[:2] for m in found if m[2] == "survived"}, EQUIVALENT | OTHER_TEST)

    def test_wrapping_mul(self):
        numbers = [0, 1, 2**32 - 1, 2**32, 2**32 + 1, 2**63, 2**64 - 1]
        rng = random.Random(5)
        numbers += [rng.getrandbits(64) for _ in range(100)]

        def wrong(helper):
            space, traps = python_backend(CRUST.replace(translator.HELPERS["wrapping_mul_u64"], helper))
            count = 0
            for a in numbers:
                for b in numbers:
                    try:
                        count += space["wrapping_mul_u64"](a, b) != a * b % 2**64
                    except traps:
                        count += 1
            return count

        original = translator.HELPERS["wrapping_mul_u64"]
        self.assertEqual(wrong(original), 0)
        changed = dict(mutation.mutants(original))
        for _, what in OTHER_TEST:
            self.assertGreater(wrong(changed[what]), 0)

    def test_unsupported_rust_is_refused(self):
        self.assertIn("fn f(x: u64)", translate("fn f(x: u64) -> u64 { x + 1 }"))
        for body in (
            "fn f(x: u128) -> u64 { 1 }",
            "fn f(x: f64) -> u64 { 1 }",
            "fn f(x: &u64) -> u64 { 1 }",
            "fn f(x: *mut u8) -> u64 { 1 }",
            "unsafe fn f(x: u64) -> u64 { x }",
            "fn f<T>(x: u64) -> u64 { x }",
            "fn f(x: u64) -> (u64, u64) { (x, x) }",
            "fn f(x: u64) -> u64 { x | 1 }",
            "fn f(x: u64) -> u64 { x ^ 1 }",
            "fn f(x: u64) -> u64 { x & 7 }",
            "fn f(x: u64) -> u64 { x << 1 }",
            "fn f(x: u64) -> u64 { x >> 64 }",
            "fn f(x: u64) -> u64 { x.wrapping_add(1) }",
            "fn f(x: u64) -> u64 { unsafe { x } }",
            "fn f(x: u64) -> u64 { g(x) }",
            "fn f(x: u64) -> u64 { g!(x) }",
            "fn f(x: u64) -> u64 { x[0] }",
            "fn f(x: u64) -> u64 { return x; }",
            "fn f(x: u64) -> u64 { y }",
            "fn f(x: u64) -> u32 { x }",
            "fn f(x: u64) -> i32 { x as i32 }",
            "fn f(x: i32) -> i32 { -x }",
            "fn f(x: u64) -> u64 { x = 1; x }",
            "fn f(x: u64) -> u64 { if x > 1 { x } }",
            "fn f(x: u64) -> bool { x > 1 && x < 3 }",
            "fn f(mut x: u64) -> u64 { while x > 1 { x = 1; } x }",
            "fn f(mut x: u64) -> u64 { loop { x = 1; } x }",
            "fn f(mut x: u64) -> u64 { loop { let x = 1; if x == 1 { break; } } x }",
            "fn f(mut x: u64, mut b: bool) -> u64 { loop { if x == 1 { break; } x = 1; } x }",
            "fn f(x: u32) -> u32 { 4294967296 }",
        ):
            with self.subTest(body), self.assertRaises(translator.Unsupported):
                translate(body)


if __name__ == "__main__":
    unittest.main()
