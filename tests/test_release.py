"""The release: one version, one way to install it, a repeatable archive, and checks that can fail."""
import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import acceptance, make_release

ROOT = Path(__file__).resolve().parents[1]
HAS_GIT = (ROOT / ".git").exists()


def crust(*args, **more):
    return subprocess.run([sys.executable, str(ROOT / "crust"), *map(str, args)], capture_output=True, text=True, **more)


class AcceptanceTest(unittest.TestCase):
    def report(self, checks, *args):
        with patch.object(acceptance, "CHECKS", checks), contextlib.redirect_stdout(io.StringIO()) as out:
            return acceptance.main(list(args)), out.getvalue()

    def test_a_check_that_did_not_run_is_never_a_pass(self):
        def missing():
            raise acceptance.NotRun("no solver")
        code, out = self.report({"proof": missing})
        self.assertEqual(code, 0)
        self.assertIn("NOT RUN  proof", out)
        self.assertIn("0 passed, 0 failed, 1 not run", out)
        self.assertEqual(self.report({"proof": missing}, "--strict")[0], 1)

    def test_one_failure_fails_the_run_and_hides_nothing(self):
        code, out = self.report({"bad": lambda: acceptance.need(False, "broken"), "good": lambda: "fine"}, "--strict")
        self.assertEqual(code, 1)
        self.assertIn("FAIL     bad", out)
        self.assertIn("PASS     good", out)

    def test_the_checklist_names_every_check(self):
        listed = (ROOT / "RELEASE-CHECKLIST.md").read_text(encoding="utf-8")
        for name in acceptance.CHECKS:
            self.assertIn(f"| `{name}` |", listed)

    @unittest.skipUnless(HAS_GIT, "needs a git checkout")
    def test_the_quick_checks_pass(self):
        for name in ("version", "pins", "installer", "contributors"):
            with self.subTest(name):
                try:
                    acceptance.CHECKS[name]()
                except acceptance.NotRun as why:  # the installer check needs a POSIX shell
                    if name != "installer" or os.name != "nt":
                        raise
                    self.skipTest(str(why))

    @unittest.skipUnless(HAS_GIT, "needs a git checkout")
    def test_an_old_contributor_rule_or_a_loose_pin_is_caught(self):
        real = acceptance.text
        for name, path, extra in (
                ("contributors", "CONTRIBUTING.md", "\nPlease request written\nauthorization first.\n"),
                ("contributors", "docs/INDEX.md", "\nCrust is under a proprietary license.\n"),
                ("pins", "README.md", "\npython3 -m pip install z3-solver\n"),
                ("pins", "README.md", "\npython3 -m pip install solders==0.29.0 z3-solver==4.0.0\n"),
                ("version", "install.sh", None)):
            def changed(p, path=path, extra=extra):
                found = real(p)
                if p != path:
                    return found
                return found + extra if extra else found.replace('\nRELEASE=""', '\nRELEASE="v0.1.0"')
            with self.subTest(name, path=path), patch.object(acceptance, "text", changed), self.assertRaises(AssertionError):
                acceptance.CHECKS[name]()


class ArchiveTest(unittest.TestCase):
    @unittest.skipUnless(HAS_GIT, "needs a git checkout")
    def test_the_archive_is_repeatable_and_its_manifest_is_right(self):
        try:
            name, data, manifest = make_release.build("HEAD")
        except (subprocess.CalledProcessError, AttributeError):
            self.skipTest("this commit has no compiler/version.py")
        self.assertEqual(data, make_release.build("HEAD")[1])
        self.assertEqual(manifest["archive"]["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(len(manifest["commit"]), 40)
        import tarfile
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            names = tar.getnames()
        folder = name.removesuffix(".tar.gz")
        self.assertTrue(all(n == folder or n.startswith(folder + "/") for n in names))
        self.assertTrue({f"{folder}/{f}" for f in ("crust", "LICENSE", "LICENSING.md", "install.sh")} <= set(names))


@unittest.skipIf(os.name == "nt", "needs a POSIX shell")
class InstallerTest(unittest.TestCase):
    def chosen(self, release="", commit="", env=None):
        """What the installer would download, without downloading it."""
        script = (ROOT / "install.sh").read_text(encoding="utf-8")
        body = script.replace('RELEASE=""', f'RELEASE="{release}"').replace('RELEASE_COMMIT=""', f'RELEASE_COMMIT="{commit}"')
        body = body.rsplit('main "$@"', 1)[0] + 'REF=${CRUST_REF:-}; VERSION=${CRUST_VERSION:-}; choose_ref; echo "$LABEL|$REF|$NOTE"\n'
        done = subprocess.run(["sh", "-c", body], capture_output=True, text=True, env={"PATH": os.environ["PATH"], **(env or {})})
        return done.stdout.strip() if done.returncode == 0 else done.stderr

    def test_a_release_is_held_to_its_commit(self):
        sha = "ab" * 20
        self.assertEqual(self.chosen("v0.1.0", sha), f"v0.1.0|{sha}|")
        self.assertEqual(self.chosen("v0.1.0", sha, {"CRUST_VERSION": "0.1.0"}), f"v0.1.0|{sha}|")
        self.assertEqual(self.chosen("v0.1.0", sha, {"CRUST_VERSION": "v0.0.9"}), "v0.0.9|refs/tags/v0.0.9|")
        self.assertEqual(self.chosen("v0.1.0", sha, {"CRUST_REF": "main"}), "main|main|")

    def test_without_a_release_it_says_so(self):
        self.assertIn("main|main|There is no numbered release yet", self.chosen())
        self.assertIn("not both", self.chosen(env={"CRUST_REF": "main", "CRUST_VERSION": "0.1.0"}))
        for bad in ("latest", "1..0", ".1", "1.", "0.1;id"):
            self.assertIn("takes a number", self.chosen(env={"CRUST_VERSION": bad}))


class CommandTest(unittest.TestCase):
    def test_crust_python_passes_options_and_the_exit_code_through(self):
        done = crust("python", "-c", "import crust_sdk, sys; print(crust_sdk.__version__, sys.argv[1:]); sys.exit(7)", "--json", "-x")
        self.assertEqual((done.returncode, done.stdout.strip()), (7, "0.1.0 ['--json', '-x']"), done.stderr)
        self.assertIn("crust_sdk", crust("--help").stdout)

    def test_a_receipt_from_the_command_line(self):
        try:
            import z3  # noqa: F401
        except ImportError:
            self.skipTest("needs z3-solver")
        source = ROOT / "examples/programs/agent_budget.crust"
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(crust("program", source, "--out-dir", folder).returncode, 0)
            path = Path(folder) / "agent_budget.proof.json"
            good = crust("program", source, "--receipt", path)
            self.assertEqual((good.returncode, good.stdout.split(":")[0]), (0, "MATCHES"))
            receipt = json.loads(path.read_text())
            path.write_text(json.dumps({**receipt, "elf_sha256": "0" * 64}))
            bad = crust("program", source, "--receipt", path, "--json")
            self.assertEqual((bad.returncode, json.loads(bad.stdout)["matches"]), (1, False))
            self.assertEqual(crust("program", source, "--receipt", path, "--network", "devnet").returncode, 2)
            path.write_text("{")
            self.assertEqual(crust("program", source, "--receipt", path).returncode, 3)


if __name__ == "__main__":
    unittest.main()
