"""The rival join refuses mismatched trades and CU, using synthetic rows."""
import copy
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("rivals", ROOT / "benchmarks/draft-amm-802/rivals.py")
rivals = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(rivals)


def rows():
    local, pools, rerun = [], [], []
    trade = {f: "1" for f in rivals.TRADE}
    keys = [(s, s, n) for s in range(1, 9) for n in range(1, 101)] + [(9, 10, 1), (9, 11, 1)]
    for x, y, n in keys:
        at = {"start_x": str(x), "start_y": str(y), "swap": str(n)}
        local.append({**at, "local_cu": "70"})
        rerun.append({**at, **trade, "rootbit_cu": "70", "crust_124_cu": "70"})
        if x == y:
            pools.append({"start_each_side": str(x), "swap": str(n), **trade,
                          "rootbit_cu": "70", "rattle_cu": "60"})
    return local, pools, rerun


class Join(unittest.TestCase):
    def test_counts_ties_and_losses(self):
        total = rivals.join(*rows())["all_pools"]
        self.assertEqual(total["rootbit"]["equal"], 800)
        self.assertEqual(total["rattle"]["crust_higher"], 800)

    def test_rejects_tampering(self):
        for table, field in ((0, "local_cu"), (1, "min_out"), (1, "rootbit_cu"), (2, "amount_in")):
            data = copy.deepcopy(rows())
            data[table][0][field] = "999"
            with self.subTest(field=field), self.assertRaises(SystemExit):
                rivals.join(*data)

    def test_rejects_missing_swap(self):
        local, pools, rerun = rows()
        with self.assertRaises(SystemExit):
            rivals.join(local, pools[1:], rerun)

    def test_receipt_agrees_with_802_receipt(self):
        load = lambda n: json.loads((ROOT / "native/receipts" / n).read_text(encoding="utf-8"))
        new, old = load("draft-amm-rivals.json"), load("draft-amm-802.json")
        for a, b in zip(new["pools"], old["pools"], strict=True):
            self.assertEqual((a["size"], a["crust"]["mean_cu"], a["rootbit"]["mean_cu"]),
                             (b["size"], b["crust_main_mean"], b["rootbit_mean"]))


if __name__ == "__main__":
    unittest.main()
