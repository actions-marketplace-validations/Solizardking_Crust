#!/usr/bin/env python3
"""Checks for the crust-client / compiler benchmark baseline. Offline only."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
CLIENT = HERE.parent
ROOT = CLIENT.parents[1]
sys.path.insert(0, str(HERE))

import bench_client  # noqa: E402


def run(script, *args):
    proc = subprocess.run([sys.executable, str(HERE / script), *args], cwd=ROOT,
                          capture_output=True, check=False)
    if proc.returncode != 0:
        raise AssertionError(proc.stderr.decode()[-800:])
    return json.loads(proc.stdout)


class BenchTests(unittest.TestCase):
    def test_client_non_timing_outputs_are_deterministic(self):
        a = run("bench_client.py", "--repeats", "3", "--cold-repeats", "1", "--queue-messages", "20000")
        b = run("bench_client.py", "--repeats", "3", "--cold-repeats", "1", "--queue-messages", "20000")
        self.assertEqual(a["deterministic_outputs"], b["deterministic_outputs"])
        self.assertEqual(a["footprint_bytes"], b["footprint_bytes"])
        d = a["deterministic_outputs"]
        self.assertTrue(d["serialization_matches_checked_in"])
        self.assertTrue(d["wrong_pin_refused"])
        self.assertEqual(d["compare_matched_transitions"], 6)
        self.assertTrue(a["queue_model"]["bound_enforced"])
        self.assertEqual(a["queue_model"]["pushed"], a["queue_model"]["popped"])

    def test_compiler_non_timing_outputs_are_deterministic(self):
        a = run("bench_compiler.py", "--repeats", "2")
        b = run("bench_compiler.py", "--repeats", "2")
        for name in a["fixtures"]:
            self.assertEqual(a["fixtures"][name]["deterministic_outputs"],
                             b["fixtures"][name]["deterministic_outputs"])
            self.assertTrue(a["fixtures"][name]["deterministic_outputs"]["rebuild_byte_identical"])
            self.assertEqual(a["fixtures"][name]["proof"]["status"], "not run")
        self.assertEqual(
            a["fixtures"]["launchpad_round3"]["deterministic_outputs"]["elf_sha256"],
            "68620429657a35b72690c367733e3d878a7fce9237e57a2b3607c2e1ab3ea46a")
        self.assertEqual(
            a["fixtures"]["piggy_bank"]["deterministic_outputs"]["elf_sha256"],
            "8bd723dd56f475d969f7451ec06b06fdb3d383eddee01b564823468ef936e705")

    def test_queue_model_is_ordered_and_bounded(self):
        q = bench_client.queue_model(5000, 64)
        expected = hashlib.sha256(b"".join(i.to_bytes(8, "little") for i in range(5000))).hexdigest()
        self.assertEqual(q["order_sha256"], expected)
        self.assertTrue(q["bound_enforced"])

    def test_baseline_matches_pins_and_receipts_are_unchanged(self):
        base = json.loads((HERE / "baseline.json").read_text(encoding="utf-8"))
        pins = base["pins"]
        for rel, want in pins.items():
            got = hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()
            self.assertEqual(got, want, rel)
        receipt = json.loads((CLIENT / "receipt.json").read_text(encoding="utf-8"))
        self.assertEqual(receipt["elf_sha256"],
                         base["client"]["deterministic_outputs"]["elf_sha256"])

    def test_committed_bench_files_have_no_machine_paths(self):
        for p in sorted(HERE.iterdir()):
            if p.is_file():
                text = p.read_text(encoding="utf-8")
                for needle in ("/" + "workspace", "/" + "tmp/", "/" + "home/"):
                    self.assertNotIn(needle, text, p.name)


if __name__ == "__main__":
    unittest.main()
