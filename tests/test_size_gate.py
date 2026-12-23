"""Tests for the CI size-regression gate (tools/size_gate.py).

The gate compiles the example programs (examples/programs, under the
--network both|devnet|mainnet targets) and the chain specs
(chains/examples, default target only) and compares emitted sizes and
sha256 hashes against tools/size-baseline.json. These tests pin the
comparison rules and that the committed baseline matches this tree.
"""
import importlib.util
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_spec = importlib.util.spec_from_file_location(
    "size_gate", ROOT / "tools" / "size_gate.py")
size_gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(size_gate)


def entry(entry_id, kind, targets):
    return {"id": entry_id, "kind": kind, "source": f"{entry_id}.crust",
            "network_scoped": kind == "program", "targets": targets}


def measured(size, sha):
    return {"size": size, "sha256": sha}


class CompareTest(unittest.TestCase):
    def setUp(self):
        self.base = {"schema": size_gate.BASELINE_SCHEMA, "entries": [
            entry("program:x", "program", {
                "both": measured(100, "a" * 64),
                "devnet": measured(80, "b" * 64),
                "mainnet": measured(80, "c" * 64)}),
            entry("spec:y", "spec", {"default": measured(50, "d" * 64)}),
        ]}
        self.now = json.loads(json.dumps(self.base["entries"]))

    def test_identical_passes(self):
        report = size_gate.compare(self.base, self.now)
        self.assertTrue(report["ok"], report)

    def test_size_increase_fails_on_any_target(self):
        self.now[0]["targets"]["devnet"]["size"] = 81
        report = size_gate.compare(self.base, self.now)
        self.assertFalse(report["ok"])
        self.assertIn("size grew 80 -> 81", report["failures"][0])

    def test_default_hash_drift_fails_at_the_same_size(self):
        self.now[0]["targets"]["both"]["sha256"] = "e" * 64
        report = size_gate.compare(self.base, self.now)
        self.assertFalse(report["ok"])
        self.assertTrue(any("default output hash drifted" in f
                            for f in report["failures"]))

    def test_non_default_hash_drift_only_warns(self):
        self.now[0]["targets"]["mainnet"]["sha256"] = "e" * 64
        report = size_gate.compare(self.base, self.now)
        self.assertTrue(report["ok"], report)
        self.assertEqual(len(report["warnings"]), 1)

    def test_size_decrease_passes_as_an_improvement(self):
        self.now[1]["targets"]["default"]["size"] = 40
        self.now[1]["targets"]["default"]["sha256"] = "e" * 64
        report = size_gate.compare(self.base, self.now)
        # A smaller default output still drifts the pinned hash, so it
        # fails until --write locks it in; the shrink itself is an
        # improvement, never a size failure.
        self.assertTrue(any("size shrank" in i
                            for i in report["improvements"]))
        self.assertFalse(any("size grew" in f for f in report["failures"]))

    def test_missing_and_extra_entries_fail(self):
        report = size_gate.compare(self.base, self.now[1:])
        self.assertFalse(report["ok"])
        self.now.append(entry("program:z", "program",
                              {"both": measured(1, "f" * 64)}))
        report = size_gate.compare(self.base, self.now)
        self.assertFalse(report["ok"])


class BaselineTest(unittest.TestCase):
    def test_committed_baseline_matches_this_tree(self):
        baseline = json.loads(size_gate.DEFAULT_BASELINE.read_text())
        self.assertEqual(baseline["schema"], size_gate.BASELINE_SCHEMA)
        report = size_gate.compare(baseline, size_gate.measure_all(ROOT))
        self.assertTrue(report["ok"], report)

    def test_write_roundtrip_is_byte_identical(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "size-baseline.json"
            self.assertEqual(
                size_gate.main(["--write", "--baseline", str(target)]), 0)
            self.assertEqual(target.read_bytes(),
                             size_gate.DEFAULT_BASELINE.read_bytes())
            self.assertEqual(size_gate.main(["--baseline", str(target)]), 0)


if __name__ == "__main__":
    unittest.main()
