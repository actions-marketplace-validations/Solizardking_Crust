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
        c = render.receipt("replay", "examples/launchpad/results")["compute_units"]
        c["entry"] = render.receipt("my-result", "examples/launchpad/entries/0sumTX")["compute_units"]["rust"]
        leader = render.receipt("my-result", "examples/launchpad/entries/0sumTX-round2")["compute_units"]["rust"]
        both = lambda v: (v["median"], v["worst"])
        text = (ROOT / "examples/launchpad/CHALLENGE.md").read_text(encoding="utf-8")
        for name, v, mark in (("**@0sumTX, round 2 leader**", leader, "**"), ("**Crust, round 2**", c["crust"], "**"),
                              ("@0sumTX, round 1 winner", c["entry"], "")):
            (buy, worst_buy), (sell, worst_sell), claim = both(v["buy"]), both(v["sell"]), v["claim_fees"]
            self.assertIn(f"| {name} | {mark}{buy}{mark} / {worst_buy} | {mark}{sell}{mark} / {worst_sell} | {mark}{claim}{mark} |", text)
        self.assertIn(f"Crust stands at {c['crust']['buy']['median'] + c['crust']['sell']['median'] + c['crust']['claim_fees']} ", text)
        self.assertIn(f"@0sumTX stands at {leader['buy']['median'] + leader['sell']['median'] + leader['claim_fees']}.", text)
        site = (ROOT / "site/benchmarks.html").read_text(encoding="utf-8")
        for k, v in c.items():  # the art, which shows the start of round 2, stops being true if any of these change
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
