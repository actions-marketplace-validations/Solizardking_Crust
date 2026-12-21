"""Regression tests for the audit-readiness hardening."""
import os
from pathlib import Path
import unittest
from unittest import mock

from crustcli import solana_ops

ROOT = Path(__file__).resolve().parent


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


if __name__ == "__main__":
    unittest.main()
