import copy
import json
import unittest
from pathlib import Path
from conformance.check_catalog import check

class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(Path(__file__).with_name("catalog.json").read_text())

    def test_valid(self):
        self.assertEqual(check(self.data)["entries"], len(self.data["entries"]))

    def test_duplicate(self):
        self.data["entries"].append(copy.deepcopy(self.data["entries"][0]))
        with self.assertRaises(ValueError):
            check(self.data)

    def test_bad_sha(self):
        self.data["entries"][0]["blob_sha"] = "bad"
        with self.assertRaises(ValueError):
            check(self.data)

    def test_path(self):
        self.data["entries"][0]["path"] = "../bad"
        with self.assertRaises(ValueError):
            check(self.data)

    def test_schema(self):
        self.data["schema"] = "unknown"
        with self.assertRaises(ValueError):
            check(self.data)
