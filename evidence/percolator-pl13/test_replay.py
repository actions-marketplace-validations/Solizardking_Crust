"""Exercise the CLI against private copies of the synthetic fixtures."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent


class ReplayTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name in ("upstream.txt", "fork.txt", "model.txt", "manifest.json"):
            shutil.copyfile(HERE / name, self.root / name)
        self.path = self.root / "manifest.json"
        self.data = json.loads(self.path.read_text(encoding="utf-8"))

    def invoke(self, code=0):
        proc = subprocess.run([sys.executable, "-I", "-B", str(HERE / "replay.py"), str(self.path)],
                              cwd=self.root, capture_output=True, text=True)
        self.assertEqual(proc.returncode, code, proc.stderr)
        if code == 2:
            self.assertEqual(proc.stdout, "")
            self.assertIn("invalid manifest", proc.stderr)
            return
        return json.loads(proc.stdout)

    def test_identical_bytes_keep_separate_results_in_both_orders(self):
        expected = json.loads((HERE / "expected.json").read_text(encoding="utf-8"))
        for _ in range(2):
            report = self.invoke()
            self.assertEqual(report, expected)
            self.assertEqual(report["proof_validity"], "not_evaluated")
            a, b = (report["runs"][key] for key in ("upstream", "fork"))
            self.assertEqual(a["observed_files"]["upstream.txt"], b["observed_files"]["fork.txt"])
            self.assertEqual(a["reported_checks"]["promise"]["status"], "passed")
            self.assertEqual(b["reported_checks"]["promise"]["status"], "skipped")
            self.assertEqual(a["reported_checks"]["compiler-certificate"]["status"], "failed")
            self.data["runs"].reverse()
            self.path.write_text(json.dumps(self.data), encoding="utf-8")

    def test_same_length_edit_affects_only_one_run(self):
        target = self.root / "fork.txt"
        target.write_bytes(target.read_bytes().replace(b"12", b"13"))
        runs = self.invoke(1)["runs"]
        self.assertTrue(runs["upstream"]["files_match"])
        self.assertFalse(runs["fork"]["files_match"])
        result = runs["fork"]["observed_files"]["fork.txt"]
        self.assertTrue(result["size_match"])
        self.assertFalse(result["digest_match"])
        self.assertEqual(runs["fork"]["reported_checks"], self.data["runs"][1]["checks"])

    def test_wrong_declared_size_alone(self):
        self.data["runs"][0]["artifacts"][0]["bytes"] += 1
        self.path.write_text(json.dumps(self.data), encoding="utf-8")
        result = self.invoke(1)["runs"]["upstream"]["observed_files"]["upstream.txt"]
        self.assertFalse(result["size_match"])
        self.assertTrue(result["digest_match"])

    def test_missing_file(self):
        (self.root / "model.txt").unlink()
        self.assertIn("error", self.invoke(1)["runs"]["upstream"]["observed_files"]["model.txt"])

    def test_symlink_even_to_identical_bytes(self):
        path = self.root / "fork.txt"
        path.unlink()
        try:
            path.symlink_to(self.root / "upstream.txt")
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        self.assertFalse(self.invoke(1)["runs"]["fork"]["files_match"])

    def test_duplicate_json_key(self):
        self.path.write_text('{"fixture": false, ' + json.dumps(self.data)[1:], encoding="utf-8")
        self.invoke(2)

    def test_malformed_manifests(self):
        run = self.data["runs"][0]
        artifact = run["artifacts"][0]
        for obj, key, value in [
            (self.data, "runs", []), (run, "id", "fork"), (run, "revision", "26b0e06d"),
            (run, "toolchain", {"CPython": "latest"}), (run, "artifacts", [artifact, artifact]),
            (artifact, "file", "../fork.txt"), (artifact, "file", "/tmp/model.txt"),
            (artifact, "bytes", True), (artifact, "sha256", "0" * 63),
            (run["checks"]["compiler-certificate"], "reason", " "),
            (run["checks"]["promise"], "status", "unknown"),
            (self.data["runs"][1]["checks"]["promise"], "reason", ""),
        ]:
            with self.subTest(key=key, value=value):
                saved, obj[key] = obj[key], value
                self.path.write_text(json.dumps(self.data), encoding="utf-8")
                obj[key] = saved
                self.invoke(2)


if __name__ == "__main__":
    unittest.main()
