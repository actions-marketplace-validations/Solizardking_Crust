"""Conformance suite: fixtures, offline receipt verification, CLI.

Run from the repository root:

    python3 -m unittest discover -s conformance/tests -p "check_*.py" -v

(The ``check_*.py`` pattern keeps this suite separate from the existing
test modules under tests/, which ``python3 -m unittest`` discovers.)
"""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from core import State, Target, evaluate, recheck
from conformance.cases import build_cases, canonical_bytes
from conformance.inputs import parse_inputs
from conformance.verify_receipt import verify

FIXTURE_DIR = ROOT / "conformance" / "fixtures"
CASES = build_cases()
BY_ID = {c["case_id"]: c for c in CASES}


def _run_case(case):
    policy, target, quote, evidence, state, mode = parse_inputs(case["inputs"])
    return policy, target, quote, evidence, state, mode


class FixtureTests(unittest.TestCase):
    def test_fixture_files_match_generation(self):
        on_disk = sorted(p.name for p in FIXTURE_DIR.glob("*.json"))
        self.assertEqual(on_disk, sorted(f"{c['case_id']}.json" for c in CASES))
        for case in CASES:
            text = (FIXTURE_DIR / f"{case['case_id']}.json").read_text()
            self.assertEqual(json.loads(text), case, case["case_id"])

    def test_determinism_identical_bytes_and_digests(self):
        again = build_cases()
        self.assertEqual([canonical_bytes(c) for c in CASES],
                         [canonical_bytes(c) for c in again])
        for case in CASES:
            if case["expected"]["kind"] != "receipt":
                continue
            policy, target, quote, evidence, state, _ = _run_case(case)
            _, receipt = evaluate(policy, target, quote, evidence, state)
            self.assertEqual(receipt, case["expected"]["receipt"], case["case_id"])

    def test_positive_verdicts_per_target(self):
        expected = {"edge-positive": ("solana.edgenet", "accepted"),
                    "bitcoin-positive": ("bitcoin.fixture", "interface_only"),
                    "ethereum-positive": ("ethereum.fixture", "interface_only"),
                    "zcash-positive": ("zcash.fixture", "interface_only")}
        for case_id, (target_value, verdict) in expected.items():
            receipt = BY_ID[case_id]["expected"]["receipt"]
            self.assertEqual(receipt["target"], target_value)
            self.assertEqual(receipt["verdict"], verdict)
            self.assertEqual(receipt["mode"], "fixture")
            self.assertEqual(receipt["kernel_proof"], "not_attached")
            self.assertEqual(receipt["chain_anchor"], "none")

    def test_edgenet_accept_then_reject_replay(self):
        _, receipt = evaluate(*_run_case(BY_ID["edge-positive"])[:5])
        self.assertEqual(receipt["verdict"], "accepted")
        policy, target, quote, evidence, state, _ = _run_case(BY_ID["edge-replay"])
        self.assertEqual(state.used, ((Target.EDGE.value, evidence.receipt_id),))
        _, replay = evaluate(policy, target, quote, evidence, state)
        self.assertEqual(replay["verdict"], "already_consumed")
        self.assertEqual(replay["pre_state_sha256"], replay["post_state_sha256"])

    def test_negative_cases_verdicts(self):
        expected = {"edge-wrong-target": "invalid_evidence",
                    "edge-wrong-asset": "invalid_evidence",
                    "edge-wrong-amount": "quote_mismatch",
                    "edge-wrong-recipient": "quote_mismatch",
                    "edge-wrong-request": "quote_mismatch",
                    "edge-unrecognized-evidence-kind": "invalid_evidence",
                    "bitcoin-wrong-asset": "invalid_evidence",
                    "ethereum-wrong-evidence-kind": "invalid_evidence",
                    "zcash-wrong-target": "invalid_evidence"}
        for case_id, verdict in expected.items():
            receipt = BY_ID[case_id]["expected"]["receipt"]
            self.assertEqual(receipt["verdict"], verdict, case_id)
            self.assertNotEqual(receipt["verdict"], "accepted", case_id)

    def test_all_identifiers_synthetic(self):
        for case in CASES:
            ev = case["inputs"]["evidence"]
            quote = case["inputs"]["quote"]
            for value in (ev["receipt_id"], ev["request"], ev["recipient"],
                          quote["request"], quote["recipient"]):
                self.assertTrue(value.startswith("synthetic:"), (case["case_id"], value))


