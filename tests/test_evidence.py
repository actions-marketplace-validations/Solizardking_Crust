import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_evidence as ce  # noqa: E402

RECORDS = [json.loads(p.read_text()) for p in sorted((ROOT / "evidence/records").glob("*.json"))]


class Test(unittest.TestCase):
    def test_records_are_valid(self):
        self.assertTrue(RECORDS)
        for r in RECORDS:
            self.assertEqual(ce.check(r), [])

    def broken(self, change):
        r = copy.deepcopy(next(r for r in RECORDS if r["evidence"][0]["kind"] == "signature_conformance"))
        r["evidence"][0]["status"] = "local_checked"  # the status with the strictest rules
        self.assertEqual(ce.check(r), [])
        change(r)
        self.assertTrue(ce.check(r))

    def test_authorization_can_only_be_false(self):
        for value in (True, 0, None, "false", [], {}):
            self.broken(lambda r: r.update(authorization=value))
        self.broken(lambda r: r.pop("authorization"))

    def test_rules(self):
        e = lambda r: r["evidence"][0]
        self.broken(lambda r: r.update(approved=True))
        self.broken(lambda r: e(r).update(authorization=True))
        self.broken(lambda r: e(r).pop("signature_profile"))
        self.broken(lambda r: e(r).update(signature_profile="falcon"))
        self.broken(lambda r: e(r).update(kind="lean_theorem"))
        self.broken(lambda r: e(r).update(network="mainnet"))
        self.broken(lambda r: e(r).update(network="devnet"))
        self.broken(lambda r: e(r).pop("command"))
        self.broken(lambda r: e(r).update(artifacts=[]))
        self.broken(lambda r: e(r)["artifacts"][0].update(sha256="0" * 64))
        self.broken(lambda r: e(r)["artifacts"][0].update(path="a/../../outside"))
        self.broken(lambda r: r.update(limitations=[]))
        self.broken(lambda r: r.update(source_commit="main"))

    def test_an_unknown_schema_keyword_is_an_error(self):
        with self.assertRaises(ValueError):
            ce.problems("x", {"format": "uri"})


if __name__ == "__main__":
    unittest.main()
