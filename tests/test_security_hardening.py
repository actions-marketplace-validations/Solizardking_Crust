"""Regression tests for the audit-readiness hardening."""
import os
import re
from pathlib import Path
import unittest
from unittest import mock

from crustcli import solana_ops

ROOT = Path(__file__).resolve().parents[1]


class HostedRpcUrlTests(unittest.TestCase):
    def test_local_mode_keeps_localhost_validators(self):
        with mock.patch.dict(os.environ, {"CRUST_STUDIO_PUBLIC": ""}):
            self.assertEqual(solana_ops._valid_rpc_url("http://127.0.0.1:8899"), "http://127.0.0.1:8899")
            self.assertEqual(solana_ops._valid_rpc_url("https://api.devnet.solana.com"),
                             "https://api.devnet.solana.com")

    def test_hosted_mode_refuses_internal_targets(self):
        internal = [
            "http://127.0.0.1:8899", "http://localhost:8899", "https://localhost",
            "https://127.0.0.1", "https://10.0.0.5", "https://192.168.1.1", "https://172.16.0.1",
            "https://169.254.169.254/latest/meta-data", "https://[::1]:8899", "https://[fd00::1]",
            "https://0.0.0.0", "https://metadata.google.internal", "https://user:pw@example.com",
        ]
        with mock.patch.dict(os.environ, {"CRUST_STUDIO_PUBLIC": "1"}):
            for url in internal:
                with self.subTest(url=url), self.assertRaises(ValueError):
                    solana_ops._valid_rpc_url(url)
            self.assertEqual(solana_ops._valid_rpc_url("https://api.devnet.solana.com"),
                             "https://api.devnet.solana.com")
            with self.assertRaises(ValueError):
                solana_ops._valid_rpc_url("http://api.devnet.solana.com")


class WorkflowHardeningTests(unittest.TestCase):
    def test_actions_are_pinned_to_commits(self):
        for wf in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
            for line in wf.read_text().splitlines():
                ref = line.strip().removeprefix("- ").removeprefix("uses:").strip()
                if line.strip().startswith(("uses:", "- uses:")) and not ref.startswith("./"):
                    sha = ref.split("@", 1)[1].split()[0]
                    with self.subTest(workflow=wf.name, ref=ref):
                        self.assertRegex(sha, r"^[0-9a-f]{40}$")

    def test_deploy_inputs_never_reach_script_text(self):
        text = (ROOT / ".github" / "workflows" / "solana-deploy.yml").read_text()
        for block in text.split("run: |")[1:]:
            script = block.split("\n      - ")[0]
            with self.subTest(script=script[:60]):
                self.assertNotIn("${{", script)

    def test_deploy_secrets_stay_out_of_the_build_job(self):
        text = (ROOT / ".github/workflows/solana-deploy.yml").read_text()
        build, deploy = text.split("\n  deploy:\n")
        self.assertNotIn("{{ secrets", build)
        self.assertIn("environment: solana-${{ inputs.cluster }}", deploy)
        self.assertIn("vars.MAINNET_DEPLOY_ENABLED", deploy)
        self.assertLess(deploy.index("Refuse mainnet"), deploy.index("secrets."))
        self.assertLess(deploy.index("sha256sum -c"), deploy.index("secrets."))


