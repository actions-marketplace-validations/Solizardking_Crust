"""Public benchmark figures must match the committed receipts."""
import importlib.util
import json
import re
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("benchmark_render", ROOT / "benchmarks/graphics/render.py")
render = importlib.util.module_from_spec(spec)
spec.loader.exec_module(render)


class Graphics(unittest.TestCase):
    def test_cards_match_the_receipts(self):
        self.assertEqual(render.PAGE.read_text(encoding="utf-8"), render.build(),
                         "run python3 benchmarks/graphics/render.py --images")
        for key in render.CARDS:
            self.assertTrue((ROOT / f"marketing/crust-{key}.png").is_file(), key)
        for key in render.SITE:
            self.assertTrue((ROOT / f"site/benchmarks/crust-{key}.webp").is_file(), key)

    def test_site_and_readme_match_the_rematch(self):
        site = (ROOT / "site/evidence.html").read_text(encoding="utf-8")
        match = render.receipt("finance-full-14-op-rematch")["accepted"]
        for name, row in match["per_operation"].items():
            cells = re.search(rf"\({row['opcode']}\)</td><td class=\"num[^>]*>([\d.]+)</td><td class=\"num\">([\d.]+)</td>", site)
            self.assertEqual(cells.groups(), (f"{row['crust']['mean']:.2f}", f"{row['rootbit']['mean']:.2f}"), name)
        for page in ("site/evidence.html", "BENCHMARK.md"):
            text = (ROOT / page).read_text(encoding="utf-8")
            for value in match["mean_cu"].values():
                self.assertIn(f"{value:.2f}", text, page)
        self.assertIn(f"{match['mean_cu']['crust']:.1f} CU", (ROOT / "README.md").read_text(encoding="utf-8"))

    def test_rematch_and_loop_used_the_shipped_program(self):
        from compiler.sbpf_finance_full import full_image
        import hashlib
        sha = hashlib.sha256(full_image()).hexdigest()
        self.assertEqual(render.receipt("finance-full-14-op-rematch")["crust"]["elf_sha256"], sha)
        self.assertEqual(render.receipt("finance-full-14-op-progress")["after"]["elf_sha256"], sha)
        loop = json.loads((ROOT / "benchmarks/loop/latest-million.json").read_text(encoding="utf-8"))
        self.assertEqual(loop["lanes"]["finance-full"]["elf_sha256"], sha)

    def test_bonding_curve_claims_match_the_receipts(self):
        folder = "examples/launchpad"
        c = render.receipt("replay", f"{folder}/results")["compute_units"]
        rounds = {n: render.receipt("my-result", f"{folder}/entries/{e}")["compute_units"] for n, e in ((1, "0sumTX"), (2, "0sumTX-round2"))}
        latest = render.receipt("round-3", f"{folder}/results")
        self.assertEqual((latest["compute_units"]["crust"], latest["compute_units"]["rust"]), (c["crust"], rounds[2]["rust"]))
        both = lambda v: (v["median"], v["worst"])
        size = {n: {k: v["elf_bytes"] for k, v in render.receipt("my-result", f"{folder}/entries/{e}")["programs"].items()} for n, e in ((1, "0sumTX"), (2, "0sumTX-round2"))}
        text = (ROOT / folder / "CHALLENGE.md").read_text(encoding="utf-8")
        for number, name, v, weight in ((3, "**Crust**", c["crust"], latest["programs"]["crust"]["elf_bytes"]), (2, "[@0sumTX]", rounds[2]["rust"], size[2]["rust"]),
                                        (2, "**Crust**", rounds[2]["crust"], size[2]["crust"]), (1, "[@0sumTX]", rounds[1]["rust"], size[1]["rust"]),
                                        (1, "**Crust**", rounds[1]["crust"], size[1]["crust"])):
            (buy, worst_buy), (sell, worst_sell), claim = both(v["buy"]), both(v["sell"]), v["claim_fees"]
            row = f"| {buy} / {worst_buy} | {sell} / {worst_sell} | {claim} | {weight:,} |"
            self.assertTrue(any(line.startswith(f"| {number} | {name}") and row in line for line in text.splitlines()), (number, name))
        best = c["crust"]
        self.assertIn("a buy takes **{}** compute units, a sell **{}** and a claim **{}**".format(best["buy"]["median"], best["sell"]["median"], best["claim_fees"]), text)
        more = latest["more_compute_units"]
        for key, line in (("buys_from_0.001_sol", "the medians are {} for Crust and {} for @0sumTX"), ("refused_buys", "{} against {} for a buy"),
                          ("refused_sells", "{} against {} for a sell")):
            self.assertIn(line.format(more["crust"][key]["median"], more["rust"][key]["median"]), text)
        site = (ROOT / "site/benchmarks.html").read_text(encoding="utf-8")
        for k, v in {**c, "hand": rounds[2]["rust"]}.items():  # "ahead in every column" and the art stop being true if any of these change
            self.assertIn(f"{10 ** 6 // v['buy']['median']:,}", site)
            if k != "crust":
                self.assertTrue(all(c["crust"][op]["median"] < v[op]["median"] for op in ("buy", "sell"))
                                and c["crust"]["claim_fees"] < v["claim_fees"], k)

    def test_every_site_image_exists(self):
        for page in (ROOT / "site").glob("*.html"):
            for src in re.findall(r'<img[^>]* src="([^"]+)"', page.read_text(encoding="utf-8")):
                self.assertTrue((ROOT / "site" / src).is_file(), f"{page.name}: {src}")


if __name__ == "__main__":
    unittest.main()
