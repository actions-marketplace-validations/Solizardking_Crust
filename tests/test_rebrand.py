"""Regression checks for the intentional Crust artifact identity boundary."""
from pathlib import Path
import json
import unittest

from compiler.ir import lower_module
from compiler.parser import parse_source
from compiler.typecheck import check_module
from conformance.verify_receipt import verify
from core import Target
from preview_targets import preview
from studio.service import proof_artifact, examples, policy_fixture


class RebrandTests(unittest.TestCase):
    def setUp(self):
        self.source = (Path(__file__).resolve().parents[1] / "unlock.crust").read_text()

    def test_native_format_and_named_artifacts(self):
        self.assertEqual(examples()["policy"], self.source)
        module = parse_source(self.source)
        self.assertEqual(lower_module(module, check_module(module))["schema"], "crust/ir/v1")
        proof = proof_artifact(self.source)
        self.assertIn("Crust.Interop.selectable", proof["lean_source"])
        self.assertEqual(proof["status"], "generated_not_checked")
        receipt = preview(Target.EDGE, self.source)["first"]
        self.assertEqual(receipt["schema"], "crust/verification-receipt/v1")

    def test_previous_artifact_identity_is_not_silently_accepted(self):
        bundle = policy_fixture(self.source, "solana.edgenet", "exact")
        step = json.loads(bundle["receipt_text"])["steps"][0]
        self.assertEqual(verify(step["inputs"], step["receipt"])[0], 0)
        old_receipt = dict(step["receipt"], schema="dionysus/verification-receipt/v1")
        self.assertNotEqual(verify(step["inputs"], old_receipt)[0], 0)
        old_inputs = dict(step["inputs"], schema="dionysus/conformance-inputs/v1")
        self.assertNotEqual(verify(old_inputs, step["receipt"])[0], 0)


if __name__ == "__main__":
    unittest.main()
