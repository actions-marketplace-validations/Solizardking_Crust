#!/usr/bin/env python3
"""Checks for the crust-client / compiler benchmark baseline. Offline only."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
CLIENT = HERE.parent
ROOT = CLIENT.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(CLIENT))

import bench_client  # noqa: E402
import transcripts  # noqa: E402


def run(script, *args):
    proc = subprocess.run([sys.executable, str(HERE / script), *args], cwd=ROOT,
                          capture_output=True, check=False)
    if proc.returncode != 0:
        raise AssertionError(proc.stderr.decode()[-800:] + proc.stdout.decode()[-400:])
    return json.loads(proc.stdout)


class BenchTests(unittest.TestCase):
    def test_client_non_timing_outputs_are_deterministic(self):
        a = run("bench_client.py", "--repeats", "3", "--cold-repeats", "1", "--queue-messages", "16000")
        b = run("bench_client.py", "--repeats", "3", "--cold-repeats", "1", "--queue-messages", "16000")
        self.assertEqual(a["deterministic_outputs"], b["deterministic_outputs"])
        self.assertEqual(a["footprint_bytes"], b["footprint_bytes"])
        d = a["deterministic_outputs"]
        self.assertTrue(d["serialization_matches_checked_in"])
        self.assertTrue(d["wrong_pin_refused"])
        self.assertTrue(d["oversize_refused"])
        self.assertTrue(d["noncanonical_refused"])
        self.assertTrue(d["producer_mismatch_refused"])
        self.assertEqual(d["compare_matched_transitions"], 6)
        self.assertTrue(a["queue_model"]["bound_enforced"])
        self.assertTrue(a["queue_model"]["overflow_refused"])
        self.assertGreaterEqual(a["queue_model"]["refused_full"], 1)
        self.assertEqual(a["queue_model"]["pushed"], a["queue_model"]["popped"])
        self.assertTrue(d["replay_pinned_matches_receipt_steps"])
        self.assertEqual(d["prove_once_elf_sha256"], d["elf_sha256"])
        self.assertIn("prove_once", a["timing_ms"])
        self.assertIn("replay_pinned_elf", a["timing_ms"])

    def test_compiler_non_timing_outputs_are_deterministic(self):
        a = run("bench_compiler.py", "--repeats", "2")
        b = run("bench_compiler.py", "--repeats", "2")
        for name in a["fixtures"]:
            self.assertEqual(a["fixtures"][name]["deterministic_outputs"],
                             b["fixtures"][name]["deterministic_outputs"])
            self.assertTrue(a["fixtures"][name]["deterministic_outputs"]["rebuild_byte_identical"])
            self.assertTrue(a["fixtures"][name]["deterministic_outputs"]["hooked_compile_byte_identical"])
            self.assertEqual(a["fixtures"][name]["proof"]["status"], "not run")
            self.assertIn("hooked_phases_ms", a["fixtures"][name]["timing_ms"])
        self.assertEqual(
            a["fixtures"]["launchpad_round3"]["deterministic_outputs"]["elf_sha256"],
            "68620429657a35b72690c367733e3d878a7fce9237e57a2b3607c2e1ab3ea46a")
        self.assertEqual(
            a["fixtures"]["piggy_bank"]["deterministic_outputs"]["elf_sha256"],
            "8bd723dd56f475d969f7451ec06b06fdb3d383eddee01b564823468ef936e705")
        launchpad_phases = a["fixtures"]["launchpad_round3"]["timing_ms"]["hooked_phases_ms"]
        self.assertIn("tight.versions", launchpad_phases)
        self.assertIn("tight.settle", launchpad_phases)
        self.assertIn("order.run", launchpad_phases)

    def test_compiler_cu_is_deterministic(self):
        a = run("bench_compiler.py", "--repeats", "1", "--cu")
        b = run("bench_compiler.py", "--repeats", "1", "--cu")
        for name in a["fixtures"]:
            self.assertEqual(a["fixtures"][name]["cu"], b["fixtures"][name]["cu"])
            for variant in a["fixtures"][name]["cu"]:
                self.assertGreater(variant["elf_bytes"], 0)
                self.assertTrue(variant["litesvm"])
                for row in variant["litesvm"]:
                    self.assertIn("accepted", row)
                    self.assertGreater(row["compute_units"], 0)
                if name == "launchpad_round3":
                    self.assertTrue(all(row["accepted"] for row in variant["litesvm"]))

    def test_queue_model_is_ordered_and_bounded(self):
        q = bench_client.queue_model(5000, 64)
        expected = hashlib.sha256(b"".join(i.to_bytes(8, "little") for i in range(5000))).hexdigest()
        self.assertEqual(q["order_sha256"], expected)
        self.assertTrue(q["bound_enforced"])
        self.assertTrue(q["overflow_refused"])
        self.assertTrue(q["overflow_kept_order"])
        self.assertGreaterEqual(q["refused_full"], 1)
        full = __import__("collections").deque()
        for i in range(4):
            self.assertTrue(bench_client.queue_push(full, i, 4))
        self.assertFalse(bench_client.queue_push(full, 99, 4))
        self.assertEqual(list(full), [0, 1, 2, 3])

    def test_queue_model_counts_measured_loop_full_refusals(self):
        # Count every refused queue_push independently of the model's own counter.
        original = bench_client.queue_push
        refused = []

        def counting_push(queue, value, capacity):
            ok = original(queue, value, capacity)
            if not ok:
                refused.append(value)
            return ok

        bench_client.queue_push = counting_push
        try:
            q = bench_client.queue_model(5000, 64)
            measured_refusals = len(refused)
            refused.clear()
            small = bench_client.queue_model(32, 64)
            small_refusals = len(refused)
        finally:
            bench_client.queue_push = original
        # 5000 - 64 refused pushes in the measured loop + 1 overflow control.
        self.assertEqual(measured_refusals, 4937)
        self.assertEqual(q["refused_full"], measured_refusals)
        self.assertEqual(q["refused_full"], 4937)
        self.assertEqual(q["pushed"], q["popped"])
        self.assertEqual(q["popped"], 5000)
        # Workload that fits in the queue: only the separate overflow control refuses.
        self.assertEqual(small_refusals, 1)
        self.assertEqual(small["refused_full"], small_refusals)

    def test_transcript_load_negative_controls(self):
        candidate = (CLIENT / "candidate-transcript.json").read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "candidate.json"
            path.write_bytes(candidate)
            with self.assertRaises(ValueError):
                transcripts.load(path, "0" * 64, "local-crust-litesvm")
            oversized = Path(tmp) / "oversized.json"
            data = b"x" * (transcripts.MAX_BYTES + 1)
            oversized.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "size limit"):
                transcripts.load(oversized, hashlib.sha256(data).hexdigest(), "local-crust-litesvm")
            pretty = Path(tmp) / "pretty.json"
            raw = json.dumps(json.loads(candidate), indent=4, sort_keys=True).encode() + b"\n"
            pretty.write_bytes(raw)
            with self.assertRaisesRegex(ValueError, "noncanonical"):
                transcripts.load(pretty, hashlib.sha256(raw).hexdigest(), "local-crust-litesvm")
            with self.assertRaisesRegex(ValueError, "identity"):
                transcripts.load(path, bench_client.CANDIDATE_PIN, "python-integer-reference")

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
