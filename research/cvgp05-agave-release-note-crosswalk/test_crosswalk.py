#!/usr/bin/env python3
"""Unit tests incl. negative controls. Stdlib only, offline."""
import copy
import json
import os
import unittest

import check_crosswalk as cc

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = json.load(open(os.path.join(HERE, "crosswalk.json"), encoding="utf-8"))
ROOT = cc.repo_root()


class CrosswalkTests(unittest.TestCase):
    def test_real_crosswalk_passes(self):
        self.assertEqual(cc.check(DATA, ROOT), [])

    def test_counts_reconcile(self):
        self.assertEqual(sum(DATA["inventory_counts"].values()), DATA["inventory_total_citations"])
        self.assertEqual(sum(DATA["statement_counts"].values()), len(DATA["statements"]))

    def test_cv_receipt_pin_is_452(self):
        q03 = [s for s in DATA["statements"] if s["id"] == "Q03"][0]
        self.assertEqual(q03["classification"], "already-qualified")

    def test_negative_tampered_needle(self):
        d = copy.deepcopy(DATA)
        d["statements"][0]["crust_citations"][0]["needle"] = "NO-SUCH-TEXT-XYZ"
        self.assertTrue(any("needle" in e for e in cc.check(d, ROOT)))

    def test_negative_missing_qualifier(self):
        d = copy.deepcopy(DATA)
        for s in d["statements"]:
            if s["classification"] == "needs-qualifier":
                s["recommended_qualifier"] = "  "
                break
        self.assertTrue(any("without recommended qualifier" in e for e in cc.check(d, ROOT)))

    def test_negative_dropped_citation(self):
        d = copy.deepcopy(DATA)
        d["inventory"] = d["inventory"][:-1]
        self.assertTrue(any("inventory drift" in e for e in cc.check(d, ROOT)))

    def test_negative_invented_431_release(self):
        d = copy.deepcopy(DATA)
        for s in d["sources"]:
            if s["version"] == "4.3.1":
                s["tag"] = "v4.3.1"
        self.assertTrue(any("4.3.1" in e for e in cc.check(d, ROOT)))

    def test_negative_unknown_classification(self):
        d = copy.deepcopy(DATA)
        d["statements"][0]["classification"] = "probably-fine"
        d["statement_counts"] = {}
        self.assertTrue(any("unknown classification" in e for e in cc.check(d, ROOT)))

    def test_no_network_imports(self):
        src = open(os.path.join(HERE, "check_crosswalk.py"), encoding="utf-8").read()
        for bad in ("import socket", "import urllib", "import requests", "http.client"):
            self.assertNotIn(bad, src)


if __name__ == "__main__":
    unittest.main()
