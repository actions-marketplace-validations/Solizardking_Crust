"""The Research Lab must not hide a proof, pass a fake, or show an old result as a current one."""
import copy
import io
import json
import subprocess
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from crustcli import lab
from prover.engine import find_lean
from studio import lab as studio_lab

ROOT = Path(__file__).resolve().parents[1]
LEAN = find_lean()
CATALOG = lab.load_catalog()


def row(**change):
    base = {"id": "A.lean", "kind": lab.LEAN, "group": "language", "path": "A.lean", "status": "verified", "reason": None,
            "sha256": "a" * 64, "theorems": [lab._theorem("t", "True", [])]}
    return dict(base, **change)


def report(*rows, **change):
    out = {"schema": lab.REPORT_SCHEMA, "lab_version": "1.0.0", "date": "2026-12-22T00:00:00Z", "by": {"name": None, "independent": False},
           "environment": {}, "results": list(rows), "limits": [], "complete": True}
    return dict(out, summary=lab.summarize(out), **change)


class Finding(unittest.TestCase):
    def test_every_proof_in_the_repository_is_listed(self):
        found = {a["id"] for a in lab.artifacts()}
        tracked = subprocess.run(["git", "ls-files", "*.lean", "*.json"], cwd=ROOT, capture_output=True, text=True).stdout.split("\n")
        for path in filter(None, tracked):
            if path.endswith(".lean"):
                separate = path.startswith(lab.SEPARATE_PROJECTS)   # the imported snapshots (crust-svm, crypto-notes, percolator-crust)
                self.assertTrue(path in found or path in CATALOG["not_proofs"] or separate, path)
                if separate:
                    self.assertNotIn(path, found, path)
            elif (ROOT / path).is_file():
                try:
                    data = json.loads((ROOT / path).read_text(encoding="utf-8"))
                except ValueError:                          # a fixture that is broken on purpose
                    continue
                if isinstance(data, dict) and data.get("schema") in lab.RECEIPT_KINDS:
                    if path.startswith(lab.SEPARATE_PROJECTS):   # imported snapshots the lab leaves out
                        self.assertNotIn(path, found, path)
                    else:
                        self.assertIn(path, found)

    def test_a_spec_without_a_receipt_is_proved_from_source(self):
        kinds = {a["id"]: a["kind"] for a in lab.artifacts()}
        gate = "examples/crypto-notes/svm-hybrid-pq-authorization/program.crust"
        self.assertEqual(kinds[gate], lab.SOURCE)
        self.assertNotIn("chains/bridge/solana_zcash_bridge_v2.crust", kinds)     # its receipt covers it

    def test_the_catalog_has_no_dead_entry(self):
        used = {a["group"] for a in lab.artifacts()}
        for group in CATALOG["groups"]:
            self.assertIn(group["id"], used)
            self.assertTrue(group["scope"] and group["limits"], group["id"])
            for _, target in group["docs"]:
                self.assertTrue(target.startswith("https://github.com/Solizardking/") or (ROOT / target).is_file(), target)

    def test_a_pinned_file_must_match(self):
        item = dict(lab.artifacts()[-1])
        with mock.patch.object(lab, "fetch", return_value=(b"{}", None)):
            self.assertEqual(lab.check(item)["status"], "failed")

    def test_a_private_or_missing_file_is_not_a_pass(self):
        gone = urllib.error.HTTPError("u", 404, "Not Found", None, None)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict("os.environ", {"XDG_CACHE_HOME": tmp}), \
                mock.patch("urllib.request.urlopen", side_effect=gone):
            self.assertEqual(lab.fetch("a/b", "c", "d"), (None, "not public: GitHub answers 404"))
            self.assertEqual(lab.check(dict(lab.artifacts()[-1]))["status"], "not_run")


