#!/usr/bin/env python3
"""Stage 0 checks for the clean-room SolanaBench race reference.

Run from the repository root:
    python3 research/solanabench-race/test_stage0.py

Offline, standard library only. Prints a deterministic summary.
"""
from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import reference as R  # noqa: E402

VECTOR_HASH = "779e21bd98b610939f002b5b1ceee0db81a9e57c8c226489d901f98aaa79208e"
SMOKE_HASH = "94a99b619e89f6247e51cce2c6720d1e172d48f7ab5b94e52ca81b54c5496c4d"


def load(name: str) -> dict:
    return json.loads((HERE / name).read_text(encoding="utf-8"))


class Stage0(unittest.TestCase):
    def test_corpus_hash(self):
        vectors = R.corpus()
        self.assertEqual(len(vectors), 10000)
        self.assertEqual(vectors[:10], R.HAND_PICKED)
        self.assertEqual(R.vector_hash(vectors), VECTOR_HASH)
        self.assertEqual(R.vector_hash(R.corpus(10)), SMOKE_HASH)
        self.assertTrue(all(R.in_domain(v) for v in vectors))

    def test_corpus_is_deterministic(self):
        self.assertEqual(R.corpus(), R.corpus())

    def test_rejections(self):
        rows = R.rejections()
        self.assertEqual(len(rows), 14)
        self.assertEqual(sum(1 for r in rows if r["kind"] == "domain"), 8)
        self.assertEqual([r["kind"] for r in rows[8:]], R.MALFORMED_REJECTIONS)
        self.assertTrue(all(not R.in_domain(r["input"]) for r in rows[:8]))
        self.assertEqual(rows[7]["input"][0], (1 << 64) - 1)

    def test_workload_list(self):
        names = [n for _, n in R.WORKLOADS]
        self.assertEqual(len(names), 48)
        self.assertEqual(len(set(names)), 48)
        self.assertEqual(len({g for g, _ in R.WORKLOADS}), 8)
        for n in names:
            R.oracle(n, 7, 3, 5, 2)
        with self.assertRaises(KeyError):
            R.oracle("not_a_workload", 1, 1, 1, 0)

    def test_oracle_spot_values(self):
        o = R.oracle
        self.assertEqual(o("sum", 2, 3, 1, 0), 5)
        self.assertEqual(o("multiply", 7, 6, 1, 0), 42)
        self.assertEqual(o("divide", 7, 2, 1, 0), 3)
        self.assertEqual(o("remainder", 7, 2, 1, 0), 1)
        self.assertEqual(o("distance", 3, 9, 1, 0), 6)
        self.assertEqual(o("ceil_div", 7, 2, 1, 0), 4)
        self.assertEqual(o("ceil_div", 8, 2, 1, 0), 4)
        self.assertEqual(o("and_mask", 12, 10, 1, 0), 8)
        self.assertEqual(o("or_mask", 12, 10, 1, 0), 14)
        self.assertEqual(o("toggle", 12, 10, 1, 0), 6)
        self.assertEqual(o("select_bits", 0b1100, 0b0011, 0b1010, 0), 0b1001)
        self.assertEqual(o("update_mask", 0b1100, 0b1010, 1, 0b0011), 0b1001)
        self.assertEqual(o("low12", 4097, 1, 1, 0), 1)
        self.assertEqual(o("padded_bytes", 9, 1, 1, 0), 16)
        self.assertEqual(o("priority_fee", 1000, 1000, 1, 0), 1)
        self.assertEqual(o("gross_up", 1, 3, 1, 0), 3334)

    def test_bitwise_forms_agree_on_corpus(self):
        # low12 as mask equals remainder; select/update agree with their xor forms.
        for x, y, z, v in R.corpus(2000):
            self.assertEqual(R.oracle("low12", x, y, z, v), x % 4096)
            self.assertEqual(R.oracle("select_bits", x, y, z, v), (x & z) | (y & (65535 ^ z)))
            self.assertEqual(R.oracle("update_mask", x, y, z, v), v ^ ((v ^ x) & y))

    def test_results_fit_u64(self):
        for _, name in R.WORKLOADS:
            for vec in R.corpus(500):
                value = R.oracle(name, *vec)
                self.assertTrue(0 <= value <= (1 << 64) - 1, name)

    def test_manifest(self):
        m = load("manifest.json")
        self.assertEqual(m["upstream"]["commit"], "d02fb48c52324bcb1117da4df01ad3aaf433ea6c")
        self.assertEqual(m["corpus"]["vectorHash"], VECTOR_HASH)
        self.assertEqual(m["corpus"]["vectorHash"], R.vector_hash(R.corpus()))
        self.assertEqual(m["rejections_per_workload"], 14)
        self.assertIsNone(m["published_author_reported_mean_cu"]["crust"])
        self.assertEqual(m["upstream"]["pinned_upstreams"]["rootbit"], "8092811ec5bd1f22700fc9d43f4455c65f3aeee0")
        self.assertEqual(m["upstream"]["pinned_upstreams"]["rattlec"], "109dccc01e11351735b1d96b33fba8f4c6960118")

    def test_coverage_lists_all_48(self):
        c = load("coverage.json")
        rows = c["rows"]
        self.assertEqual(len(rows), 48)
        self.assertEqual([(r["group"], r["workload"]) for r in rows], [tuple(w) for w in R.WORKLOADS])
        self.assertTrue(all(r["crust_program"] == "not implemented" for r in rows))
        self.assertEqual(c["crust_implemented"], 0)

    def test_no_absolute_paths_or_upstream_files(self):
        names = sorted(p.name for p in HERE.iterdir() if p.is_file())
        self.assertEqual(names, ["README.md", "coverage.json", "manifest.json", "reference.py", "test_stage0.py"])
        for name in names:
            text = (HERE / name).read_text(encoding="utf-8")
            for needle in ("/" + "workspace", "/" + "tmp/", "/" + "home/"):
                self.assertNotIn(needle, text, name)


def summary_line() -> str:
    s = R.summary()
    blob = json.dumps(s, sort_keys=True, separators=(",", ":")).encode("ascii")
    return f"vectorHash {s['vectorHash']} summarySha256 {hashlib.sha256(blob).hexdigest()}"


if __name__ == "__main__":
    import io
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=1).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(Stage0))
    # Drop unittest's wall-clock timing so the printed output is deterministic.
    lines = [ln for ln in stream.getvalue().splitlines() if not ln.startswith("Ran ")]
    print('\\n'.join(lines))
    print(summary_line())
    sys.exit(0 if result.wasSuccessful() else 1)
