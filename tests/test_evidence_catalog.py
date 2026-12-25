"""One evidence catalog: levels are earned, versions are recorded, and every reader shows the same file."""
import copy
import json
from pathlib import Path
import re
import sys
import unittest

from studio import toolchain

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import evidence_catalog as ec  # noqa: E402

DATA = json.loads(ec.SOURCE.read_bytes())
CATALOG = json.loads((ROOT / "site/evidence-catalog.json").read_bytes())


def record(**changes):
    return {**copy.deepcopy(DATA["records"][0]), "checks": [], "receipts": [], **changes}


def check(by="someone", outcome="same_result"):
    return {"by": by, "outcome": outcome, "found": "Matched.", "url": "https://github.com/Solizardking/Crust/pull/1"}


class EvidenceCatalogTest(unittest.TestCase):
    def test_a_level_is_earned(self):
        receipt = [{"path": "a.json", "sha256": "0" * 64}]
        self.assertEqual(ec.level(record()), "prototype")
        self.assertEqual(ec.level(record(receipts=receipt)), "recorded")
        self.assertEqual(ec.level(record(receipts=receipt, checks=[check(outcome="partial")])), "reviewed")
        self.assertEqual(ec.level(record(checks=[check(outcome="review")])), "reviewed")
        self.assertEqual(ec.level(record(checks=[check()])), "reproduced")
        own = record(receipts=receipt, checks=[check(by=DATA["records"][0]["author"].upper())])
        self.assertEqual(ec.level(own), "recorded")
        self.assertTrue(ec.problems([own]))

    def test_bad_records_are_refused(self):
        for bad in ({"level": "reproduced"}, {"revision": "main"}, {"limit": ""}, {"kind": "audit"}, {"id": "EV-1"},
                    {"source": "https://github.com/someone/else/pull/1"}, {"source": "https://github.com/Solizardking/Crust/tree/main"},
                    {"receipts": [{"path": "../x", "sha256": "0" * 64}]}, {"checks": [check(outcome="verified")]}):
            with self.subTest(bad=bad):
                self.assertTrue(ec.problems([record(**bad)]))
        self.assertTrue(ec.problems([record(), record()]))

    def test_a_change_needs_a_new_version(self):
        data = copy.deepcopy(DATA)
        data["records"][0]["result"] = "Something else."
        with self.assertRaisesRegex(ValueError, "--release"):
            ec.build(data)

    def test_published_files_are_current(self):
        self.assertEqual((ROOT / "site/evidence-catalog.json").read_text(encoding="utf-8"), ec.encoded())
        self.assertEqual((ROOT / "site/c.html").read_text(encoding="utf-8"), ec.crust_c_page())
        self.assertEqual((ROOT / "site/evidence.html").read_text(encoding="utf-8"), ec.evidence_page())

    def test_the_site_and_mcp_read_the_same_version(self):
        stamp = ec.stamp(CATALOG)
        portal, crust_c = ((ROOT / "site" / n).read_text(encoding="utf-8") for n in ("research.html", "c.html"))
        self.assertIn(stamp, portal)
        self.assertIn(stamp, crust_c)
        ids = {r["id"].lower() for r in CATALOG["records"]}
        self.assertEqual(set(re.findall(r'id="(ev-\d+)"', portal)), ids)
        page = (ROOT / "site/evidence.html").read_text(encoding="utf-8")
        self.assertIn(stamp, page)
        for level in CATALOG["levels"]:
            group = page.split(f'<div class="evl {level}"')[1].split('<div class="evl ')[0]
            self.assertEqual(re.findall(r'id="(ev-\d+)"', group), [r["id"].lower() for r in CATALOG["records"] if r["level"] == level])
        listed = toolchain.call_tool("crust_evidence", {})
        self.assertEqual((listed["catalog_version"], listed["records_sha256"]), (CATALOG["version"], CATALOG["records_sha256"]))
        self.assertEqual([(r["id"], r["level"]) for r in listed["records"]], [(r["id"], r["level"]) for r in CATALOG["records"]])
        c = toolchain.call_tool("crust_evidence", {"track": "crust-c"})["records"]
        self.assertEqual({r["id"].lower() for r in c}, set(re.findall(r'id="(ev-\d+)"', crust_c)))

    def test_mcp_filters_and_bounds(self):
        rows = toolchain.call_tool("crust_evidence", {"level": "prototype"})["records"]
        self.assertTrue(rows and all(r["level"] == "prototype" and not r["checked_by"] for r in rows))
        one = toolchain.call_tool("crust_evidence", {"record_id": "EV-0001"})
        self.assertEqual(one["record"], CATALOG["records"][0])
        self.assertFalse(one["proof_replayed"])
        self.assertEqual(toolchain.call_tool("crust_evidence", {"record_id": "EV-9999"})["status"], "not_found")
        for bad in ({"level": "audited"}, {"record_id": "1"}, {"track": ""}, {"level": ["reviewed"]}, {"url": "x"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                toolchain.call_tool("crust_evidence", bad)

    def test_every_research_record_and_note_is_covered(self):
        text = json.dumps(DATA["records"])
        catalog = json.loads((ROOT / "site/research-catalog.json").read_bytes())
        # Imports of snapshots, a build check, and earlier parts of a pull request that is listed.
        skip = {f"https://github.com/Solizardking/Crust/pull/{n}" for n in (325, 370, 376, 384, 392)}
        skip |= {"https://github.com/Solizardking/Crust/pull/383", "https://github.com/Solizardking/pqai/pull/37"}
        self.assertEqual([r["url"] for r in catalog["research"] if r["url"] not in skip and f'{r["url"]}"' not in text
                          and f'{r["url"]}#' not in text], [])
        for note in json.loads((ROOT / "svm-notes/registry/index.json").read_bytes())["notes"]:
            self.assertTrue(note["directory"] in text or note["id"] in {"SVMN-0332", "SVMN-0333"}, note["id"])


if __name__ == "__main__":
    unittest.main()
