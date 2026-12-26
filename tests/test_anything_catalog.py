import unittest
from scripts.build_anything_catalog import ROOT, outputs, read


class AnythingCatalogTests(unittest.TestCase):
    def test_corpus_and_categories(self):
        c = read(ROOT / "site/anything-catalog.json")
        self.assertEqual(len(c["lanes"]), 10)
        self.assertEqual((c["reference_active"], c["reference_generated"]), (6696, 3629))
        self.assertEqual(sum(c["counts"].values()), 10)
        lanes = {r["id"]: r for r in c["lanes"]}
        self.assertIn("partial projections", lanes["CA-04"]["generated"])
        self.assertIn("0 full translations", lanes["CA-08"]["generated"])
        self.assertIn("feature-gated", lanes["CA-10"]["generated"])

    def test_generated_pages(self):
        for path, expected in outputs(read(ROOT / "site/anything-catalog.json")).items():
            self.assertEqual(path.read_text(encoding="utf-8"), expected, path.name)
