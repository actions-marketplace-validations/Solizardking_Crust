"""TEST ONLY regression tests for the fictional Crust Fair Launch prototype (examples/fair-launch)."""
import hashlib
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "examples" / "fair-launch"
sys.path.insert(0, str(HERE))

import check  # noqa: E402
import reference  # noqa: E402

FIXTURES = json.loads((HERE / "fixtures.json").read_text(encoding="utf-8"))["cases"]
COMPARED = check.COMPARED


def load_control(name):
    return check.load_control(name)


class FairLaunchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = check.run()

    def test_check_passes(self):
        self.assertEqual(self.result["status"], "passed")
        self.assertEqual(self.result["model_reference_mismatches"], 0)
        self.assertEqual(self.result["conservation_failures"], 0)
        self.assertEqual(self.result["limit_failures"], 0)

    def test_crust_kernels_match_reference_on_every_fixture(self):
        kernels = check.Kernels((HERE / "fair_launch_ledger.crust").read_text(encoding="utf-8"))
        for case in FIXTURES:
            with self.subTest(case=case["id"]):
                want = reference.allocate(case)
                got = check.crust_outcome(kernels, case)
                self.assertEqual({k: want[k] for k in COMPARED}, {k: got[k] for k in COMPARED})

    def test_fixture_modes_and_refusals(self):
        by_id = {c["id"]: reference.allocate(c) for c in FIXTURES}
        self.assertEqual(by_id["undersubscribed"]["mode"], "undersubscribed")
        self.assertEqual(by_id["exact_fill"]["mode"], "exact_fill")
        self.assertEqual(by_id["exact_fill"]["unallocated"], 0)
        self.assertEqual(by_id["oversubscribed_with_dust"]["allocations"], [33, 33, 33])
        self.assertEqual(by_id["oversubscribed_with_dust"]["unallocated"], 1)
        self.assertEqual(by_id["zero_requests"]["mode"], "no_demand")
        self.assertEqual(by_id["cap_binding"]["capped_requests"], [100, 50, 100])
        self.assertEqual(by_id["max_participants_exceeded"]["reason"], "too_many_participants")
        self.assertEqual(by_id["max_participants_zero"]["reason"], "max_participants_zero")
        self.assertEqual(by_id["fee_above_10000_bps"]["reason"], "fee_bps_above_10000")
        self.assertEqual(by_id["fee_full_10000_bps"]["distributable"], 0)
        self.assertEqual(by_id["fee_rounds_down"]["fee"], 1)
        self.assertEqual(by_id["invalid_request_above_u64"]["reason"], "invalid_u64")
        self.assertEqual(by_id["invalid_leading_zero"]["reason"], "invalid_u64")
        self.assertEqual(by_id["total_capped_above_u64"]["reason"], "total_capped_above_u64")
        modes = {r["mode"] for r in by_id.values() if r["status"] == "accepted"}
        self.assertEqual(modes, {"undersubscribed", "exact_fill", "oversubscribed", "no_demand"})

    def test_conservation_and_limits(self):
        for case in FIXTURES:
            r = reference.allocate(case)
            if r["status"] != "accepted":
                continue
            with self.subTest(case=case["id"]):
                self.assertEqual(r["fee"] + r["allocated_sum"] + r["unallocated"], int(case["supply"]))
                self.assertLessEqual(r["allocated_sum"], r["distributable"])
                self.assertTrue(reference.within_limits(case, r))
                self.assertGreaterEqual(r["unallocated"], 0)

    def test_negative_controls_are_detected(self):
        for name in check.CONTROLS:
            with self.subTest(control=name):
                self.assertTrue(self.result["controls"][name]["detected"])
                mod = load_control(name)
                diffs = [c["id"] for c in FIXTURES
                         if any(reference.allocate(c)[k] != mod.allocate(c).get(k) for k in COMPARED)]
                self.assertTrue(diffs, f"control {name} was not detected")

    def test_floor_muldiv_matches_python_on_large_values(self):
        import random
        kernels = check.Kernels((HERE / "fair_launch_ledger.crust").read_text(encoding="utf-8"))
        m = (1 << 64) - 1
        rng = random.Random(20261226)
        cases = [(m, m, m), (m, 1, 2), (2**63, 2**63, 2**63 + 1), (m, m - 1, m)]
        for _ in range(40):
            c = rng.randrange(1, m + 1)
            b = rng.randrange(0, c + 1)
            a = rng.randrange(0, m + 1)
            cases.append((a, b, c))
        for a, b, c in cases:
            with self.subTest(a=a, b=b, c=c):
                self.assertEqual(kernels.call("floor_muldiv", a, b, c), a * b // c)

    def test_preview_is_static_and_local_only(self):
        preview = self.result["preview"]
        self.assertTrue(preview["passed"], preview)
        html = (HERE / "preview" / "fair-launch.html").read_text(encoding="utf-8")
        self.assertIn("TEST ONLY", html)
        ledger_sha = hashlib.sha256((HERE / "fair_launch_ledger.crust").read_bytes()).hexdigest()
        self.assertIn(ledger_sha, html)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_preview_js_matches_reference(self):
        script = (
            "const m = require(process.argv[1]);const fx = require(process.argv[2]);"
            "console.log(JSON.stringify(fx.cases.map(c => {const r = m.allocate(c);"
            "const o = {};for (const k of ['status','reason','mode','allocations','allocated_sum','unallocated','fee','distributable'])"
            "{ if (r[k] !== undefined) o[k] = typeof r[k] === 'bigint' ? r[k].toString() : Array.isArray(r[k]) ? r[k].map(String) : r[k]; }"
            "return o;})));"
        )
        out = subprocess.run(["node", "-e", script, str(HERE / "preview" / "fair-launch.js"), str(HERE / "fixtures.json")],
                             capture_output=True, text=True, check=True)
        for case, got in zip(FIXTURES, json.loads(out.stdout)):
            want = reference.allocate(case)
            with self.subTest(case=case["id"]):
                self.assertEqual(got["status"], want["status"])
                self.assertEqual(got["reason"], want["reason"])
                if want["status"] == "accepted":
                    self.assertEqual(got["mode"], want["mode"])
                    self.assertEqual([int(x) for x in got["allocations"]], want["allocations"])
                    self.assertEqual(int(got["unallocated"]), want["unallocated"])
                    self.assertEqual(int(got["fee"]), want["fee"])

    def test_check_output_is_deterministic_and_portable(self):
        runs = []
        for _ in range(2):
            out = subprocess.run([sys.executable, str(HERE / "check.py"), "--stdout"], cwd=ROOT,
                                 capture_output=True, text=True, check=True)
            runs.append(out.stdout)
        self.assertEqual(runs[0], runs[1])
        for text in runs:
            for bad in ("/" + "workspace", "/" + "tmp", "/" + "home/"):
                self.assertNotIn(bad, text)
            self.assertNotIn(str(ROOT), text)

    def test_no_absolute_machine_paths_or_live_identifiers(self):
        files = [p for p in HERE.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
        base58 = re.compile(r"\b[1-9A-HJ-NP-Za-km-z]{32,44}\b")
        for path in files:
            text = path.read_text(encoding="utf-8")
            with self.subTest(file=path.name):
                self.assertNotIn("/" + "workspace", text)
                self.assertNotIn("/" + "tmp/", text)
                if path.suffix in (".js", ".html"):
                    self.assertIsNone(base58.search(text), "possible address-like string in preview")

    def test_rules_program_has_no_transfers(self):
        text = (HERE / "fair_launch_rules.crust").read_text(encoding="utf-8")
        code = "\n".join(line for line in text.splitlines() if not line.strip().startswith("//"))
        for word in ["send", "token", "signer", "transfer"]:
            self.assertNotIn(word, code)


if __name__ == "__main__":
    unittest.main()
