import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ("solana.edgenet","bitcoin.fixture","ethereum.fixture","zcash.fixture")

class WorkflowTests(unittest.TestCase):
    def cli(self,*args):
        return subprocess.run([sys.executable,"-m","crust_client",*args], cwd=ROOT,
                              timeout=95,text=True,capture_output=True)

    def test_compile_and_fixtures(self):
        compilation = self.cli("compile","unlock.crust")
        self.assertEqual(compilation.returncode,0,compilation.stderr)
        self.assertEqual(json.loads(compilation.stdout)["schema"],"crust/ir/v1")
        for target in TARGETS:
            with self.subTest(target=target):
                result = self.cli("fixture","unlock.crust","--target",target)
                self.assertEqual(result.returncode,0,result.stderr)
                receipt=json.loads(result.stdout)["steps"][-1]["receipt"]
                self.assertEqual(receipt["verdict"],"already_consumed" if
                                 target==TARGETS[0] else "interface_only")
                self.assertEqual(receipt["kernel_proof"],"not_attached")

    def test_checker_missing_fails_closed(self):
        result=self.cli("prove","unlock.crust","--lean","/no-such-crust-checker/lean")
        self.assertNotEqual(result.returncode,0)
        self.assertEqual(result.stdout,"")
        self.assertIn("not found",result.stderr)

    def test_unsupported_policy_fails_before_checker(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)/"bad.crust"
            text=(ROOT/"unlock.crust").read_text()
            path.write_text(text.replace("pq_signature none","pq_signature pq_required"))
            result=self.cli("prove",str(path),"--lean","/no-such-crust-checker/lean")
            self.assertNotEqual(result.returncode,0)
            self.assertEqual(result.stdout,"")
            self.assertNotIn("not found",result.stderr)

    @unittest.skipUnless(os.environ.get("CRUST_TEST_LEAN"),"set CRUST_TEST_LEAN for kernel replay")
    def test_real_kernel_all_targets(self):
        for target in TARGETS:
            with self.subTest(target=target):
                result=self.cli("verify","unlock.crust","--target",target,
                                "--lean",os.environ["CRUST_TEST_LEAN"])
                self.assertEqual(result.returncode,0,result.stderr)
                bundle=json.loads(result.stdout)
                check=bundle["model_check"]
                self.assertEqual(check["status"],"kernel_checked")
                self.assertEqual(check["source_sha256"],bundle["fixture_receipt"]["source_sha256"])
                self.assertEqual(check["source_bound_to_policy_obligation"],target==TARGETS[0])
                self.assertFalse(check["deployed_bytecode_verified"])
                self.assertFalse(bundle["verified_on_chain"])
