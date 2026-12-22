import json
import unittest
from importlib.util import find_spec
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(find_spec("solders"), "solders (LiteSVM) is not installed")
class Test(unittest.TestCase):
    def test_same_inputs_as_the_benchmark_loop(self):
        from native import bench_loop as loop, sub100
        for lane in sub100.TRACKS.values():
            seed = int(loop.sha(f"{sub100.FROZEN_SEED}:0:{lane}".encode())[:15], 16)
            want = loop.LOADS[lane](loop.compile_target(lane), seed, 300)
            got = sub100.shard((loop.compile_target(lane), lane, sub100.FROZEN_SEED, 0, 300))
            self.assertEqual({k: v for k, v in got.items() if k != "cu_sum"}, {k: v for k, v in want.items() if k != "cu_sum"})
            self.assertAlmostEqual(got["cu_sum"], want["cu_sum"], delta=2)
        run = json.loads((ROOT / "benchmarks/loop/latest-million.json").read_text())
        self.assertEqual((run["seed"], run["shards"]), (sub100.FROZEN_SEED, sub100.SHARDS))
        for lane in run["lanes"].values():
            self.assertEqual(lane["transactions"], sub100.SHARDS * sub100.PER_SHARD)

    def test_verdicts(self):
        from native import bench_loop as loop, sub100
        crust = sub100.score(loop.compile_target("finance-full"), "finance-full", shards=1, count=300)
        self.assertTrue(sub100.verdict(crust, crust).startswith("same"))
        self.assertTrue(sub100.verdict({**crust, "cu_sum": crust["cu_sum"] - 1}, crust).startswith("lower"))
        self.assertTrue(sub100.verdict({**crust, "cu_sum": crust["cu_sum"] + 1}, crust).startswith("Crust"))
        # A program that answers wrongly is not valid, however cheap it is.
        wrong = sub100.score(loop.compile_target("canary"), "finance-full", shards=1, count=300)
        self.assertTrue(sub100.verdict({**wrong, "cu_sum": 0}, crust).startswith("not valid"))


if __name__ == "__main__":
    unittest.main()
