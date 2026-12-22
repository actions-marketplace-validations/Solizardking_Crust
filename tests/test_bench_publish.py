"""The benchmarks.crust.trade feed: what a run publishes, and what the page reads."""
import json
from pathlib import Path
import re
import tempfile
import unittest

from native import bench_loop, bench_publish

ROOT = Path(__file__).resolve().parents[1]


def report(cu=90.0, wrong=0, passed=True):
    lane = {"transactions": 100, "accepted": 60, "rejected": 40, "mismatches": wrong, "cu_sum": 5400,
            "cu_mean": cu, "cu_max": 200, "per_second": 1000}
    target = {"elf_bytes": 9952, "elf_sha256": "a" * 64, "compile_ms": 1.0, "candidate": None, "search": "none"}
    return {"schema": bench_loop.SCHEMA, "kind": "report", "passed": passed, "regressions": [], "improvements": [],
            "shards": 1, "transactions": 100, "load": {"finance-full": lane},
            "targets": {"finance-full": dict(target, fixed={"cu_mean": 93.3, "cu_max": 524}), "hello": target}}


def run(number):
    return {"run_id": 1000 + number, "run_number": number, "commit": "b" * 40, "event": "push",
            "date": "2026-12-22T00:00:00Z"}


class Feed(unittest.TestCase):
    def test_runs_stay_in_order_without_repeats(self):
        history = {}
        for number in (1, 3, 2, 3):
            latest, history = bench_publish.update(history, report(), run(number))
            self.assertEqual(latest is not None, number == 1 or number == 3)
        self.assertEqual([r["run_number"] for r in history["runs"]], [1, 2, 3])

    def test_a_failed_run_is_published(self):
        latest, history = bench_publish.update({}, report(wrong=2, passed=False), run(1))
        self.assertFalse(latest["passed"])
        self.assertEqual((history["runs"][0]["passed"], history["runs"][0]["wrong_results"]), (False, 2))

    def test_command_writes_both_files_and_checks_its_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.json"
            path.write_text(json.dumps(report()))
            args = ["--report", str(path), "--out", tmp, "--run-id", "1", "--run-number", "1",
                    "--commit", "c" * 40, "--event", "schedule", "--date", "2026-12-22T00:00:00Z"]
            bench_publish.main(args)
            self.assertEqual(json.loads((Path(tmp) / "latest.json").read_text())["run"]["run_id"], 1)
            self.assertEqual(len(json.loads((Path(tmp) / "history.json").read_text())["runs"]), 1)
            for flag, bad in (("--commit", "main"), ("--date", "today"), ("--event", "pull_request")):
                broken = list(args)
                broken[broken.index(flag) + 1] = bad
                with self.assertRaises(SystemExit):
                    bench_publish.main(broken)

    def test_only_the_publish_job_can_write(self):
        text = (ROOT / ".github/workflows/benchmark-loop.yml").read_text(encoding="utf-8")
        before, publish = text.split("\n  publish:\n")
        self.assertNotIn("contents: write", before)
        self.assertIn("github.ref == 'refs/heads/main'", publish)
        self.assertEqual(re.findall(r"push -q origin (\S+)", publish), ["HEAD:refs/heads/benchmark-data"])

    def test_every_file_the_page_reads_exists(self):
        page = (ROOT / "site/bench.js").read_text(encoding="utf-8")
        paths = re.findall(r'"((?:native|ml|verify|benchmarks|docs)/[\w./-]+\.(?:json|md))"', page)
        paths += [f"native/receipts/{name}" for name in re.findall(r'R \+ "([\w-]+\.json)"', page)]
        self.assertGreater(len(paths), 12)
        for path in paths:
            self.assertTrue((ROOT / path).is_file(), path)


if __name__ == "__main__":
    unittest.main()
