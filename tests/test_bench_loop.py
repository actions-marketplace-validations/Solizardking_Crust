"""The benchmark loop must scale, stay reproducible and fail when it should."""
import copy
import json
import unittest
from importlib.util import find_spec
from unittest import mock

HAVE_SVM = find_spec("solders") is not None
if HAVE_SVM:
    from native import bench_loop as loop


def result(mismatches=0, mean=10.0):
    return {"transactions": 5, "accepted": 4, "rejected": 1, "mismatches": mismatches,
            "cu_sum": 40, "cu_mean": mean, "cu_max": 12, "per_second": 9}


@unittest.skipUnless(HAVE_SVM, "needs pinned solders")
class BenchLoop(unittest.TestCase):
    def setUp(self):
        self.base = json.loads(loop.BASELINE.read_text(encoding="utf-8"))
        self.found = {"kind": "search", "targets": {
            n: dict(elf_bytes=t["elf_bytes"], compile_ms=1.0, search="0 rewrites in 1 rounds", candidate=None,
                    **({"fixed": dict(mismatches=0, cu_mean=t["cu_mean"], cu_max=t["cu_max"])} if "cu_mean" in t else {}))
            for n, t in self.base["targets"].items()}}

    def gate(self, found=None, mismatches=0, expected=5):
        loads = [{"kind": "load", "lanes": {"draft-amm": result(mismatches)}}]
        return loop.gate(found or self.found, loads, self.base, expected)

    def test_load_and_shards_grow_then_cap(self):
        plans = [loop.plan(n, "schedule") for n in (1, 2, 10, 20, 9999)]
        self.assertEqual([p["transactions"] for p in plans], [100_000, 200_000, 1_000_000, 2_000_000, 2_000_000])
        self.assertEqual([p["shards"] for p in plans], [1, 2, 8, 16, 16])
        self.assertEqual(loop.plan(9999, "pull_request")["transactions"], loop.PR_LOAD)
        for p in plans:
            sizes = [loop.shard_size(p["transactions"], p["shards"], i) for i in p["matrix"]]
            self.assertEqual(sum(sizes), p["transactions"])
            self.assertLessEqual(max(sizes), loop.SHARD)

    def test_baseline_covers_every_target(self):
        self.assertEqual(self.base["targets"].keys(), loop.TARGETS.keys())

    def test_unchanged_run_passes(self):
        report = self.gate()
        self.assertTrue(report["passed"], report["regressions"])
        self.assertIn("pass", loop.markdown(report))

    def test_larger_elf_or_higher_cu_fails(self):
        for edit in (lambda t: t["token"].update(elf_bytes=t["token"]["elf_bytes"] + 8),
                     lambda t: t["draft-amm"]["fixed"].update(cu_mean=10_000.0),
                     lambda t: t["finance-full"]["fixed"].update(mismatches=1),
                     lambda t: t.pop("vault", None) or t.pop("ctc1-vault")):
            found = copy.deepcopy(self.found)
            edit(found["targets"])
            self.assertFalse(self.gate(found)["passed"])

    def test_smaller_elf_is_an_improvement(self):
        self.found["targets"]["token"]["elf_bytes"] -= 8
        report = self.gate()
        self.assertTrue(report["passed"])
        self.assertEqual(len(report["improvements"]), 1)

    def test_update_refuses_wrong_results(self):
        self.found["targets"]["draft-amm"]["fixed"]["mismatches"] = 1
        with self.assertRaises(SystemExit):
            loop.baseline_from(self.found)

    def test_wrong_result_or_missing_shard_fails(self):
        self.assertFalse(self.gate(mismatches=1)["passed"])
        self.assertFalse(self.gate(expected=6)["passed"])

    def test_load_is_reproducible_and_seeded(self):
        elf = loop.compile_target("draft-amm")
        a, b, c = (loop.amm_load(elf, seed, 400) for seed in (1, 1, 2))
        self.assertEqual(a, b)
        self.assertNotEqual(a["results_sha256"], c["results_sha256"])
        self.assertEqual((a["mismatches"], c["mismatches"]), (0, 0))
        self.assertGreater(a["rejected"], 0)

    def test_a_smaller_program_that_changes_results_is_rejected(self):
        # A do-nothing program is far smaller than the real transfer.
        broken = loop.compile_target("hello")
        with mock.patch.object(loop, "fixed_point", return_value=(broken, 1, 1)):
            row = loop.search_one("token")
        self.assertLess(len(broken), row["elf_bytes"])
        self.assertEqual(row["candidate"]["verdict"], "rejected")

    def test_rewrites_reach_a_fixed_point(self):
        elf = loop.compile_target("ctc1-vault")
        new, _, _ = loop.fixed_point(elf)
        self.assertEqual(loop.fixed_point(new)[0], new)


if __name__ == "__main__":
    unittest.main()
