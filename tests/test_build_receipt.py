import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_receipt as br  # noqa: E402

ELF = b"\x7fELF" + b"program" * 9


class Test(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name).resolve()
        self.repo = self.temp / "repo"
        self.repo.mkdir()
        (self.repo / "Cargo.lock").write_text("lock\n")
        (self.repo / ".gitignore").write_text("*.so\n")
        self.git("init", "-q")
        self.git("add", ".")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
                 "commit", "-qm", "one")
        (self.repo / "app.so").write_bytes(ELF)

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True)

    def make(self, **kw):
        receipt = br.create(self.repo, kw.pop("programs", ["app.so"]), env=kw.pop("env", {}), **kw)
        path = self.temp / "receipt.json"
        path.write_bytes(br.encode(receipt))
        return receipt, path

    def failures(self, path, **kw):
        return [text for ok, text in br.verify(path, self.repo, **kw) if not ok]

    def test_round_trip_and_digest(self):
        receipt, path = self.make(checks=["true"])
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        self.assertEqual(self.failures(path, digest=digest), [])
        self.assertEqual(self.failures(path, digest="0" * 64), ["receipt digest"])
        self.assertEqual([e["path"] for e in receipt["inputs"]], ["Cargo.lock"])
        self.assertIs(receipt["authorization"], False)
        self.assertEqual(br.encode(receipt), br.encode(self.make(checks=["true"])[0]))

    def test_finds_built_programs(self):
        with self.assertRaisesRegex(br.ReceiptError, "no program in target/deploy/.*This check failed: false.*Build first"):
            self.make(programs=[], checks=["false"])
        receipt, path = self.make(programs=[], checks=[
            "mkdir -p target/deploy && cp app.so target/deploy/b.so && cp app.so target/deploy/a.so && touch target/deploy/a.json"])
        self.assertEqual([p["path"] for p in receipt["programs"]], ["target/deploy/a.so", "target/deploy/b.so"])
        self.assertEqual(self.failures(path), [])

    def test_summary_shows_results_and_escapes_text(self):
        receipt, _ = self.make(checks=["true # <img src=x> | [a](b) `c`", "exit 3"])
        text = br.summary(receipt, "d" * 64)
        self.assertIn(receipt["programs"][0]["sha256"], text)
        self.assertIn("failed, exit code 3", text)
        self.assertIn("does not show that a program is safe", text)
        for raw in ("<img", "| [a]", "`c`"):
            self.assertNotIn(raw, text)

    def test_changed_or_missing_files_fail(self):
        _, path = self.make()
        (self.repo / "app.so").write_bytes(ELF + b"\0")  # same trimmed hash, but another file
        self.assertEqual(self.failures(path), ["program app.so"])
        (self.repo / "app.so").unlink()
        self.assertIn("missing", self.failures(path)[0])
        (self.repo / "Cargo.lock").write_text("other\n")
        self.assertIn("input Cargo.lock", self.failures(path))

    def test_other_commit_fails(self):
        _, path = self.make()
        (self.repo / "new").write_text("x")
        self.git("add", "new")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
                 "commit", "-qm", "two")
        self.assertEqual(len(self.failures(path)), 2)  # commit and tree

    def test_tracked_changes_are_recorded(self):
        receipt, path = self.make(checks=["echo changed >> Cargo.lock"])
        self.assertTrue(receipt["source"]["tracked_changes"])
        self.assertTrue(self.failures(path))

    def test_checks_run_before_hashing_and_failures_are_kept(self):
        receipt, path = self.make(checks=["printf '\\177ELFnew' > app.so", "false | true", "exit 7"])
        self.assertEqual([c["exit_code"] for c in receipt["checks"]], [0, 1, 7])
        self.assertEqual(receipt["programs"][0]["sha256"], hashlib.sha256(b"\x7fELFnew").hexdigest())
        self.assertEqual(len(self.failures(path)), 2)

    def test_verify_never_runs_commands(self):
        receipt, path = self.make()
        marker = self.temp / "ran"
        receipt["checks"] = [{"command": f"touch {marker}", "exit_code": 0}]
        path.write_bytes(br.encode(receipt))
        self.assertEqual(self.failures(path), [])
        self.assertFalse(marker.exists())

    def test_padded_dump_matches_and_other_does_not(self):
        _, path = self.make()
        dump = self.temp / "dump.so"
        dump.write_bytes(ELF + b"\0" * 500)
        self.assertEqual(self.failures(path, dump=dump), [])
        dump.write_bytes(ELF + b"x")
        self.assertEqual(len(self.failures(path, dump=dump)), 1)

    def test_bad_program_paths(self):
        (self.temp / "out.so").write_bytes(ELF)
        names = ["../out.so", str(self.repo / "app.so"), "none.so", "text.so", ""]
        try:
            (self.repo / "link.so").symlink_to(self.temp / "out.so")
            names.append("link.so")
        except OSError:  # a normal Windows account may not create links
            if os.name != "nt":
                raise
        (self.repo / "text.so").write_text("no")
        for name in names:
            with self.subTest(name), self.assertRaises(br.ReceiptError):
                br.create(self.repo, [name], env={})
        with self.assertRaises(br.ReceiptError):
            br.create(self.repo, [], env={})

    def test_edited_receipts_are_refused(self):
        good, path = self.make(checks=["true"])
        edits = [
            lambda r: r.update(authorization=True),
            lambda r: r.update(authorization=0),
            lambda r: r.update(limitations=[]),
            lambda r: r.update(extra=1),
            lambda r: r.pop("checks"),
            lambda r: r.update(programs=[]),
            lambda r: r["programs"].append(r["programs"][0]),
            lambda r: r["programs"][0].update(sha256="A" * 64),
            lambda r: r["source"].update(commit="HEAD"),
            lambda r: r["checks"][0].update(exit_code=False),
            lambda r: r["programs"][0].update(path="../../etc/passwd"),
        ]
        for i, edit in enumerate(edits):
            bad = copy.deepcopy(good)
            edit(bad)
            path.write_text(json.dumps(bad))
            with self.subTest(i), self.assertRaises(br.ReceiptError):
                br.verify(path, self.repo)
        path.write_text('{"schema": 1, "schema": 2}')
        with self.assertRaises(br.ReceiptError):
            br.verify(path, self.repo)

    def action(self, **inputs):
        out = self.temp / "output"
        out.write_text("")
        env = {**os.environ, "GITHUB_WORKSPACE": str(self.repo), "RUNNER_TEMP": str(self.temp),
               "GITHUB_OUTPUT": str(out), "CRUST_ACTION_MODE": "receipt",
               **{f"CRUST_ACTION_{k.upper()}": v for k, v in inputs.items()}}
        done = subprocess.run([sys.executable, str(ROOT / "scripts/action_check.py")], env=env, capture_output=True)
        return done.returncode, dict(line.split("=", 1) for line in out.read_text().splitlines())

    def test_action_mode(self):
        code, out = self.action(programs="app.so\n", checks="true\n\ntrue\n")
        self.assertEqual((code, out["fidelity"]), (0, "build-record-only"))
        self.assertEqual(self.failures(out["receipt"], digest=out["digest"]), [])
        code, out = self.action(programs="app.so", checks="false")
        self.assertEqual(code, 1)
        self.assertTrue(Path(out["receipt"]).is_file())
        self.assertEqual(self.action(programs="app.so", abi="counter")[0], 2)
        self.assertEqual(self.action()[0], 2)
        self.assertEqual(self.action(mode="check", programs="app.so")[0], 2)


if __name__ == "__main__":
    unittest.main()
