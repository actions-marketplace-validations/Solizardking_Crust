"""Unit tests for tools/negative_tests.py, the negative-test harness.

The harness's own logic -- verdict classification, manifest validation,
expectation checking -- is tested here with a stubbed prover, so these
tests run in milliseconds and never need z3. The end-to-end evidence
that the harness agrees with the original one-off checker on a real
case (MB-01 rescue-refund, PR #446) is a harness run, not a unit test;
it is reported in the harness PR, not re-run here.
"""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_spec = importlib.util.spec_from_file_location(
    "negative_tests", ROOT / "tools" / "negative_tests.py")
negative_tests = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(negative_tests)

PROVED_OUT = "rescue_refund: PROVED. 24 of 24 rules, 7744 bytes\n"
REFUSED_OUT = ("BROKEN refund: ensure clock.now >= old(position.deadline)\n"
               "some explanation\n")


def manifest(cases):
    return {"schema": negative_tests.MANIFEST_SCHEMA, "cases": cases}


def case(name="demo", variants=None):
    return {"name": name,
            "good": {"path": "good.crust"},
            "variants": variants if variants is not None else [
                {"path": "broken_a.crust", "flaw": "pays too little"},
                {"path": "broken_b.crust", "flaw": "pays the caller"}]}


class ClassifyTest(unittest.TestCase):
    def test_proved(self):
        verdict, proved, broken = negative_tests.classify(0, PROVED_OUT)
        self.assertEqual(verdict, "proved")
        self.assertEqual(len(proved), 1)
        self.assertEqual(broken, [])

    def test_refused(self):
        verdict, proved, broken = negative_tests.classify(1, REFUSED_OUT)
        self.assertEqual(verdict, "refused")
        self.assertEqual(broken,
                         ["refund: ensure clock.now >= old(position.deadline)"])

    def test_proved_exit_with_broken_is_unexpected(self):
        verdict, _, _ = negative_tests.classify(0, PROVED_OUT + REFUSED_OUT)
        self.assertEqual(verdict, "unexpected")

    def test_refusal_without_broken_rule_is_unexpected(self):
        verdict, _, _ = negative_tests.classify(1, "compile error\n")
        self.assertEqual(verdict, "unexpected")

    def test_clean_exit_without_proved_line_is_unexpected(self):
        verdict, _, _ = negative_tests.classify(0, "nothing proved here\n")
        self.assertEqual(verdict, "unexpected")


class ManifestTest(unittest.TestCase):
    def write(self, tmp, data):
        path = Path(tmp) / "cases.json"
        path.write_text(data if isinstance(data, str) else json.dumps(data))
        return path

    def test_valid_manifest_loads(self):
        with tempfile.TemporaryDirectory() as tmp:
            loaded = negative_tests.load_manifest(
                self.write(tmp, manifest([case()])))
            self.assertEqual(loaded["cases"][0]["name"], "demo")

    def test_wrong_schema_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(negative_tests.ManifestError):
                negative_tests.load_manifest(
                    self.write(tmp, {"schema": "nope", "cases": [case()]}))

    def test_duplicate_case_names_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(negative_tests.ManifestError):
                negative_tests.load_manifest(
                    self.write(tmp, manifest([case(), case()])))

    def test_variant_without_flaw_rejected(self):
        bad = case(variants=[{"path": "broken_a.crust"}])
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(negative_tests.ManifestError):
                negative_tests.load_manifest(
                    self.write(tmp, manifest([bad])))

    def test_case_without_variants_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(negative_tests.ManifestError):
                negative_tests.load_manifest(
                    self.write(tmp, manifest([case(variants=[])])))

    def test_unreadable_manifest_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(negative_tests.ManifestError):
                negative_tests.load_manifest(
                    self.write(tmp, "{not json"))


class RunManifestTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for name in ("good.crust", "broken_a.crust", "broken_b.crust"):
            (self.root / name).write_text("program demo;\n")
        self.verdicts = {"good.crust": (0, PROVED_OUT),
                         "broken_a.crust": (1, REFUSED_OUT),
                         "broken_b.crust": (1, REFUSED_OUT)}

    def tearDown(self):
        self.tmp.cleanup()

    def stub_prove(self, path, out_dir):
        return self.verdicts[Path(path).name]

    def run_harness(self, data=None, **kwargs):
        return negative_tests.run_manifest(
            data if data is not None else manifest([case()]),
            root=self.root, prove_fn=self.stub_prove, **kwargs)

    def test_all_verdicts_match(self):
        report = self.run_harness()
        self.assertTrue(report["ok"])
        self.assertEqual(report["summary"],
                         {"programs": 3, "proved": 1, "refused": 2,
                          "unexpected": 0, "missing": 0, "mismatches": 0})

    def test_variant_that_proves_fails_the_case(self):
        self.verdicts["broken_a.crust"] = (0, PROVED_OUT)
        report = self.run_harness()
        self.assertFalse(report["ok"])
        self.assertEqual(report["summary"]["mismatches"], 1)

    def test_good_program_refused_fails_the_case(self):
        self.verdicts["good.crust"] = (1, REFUSED_OUT)
        report = self.run_harness()
        self.assertFalse(report["ok"])
        self.assertEqual(report["summary"]["mismatches"], 1)

    def test_first_broken_contains_pins_the_reason(self):
        pinned = case(variants=[
            {"path": "broken_a.crust", "flaw": "pays too little",
             "first_broken_contains": "to.amount == old(to.amount)"},
            {"path": "broken_b.crust", "flaw": "pays the caller"}])
        report = self.run_harness(manifest([pinned]))
        self.assertFalse(report["ok"])
        result = report["cases"][0]["results"][1]
        self.assertIn("first broken rule does not contain",
                      result["detail"])

    def test_first_broken_contains_satisfied(self):
        pinned = case(variants=[
            {"path": "broken_a.crust", "flaw": "does not wait",
             "first_broken_contains": "clock.now >= old(position.deadline)"},
            {"path": "broken_b.crust", "flaw": "pays the caller"}])
        report = self.run_harness(manifest([pinned]))
        self.assertTrue(report["ok"])

    def test_missing_declared_file_is_a_mismatch(self):
        data = manifest([case(variants=[
            {"path": "gone.crust", "flaw": "not on disk"},
            {"path": "broken_b.crust", "flaw": "pays the caller"}])])
        report = self.run_harness(data)
        self.assertFalse(report["ok"])
        self.assertEqual(report["summary"]["missing"], 1)

    def test_only_filter_and_unknown_case(self):
        data = manifest([case("one"), case("two")])
        report = self.run_harness(data, only="two")
        self.assertEqual([c["name"] for c in report["cases"]], ["two"])
        with self.assertRaises(negative_tests.ManifestError):
            self.run_harness(data, only="three")


if __name__ == "__main__":
    unittest.main()
