"""Tests for the compiled fictional LP pool program: receipts, replay and benchmark.

Run from the repository root with a Python that has the pinned Z3 and Solders 0.29.0:
    python3 research/liquidity-pools/program/test_program.py

The saved JSON files are checked without rebuilding. The full rebuild, proof and
replay determinism check runs check_program.py --check.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
LP = HERE.parent
ROOT = LP.parents[1]


def load(name: str) -> dict:
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class SavedReceipts(unittest.TestCase):
    def test_default_receipt_proved_and_bound_to_source(self):
        r = load("fictional_lp_pool.proof.json")
        self.assertEqual(r["status"], "proved")
        self.assertEqual(r["source_sha256"], sha256(HERE / "fictional_lp_pool.crust"))
        self.assertTrue(all(rule["status"] == "proved" for rule in r["rules"]))
        self.assertEqual(len(r["rules"]), 74)
        self.assertNotIn("seconds", r)

    def test_optimized_receipt_proved_and_bound_to_source(self):
        r = load("fictional_lp_pool.optimized.proof.json")
        self.assertEqual(r["status"], "proved")
        self.assertEqual(r["source_sha256"], sha256(HERE / "fictional_lp_pool.crust"))
        self.assertEqual(len(r["rules"]), 74)
        self.assertNotIn("seconds", r)

    def test_idl_matches_provenance(self):
        p = load("proof_results.json")
        for b in p["builds"].values():
            self.assertEqual(b["idl_sha256"], sha256(HERE / "fictional_lp_pool.idl.json"))

    def test_proof_results_all_passed(self):
        p = load("proof_results.json")
        self.assertTrue(p["all_passed"])
        self.assertEqual(p["provenance"]["program_source_sha256"], sha256(HERE / "fictional_lp_pool.crust"))
        self.assertTrue(p["negative_controls"]["edited_source_rejected"])
        self.assertTrue(p["negative_controls"]["zeroed_elf_sha256_receipt_rejected"])
        self.assertFalse(p["program_features"]["send_or_close_in_source"])
        self.assertFalse(p["program_features"]["token_accounts_in_source"])

    def test_source_has_no_send_close_or_token_accounts(self):
        code = "\n".join(line for line in (HERE / "fictional_lp_pool.crust").read_text(encoding="utf-8").splitlines()
                         if not line.strip().startswith("//"))
        self.assertIsNone(re.search(r"\bsend\b|\bclose\b|\btokens\b", code))


class ReplayAndBenchmark(unittest.TestCase):
    def test_replay_matches_reference(self):
        r = load("replay_results.json")
        s = r["summary"]
        self.assertTrue(s["all_passed"])
        self.assertEqual(s["cases_passed"], s["cases"])
        self.assertEqual(s["mismatches"], 0)
        self.assertEqual(s["rejected_state_changed"], 0)
        self.assertTrue(s["lifecycle_passed"])
        self.assertEqual(r["provenance"]["elf_sha256"], load("fictional_lp_pool.proof.json")["elf_sha256"])
        self.assertEqual(r["provenance"]["fixtures_sha256"], sha256(LP / "fixtures.json"))

    def test_known_difference_is_exactly_one_case(self):
        r = load("replay_results.json")
        known = [c["id"] for c in r["cases"] if c["known_difference"]]
        self.assertEqual(known, ["deposit-position-sum-mismatch"])
        self.assertEqual(r["summary"]["known_difference_cases_confirmed"], 1)

    def test_benchmark_matches_receipts(self):
        b = load("benchmark.json")
        self.assertEqual(b["baseline"]["elf_sha256"], load("fictional_lp_pool.proof.json")["elf_sha256"])
        self.assertEqual(b["candidate"]["elf_sha256"], load("fictional_lp_pool.optimized.proof.json")["elf_sha256"])
        self.assertEqual(b["elf_bytes_delta"], b["candidate"]["elf_bytes"] - b["baseline"]["elf_bytes"])
        for op, stats in b["baseline"]["accepted_fixture_calls"].items():
            self.assertLessEqual(stats["min"], stats["median"])
            self.assertLessEqual(stats["median"], stats["max"])

    def test_committed_outputs_have_no_absolute_paths_or_timings(self):
        for name in ("proof_results.json", "benchmark.json", "replay_results.json",
                     "fictional_lp_pool.proof.json", "fictional_lp_pool.optimized.proof.json"):
            text = (HERE / name).read_text(encoding="utf-8")
            for needle in ("/workspace", "/tmp/", "/home/", '"seconds"'):
                self.assertNotIn(needle, text, name)


class FullRebuild(unittest.TestCase):
    def test_check_program_reproduces_saved_outputs(self):
        try:
            import z3  # noqa: F401
            import solders  # noqa: F401
        except ImportError:
            self.skipTest("needs the pinned Z3 and Solders")
        proc = subprocess.run([sys.executable, str(HERE / "check_program.py"), "--check"],
                              cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
