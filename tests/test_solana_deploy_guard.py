"""A custom RPC must match the requested network, and secrets must stay out of errors."""
from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock

from crustcli import solana_ops as ops

ROOT = Path(__file__).resolve().parents[1]
URL = "https://rpc.example/?api-key=TOPSECRET"
ELF = {"valid_sbpf": True, "machine": "sBPF"}
WORDS = " ".join(["apple"] * 12)


class DeployGuard(unittest.TestCase):
    def deploy(self, genesis, run):
        with mock.patch.object(ops, "inspect_elf", return_value=ELF), \
             mock.patch.object(ops, "rpc_call", return_value=genesis), \
             mock.patch.object(ops, "_find_solana_cli", return_value="solana"), \
             mock.patch.object(ops.subprocess, "run", run):
            return ops.deploy_program(b"", "devnet", keypair=[1] * 64, rpc_url_override=URL)

    def test_wrong_network_never_reaches_the_cli(self):
        run = mock.Mock()
        with self.assertRaisesRegex(ValueError, "not devnet"):
            self.deploy(ops.GENESIS["mainnet-beta"], run)
        run.assert_not_called()

    def test_failure_hides_the_key_and_the_seed_phrase(self):
        failed = subprocess.CompletedProcess([], 1, "", f"seed:\n{WORDS}\nerror for {URL} key TOPSECRET")
        with self.assertRaises(RuntimeError) as caught:
            self.deploy(ops.GENESIS["devnet"], mock.Mock(return_value=failed))
        self.assertNotIn("TOPSECRET", str(caught.exception))
        self.assertNotIn(WORDS, str(caught.exception))

    def test_success_reports_the_program_without_the_key(self):
        ok = subprocess.CompletedProcess([], 0, '{"programId":"abc","signature":"def"}', "")
        result = self.deploy(ops.GENESIS["devnet"], mock.Mock(return_value=ok))
        self.assertEqual(result["program_id"], "abc")
        self.assertNotIn("TOPSECRET", str(result))

    def test_a_key_never_leaves_this_machine_when_the_cli_is_missing(self):
        with mock.patch.dict(ops.os.environ, {"E2B_API_KEY": "set"}), \
             mock.patch.dict(sys.modules, {"e2b": None}), \
             mock.patch.object(ops, "inspect_elf", return_value=ELF), \
             mock.patch.object(ops, "_find_solana_cli", return_value=None), \
             mock.patch.object(ops, "rpc_call", side_effect=AssertionError("network used")):
            result = ops.deploy_program(b"", "devnet", keypair=[1] * 64)
        self.assertEqual(result["status"], "cli_ready")
        self.assertNotIn("1, 1", str(result))
        self.assertNotRegex((ROOT / "e2b_runtime/controller.py").read_text(encoding="utf-8"), "payer.json|keypair")


if __name__ == "__main__":
    unittest.main()