class RecheckTests(unittest.TestCase):
    def setUp(self):
        self.case = BY_ID["edge-positive"]
        (self.policy, self.target, self.quote,
         self.evidence, self.state, _) = _run_case(self.case)
        self.receipt = self.case["expected"]["receipt"]

    def test_tampered_quote_evidence_state_receipt_fail(self):
        from dataclasses import replace
        self.assertTrue(recheck(self.receipt, self.policy, self.target,
                                self.quote, self.evidence, self.state))
        bad_quote = replace(self.quote, recipient="synthetic:recipient:edge:other")
        self.assertFalse(recheck(self.receipt, self.policy, self.target,
                                 bad_quote, self.evidence, self.state))
        bad_evidence = replace(self.evidence, receipt_id="synthetic:receipt:edge:2")
        self.assertFalse(recheck(self.receipt, self.policy, self.target,
                                 self.quote, bad_evidence, self.state))
        bad_state = State(((Target.EDGE.value, "synthetic:receipt:edge:9"),))
        self.assertFalse(recheck(self.receipt, self.policy, self.target,
                                 self.quote, self.evidence, bad_state))
        for field, value in (("verdict", "already_consumed"),
                             ("policy_sha256", "0" * 64),
                             ("kernel_proof", "accepted")):
            tampered = dict(self.receipt, **{field: value})
            self.assertFalse(recheck(tampered, self.policy, self.target,
                                     self.quote, self.evidence, self.state), field)
            code, _ = verify(self.case["inputs"], tampered)
            self.assertEqual(code, 2, field)

    def test_same_receipt_on_another_target_fails(self):
        btc_inputs = copy.deepcopy(BY_ID["bitcoin-positive"]["inputs"])
        code, messages = verify(btc_inputs, self.receipt)
        self.assertEqual(code, 2)
        self.assertTrue(any("target" in m for m in messages))

    def test_unknown_receipt_fields_rejected(self):
        bloated = dict(self.receipt, signature="synthetic:forged")
        code, messages = verify(self.case["inputs"], bloated)
        self.assertEqual(code, 2)
        self.assertTrue(any("unknown field" in m for m in messages))
        shrunk = {k: v for k, v in self.receipt.items() if k != "verdict"}
        code, _ = verify(self.case["inputs"], shrunk)
        self.assertEqual(code, 2)

    def test_wrong_schema_mode_claim_rejected(self):
        for field, value in (("schema", "crust/verification-receipt/v2"),
                             ("mode", "live"),
                             ("claim", "crust-other-claim/v1")):
            code, _ = verify(self.case["inputs"], dict(self.receipt, **{field: value}))
            self.assertEqual(code, 2, field)

    def test_live_mode_fails_closed(self):
        live_case = BY_ID["edge-live-mode"]
        code, messages = verify(live_case["inputs"], self.receipt)
        self.assertEqual(code, 2)
        self.assertTrue(any("fail" in m or "unsupported" in m for m in messages))

    def test_ambiguous_inputs_rejected(self):
        inputs = copy.deepcopy(self.case["inputs"])
        inputs["evidence"]["amount_atoms"] = True  # bool is not an amount
        code, _ = verify(inputs, self.receipt)
        self.assertEqual(code, 3)
        inputs = copy.deepcopy(self.case["inputs"])
        inputs["surprise"] = 1
        code, _ = verify(inputs, self.receipt)
        self.assertEqual(code, 3)


class CliTests(unittest.TestCase):
    def _run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "conformance.verify_receipt", *args],
            cwd=ROOT, capture_output=True, text=True)

    def test_cli_case_match_exit_zero(self):
        for case_id in ("edge-positive", "bitcoin-positive", "edge-replay"):
            result = self._run_cli("--case", f"conformance/fixtures/{case_id}.json")
            self.assertEqual(result.returncode, 0, (case_id, result.stderr))

    def test_cli_live_case_fails_closed_exit_zero_means_expected_rejection(self):
        result = self._run_cli("--case", "conformance/fixtures/edge-live-mode.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("failed closed", result.stdout)

    def test_cli_tampered_receipt_nonzero_with_diagnostics(self):
        case = BY_ID["edge-positive"]
        receipt = dict(case["expected"]["receipt"], verdict="already_consumed")
        with tempfile.TemporaryDirectory() as tmp:
            inputs_path = Path(tmp) / "inputs.json"
            receipt_path = Path(tmp) / "receipt.json"
            inputs_path.write_text(json.dumps(case["inputs"]))
            receipt_path.write_text(json.dumps(receipt))
            result = self._run_cli("--inputs", str(inputs_path),
                                   "--receipt", str(receipt_path))
        self.assertEqual(result.returncode, 2)
        self.assertIn("verdict", result.stderr)


if __name__ == "__main__":
    unittest.main()