@unittest.skipUnless(LEAN, "needs Lean")
class Checking(unittest.TestCase):
    def check(self, text, name="A.lean", **files):
        with tempfile.TemporaryDirectory() as tmp:
            for other, body in files.items():
                (Path(tmp) / f"{other}.lean").write_text(body)
            (Path(tmp) / name).write_text(text)
            return lab.check({"id": name, "kind": lab.LEAN, "group": "other", "path": name}, Path(tmp), LEAN)

    def test_fakes_are_refused(self):
        self.assertEqual(lab.self_test(LEAN), [])
        for name, source in lab.FAKES.items():
            with self.subTest(name):
                got = self.check(source)
                self.assertEqual(got["status"], "failed")
                self.assertTrue(got["reason"])

    def test_an_honest_file(self):
        got = self.check("import Base\nstructure S where\n  n : Nat\ntheorem t : 1 = 1 := base", Base="theorem base : 1 = 1 := rfl")
        self.assertEqual((got["status"], got["reason"]), ("verified", None))
        self.assertEqual([(t["name"], t["statement"], t["axioms"]) for t in got["theorems"]], [("t", "Eq 1 1", [])])
        self.assertGreater(got["generated_theorems"], 0)
        self.assertEqual(got["imports"][0]["module"], "Base")

    def test_a_fake_import_is_refused(self):
        self.assertEqual(self.check("import Base\ntheorem t : False := base", Base="theorem base : False := by sorry")["status"], "failed")

    def test_a_receipt_that_proves_nothing_is_not_a_pass(self):
        open_claim = json.dumps({"obligations": [{"name": "o", "status": "not_attempted", "backend": None, "statement": "True"}],
                                 "source_sha256": ""}).encode()
        with mock.patch("prover.engine.verify_receipt", return_value=(0, [])):
            self.assertEqual(lab._check_spec(open_claim, {}, ROOT, LEAN)[0], "not_run")

    def test_specs_are_proved_from_source(self):
        spec = 'spec s {\n  chain solana;\n  fn f(a: bool) -> bool { a }\n  obligation o {\n    statement: "%s";\n    proof: "%s";\n  }\n}\n'
        good = lab._check_source((spec % ("f true = true", "rfl")).encode(), {}, ROOT, LEAN)
        self.assertEqual((good[0], [t["name"] for t in good[2]]), ("verified", ["o"]))
        bad = lab._check_source((spec % ("f true = false", "by sorry")).encode(), {}, ROOT, LEAN)
        self.assertEqual((bad[0], bad[2]), ("failed", []))

    def test_a_broken_checker_stops_the_run(self):
        with mock.patch.object(lab, "self_test", return_value=["sorry"]), self.assertRaises(lab.LabError):
            lab.verify(ids=["Transition.lean"], say=lambda _: None)