class GeneratedWorkflowTests(unittest.TestCase):
    """The workflows Crust writes into other people's repositories."""

    def files(self, target="sbpf-token", cluster="devnet", name="My Token"):
        from crustcli.github_ops import scaffold_repo_files
        return scaffold_repo_files(name, "module x;", target, "solana", cluster)

    def test_everything_is_pinned(self):
        for target in ("sbpf-token", "sbpf-lifecycle", "omni", "chain:solana"):
            for path, text in self.files(target).items():
                if not path.startswith(".github/"):
                    continue
                for used in re.findall(r"uses: (\S+)", text):
                    self.assertRegex(used, r"@[0-9a-f]{40}$", path)
                self.assertNotRegex(text, r"@[A-Z]+@|curl|git clone|/tmp/deployer|ubuntu-latest|: write")

    def test_the_key_stays_with_the_deploy_job(self):
        text = self.files()[".github/workflows/solana-deploy.yml"]
        build, deploy = text.split("\n  deploy:\n")
        self.assertNotIn("{{ secrets", build)
        self.assertIn("environment: solana-${{ inputs.cluster }}", deploy)
        self.assertLess(deploy.index("Refuse mainnet"), deploy.index("secrets."))
        self.assertLess(deploy.index("sha256sum -c"), deploy.index("secrets."))
        # The project's own code is never checked out next to the key.
        self.assertEqual(deploy.count("actions/checkout@"), deploy.count("repository: Solizardking/Crust"))
        # The same deploy step as Crust's own workflow, apart from Crust's extra RPC provider and a comment.
        ours = (ROOT / ".github/workflows/solana-deploy.yml").read_text()
        step = lambda t: [line for line in t[t.index("          set -eu\n"):t.index("- name: Upload the deploy")].splitlines()
                          if "#" not in line]
        self.assertEqual(step(text), step(ours))

    def test_programs_the_pinned_crust_cannot_build_are_refused(self):
        from crustcli.github_ops import PROGRAM_NOT_READY, scaffold_repo_files
        for path in sorted((ROOT / "examples/programs").glob("*.crust")):
            for target in ("sbpf-program", "sbpf-token"):
                with self.subTest(path.name, target=target), self.assertRaisesRegex(ValueError, re.escape(PROGRAM_NOT_READY)):
                    scaffold_repo_files("x", path.read_text(encoding="utf-8"), target)
        for path in sorted((ROOT / "stdlib").glob("*.crust")):
            with self.subTest(path.name):
                self.assertTrue(scaffold_repo_files("x", path.read_text(encoding="utf-8")))

    def test_input_cannot_reach_the_script(self):
        for change in ({"target": "sbpf-token; curl x"}, {"target": "omni\n  x: y"}, {"cluster": "devnet\n"}, {"cluster": "x"}):
            with self.subTest(change), self.assertRaises(ValueError):
                self.files(**change)


class PinnedDownloadTests(unittest.TestCase):
    def test_image_is_pinned_and_unprivileged(self):
        text = (ROOT / "Dockerfile").read_text()
        for line in text.splitlines():
            if line.startswith("FROM "):
                self.assertRegex(line, r"@sha256:[0-9a-f]{64}( AS \w+)?$")
        self.assertIn("\nUSER 10001:10001\n", text)
        self.assertIn("--require-hashes", text)
        self.assertNotRegex(text, r"curl[^\n]*\|")
        self.assertIn(".git", (ROOT / ".dockerignore").read_text().split())

    def test_lock_files_match_their_inputs(self):
        lock = (ROOT / "e2b_runtime/requirements.lock").read_text()
        for line in (ROOT / "e2b_runtime/requirements.txt").read_text().split():
            self.assertRegex(line, r"^[a-z0-9-]+==[0-9.]+$")
            self.assertIn(line + " ", lock)
        for name in ("e2b_runtime/requirements.lock", "native/requirements-install.lock"):
            text = (ROOT / name).read_text()
            for entry in text.replace("\\\n", " ").strip().splitlines():
                self.assertIn("--hash=sha256:", entry, name)

    def test_installer_checks_what_it_runs(self):
        text = (ROOT / "install.sh").read_text()
        self.assertEqual(text, (ROOT / "site/install.sh").read_text())
        self.assertNotIn("elan-init.sh", text)
        self.assertEqual(len(set(re.findall(r"want=([0-9a-f]{64})", text))), 4)
        self.assertLess(text.index("It was not run."), text.index('"$WORK/elan-init" -y'))
        self.assertIn("--require-hashes", text)
        for line in text.splitlines():
            if "curl " in line and not line.startswith("#") and "crust.trade" not in line and "die " not in line:
                self.assertIn("--proto '=https'", line)

    def test_solana_download_is_the_same_everywhere(self):
        from scripts.fetch_solana import SHA256, VERSION
        self.assertEqual(VERSION, "4.3.2")
        self.assertRegex(SHA256, r"^[0-9a-f]{64}$")


if __name__ == "__main__":
    unittest.main()