class Reports(unittest.TestCase):
    def test_a_deployed_program_must_match_its_pin(self):
        pins = {"programs": [dict(CATALOG["programs"][0])]}
        for label, status in (("matched", "matches"), ("failed", "failed"), ("not_run", "not_run")):
            with mock.patch("crustcli.note._ev_onchain_program", return_value={"label": label, "slot": 1}):
                self.assertEqual(lab.check_programs(pins, True)[0]["status"], status)
        self.assertEqual(lab.check_programs(pins, False)[0]["status"], "not_run")

    def test_a_crash_is_a_failure(self):
        with mock.patch.dict(lab.CHECKS, {lab.LEAN: mock.Mock(side_effect=RuntimeError("boom"))}):
            got = lab.check({"id": "x", "kind": lab.LEAN, "group": "other", "path": "Transition.lean"}, ROOT, "lean")
        self.assertEqual(got["status"], "failed")
        self.assertIn("boom", got["reason"])

    def test_the_shape_is_checked(self):
        self.assertEqual(lab.problems(report(row())), [])
        bad = report(row())
        bad["summary"]["verified"] = 2
        for broken in ({}, bad, report(row(theorems=[])), report(row(sha256=None)), report(row(status="failed")),
                       report(row(status="great")), report(row(), row())):
            self.assertTrue(lab.problems(broken))

    def test_compare(self):
        def verdict(mine, other):
            return [r[0] for r in lab.compare(mine, other)]
        mine = report(row())
        self.assertEqual(verdict(mine, mine), ["same"])
        self.assertEqual(verdict(mine, report(row(status="failed", reason="no"))), ["differs"])
        self.assertEqual(verdict(mine, report(row(theorems=[lab._theorem("t", "False", [])]))), ["differs"])
        self.assertEqual(verdict(mine, report(row(theorems=[lab._theorem("t", "True", ["propext"])]))), ["differs"])
        self.assertEqual(verdict(mine, report(row(sha256="b" * 64))), ["changed"])
        self.assertEqual(verdict(mine, report(row(status="not_run", reason="no Lean"))), ["not_compared"])
        self.assertEqual(verdict(mine, report(row(), row(id="B.lean"))), ["same", "missing"])

    def test_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            for result, code in ((row(), 0), (row(status="failed", reason="x"), 1), (row(status="not_run", reason="x"), 3)):
                made = dict(report(result), baselines=[], programs=[])
                args = mock.Mock(lab_command="verify", ids=[], offline=False, online=False, out=Path(tmp) / "r.json")
                with mock.patch.object(lab, "verify", return_value=made), redirect_stdout(io.StringIO()):
                    self.assertEqual(lab.run(args), code)

    def test_published_reports_are_well_formed(self):
        published = json.loads((ROOT / lab.REPORT).read_text(encoding="utf-8"))
        self.assertEqual(lab.problems(published), [])
        self.assertEqual(published["refused_fakes"], sorted(lab.FAKES))
        self.assertFalse(published["by"]["independent"])
        self.assertEqual((ROOT / "research/lab/REPORT.md").read_text(encoding="utf-8"), lab.markdown(published, CATALOG) + "\n")
        for path in (ROOT / "research/lab/reproductions").glob("*.json"):
            with self.subTest(path.name):
                self.assertEqual(lab.problems(json.loads(path.read_text(encoding="utf-8"))), [])


class Studio(unittest.TestCase):
    def test_everything_in_the_report_is_shown(self):
        page, published = studio_lab.build(), json.loads((ROOT / lab.REPORT).read_text(encoding="utf-8"))
        shown = [a["id"] for g in page["groups"] for a in g["artifacts"]]
        self.assertEqual(sorted(shown), sorted(r["id"] for r in published["results"]))
        self.assertEqual(len(page["records"]), len(list((ROOT / "evidence/records").glob("*.json"))))
        self.assertTrue(all(g["scope"] for g in page["groups"]))

    def test_an_old_result_is_marked(self):
        here = {"path": "Transition.lean", "sha256": studio_lab.hashlib.sha256((ROOT / "Transition.lean").read_bytes()).hexdigest()}
        self.assertEqual(studio_lab._now(here, ROOT), "same")
        self.assertEqual(studio_lab._now(dict(here, sha256="0" * 64), ROOT), "changed")
        self.assertEqual(studio_lab._now(dict(here, path="Gone.lean"), ROOT), "missing")

    def test_the_page_needs_no_wallet_and_writes_no_html(self):
        script = (ROOT / "studio/lab.js").read_text(encoding="utf-8")
        for word in ("innerHTML", "insertAdjacentHTML", "wallet", "signMessage", "localStorage", "POST"):
            self.assertNotIn(word, script)
        self.assertEqual(script.count("fetch("), 1)

    def test_it_is_served(self):
        from studio import __main__ as server
        self.assertIn("/lab.js", server.STATIC)
        html = (ROOT / "studio/index.html").read_text(encoding="utf-8")
        for name in ("lab-summary", "lab-groups", "lab-records", "lab-pins", "lab-search", "lab-reproductions"):
            self.assertIn(f'id="{name}"', html)


if __name__ == "__main__":
    unittest.main()
