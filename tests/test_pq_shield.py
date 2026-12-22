"""Real ephemeral crypto and two Crust execution paths; no RPC."""
import itertools
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from compiler import interp
from tests.test_compiler import compile_py
from pq_shield import Enrollment, Intent, PQ, HYBRID, TARGETS, ROLES, signing_bytes, verify_fixture, demo


class PolicyMatrix(unittest.TestCase):
    def test_all_policy_combinations(self):
        source = (Path(__file__).resolve().parents[1] / "stdlib" / "pq.crust").read_text()
        model, compiled = interp.load_module(source), compile_py(source)
        for mode, suite, scope, pq, present, valid in itertools.product(
                ("fixture", "live", "unknown"), (PQ, HYBRID, "ed25519", "unknown"),
                (False, True), (False, True), (False, True), (False, True)):
            args = mode, suite, scope, pq, present, valid
            expected = mode == "fixture" and scope and pq and (
                (suite == PQ and not present and not valid)
                or (suite == HYBRID and present and valid))
            self.assertEqual(interp.call(model, "accepts_detached", *args), expected)
            self.assertEqual(compiled.accepts_detached(*args), expected)
        self.assertFalse(compiled.permits_live_payment("live"))
        self.assertFalse(compiled.permits_encryption("ml-kem-768"))


try:
    from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA44PrivateKey
except ImportError:
    MLDSA44PrivateKey = None


@unittest.skipUnless(MLDSA44PrivateKey, "install requirements-pq.txt")
class RealCrypto(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # CI already explicitly requires the pinned PQ provider.
        from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA44PrivateKey
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        cls.pq = MLDSA44PrivateKey.generate()
        cls.ed = Ed25519PrivateKey.generate()
        cls.other_pq = MLDSA44PrivateKey.generate()
        cls.other_ed = Ed25519PrivateKey.generate()

    def fixture(self, target="solana.edgenet", suite=HYBRID, role="spending"):
        i = Intent.from_payload(target=target, role=role, subject="fixture:owner",
                                epoch=7, suite=suite, request_id="request-1", payload=b"fixture")
        e = Enrollment(i.target, i.network, i.role, i.subject, i.epoch, i.suite,
                       self.pq.public_key().public_bytes_raw(),
                       self.ed.public_key().public_bytes_raw() if suite == HYBRID else None)
        p = self.pq.sign(signing_bytes(i))
        c = self.ed.sign(signing_bytes(i)) if suite == HYBRID else None
        return e, i, p, c

    def test_four_profiles_both_suites_all_roles(self):
        for t, s, r in itertools.product(TARGETS, (PQ, HYBRID), ROLES):
            with self.subTest(target=t, suite=s, role=r):
                self.assertTrue(verify_fixture(*self.fixture(t, s, r)))

    def test_both_required_no_downgrade(self):
        e, i, p, c = self.fixture()
        self.assertFalse(verify_fixture(e, i, p))
        self.assertFalse(verify_fixture(e, i, None, c))
        self.assertFalse(verify_fixture(e, i, b"\x00"*2420, c))
        self.assertFalse(verify_fixture(e, i, p, b"\x00"*64))
        self.assertFalse(verify_fixture(e, i, p, c[:-1]))
        self.assertFalse(verify_fixture(e, i, p + b"\x00", c))
        pq_e = replace(e, suite=PQ, classical_public_key=None)
        pq_i = replace(i, suite=PQ)
        self.assertFalse(verify_fixture(pq_e, pq_i, p))
        self.assertFalse(verify_fixture(pq_e, pq_i, p, c))
        self.assertFalse(verify_fixture(e, pq_i, p, c))

    def test_signed_context_cannot_change(self):
        e, i, p, c = self.fixture()
        for change in ({"request_id": "request-2"}, {"payload_sha256": b"\x00"*32},
                       {"role": "administration"}, {"subject": "fixture:other"},
                       {"epoch": 8}, {"target": "bitcoin.utxo", "network": "fixture:bitcoin.utxo"}):
            changed = replace(i, **change)
            self.assertFalse(verify_fixture(e, changed, p, c))
            # Even a new trusted scope cannot reuse a signature from the old scope.
            relevant = {k:v for k,v in change.items() if k not in ("request_id", "payload_sha256")}
            self.assertFalse(verify_fixture(replace(e, **relevant), changed, p, c))

    def test_untrusted_keys_rejected(self):
        e, i, p, c = self.fixture()
        self.assertFalse(verify_fixture(replace(e, pq_public_key=self.other_pq.public_key().public_bytes_raw()), i, p, c))
        self.assertFalse(verify_fixture(replace(e, classical_public_key=self.other_ed.public_key().public_bytes_raw()), i, p, c))

    def test_bad_configuration_and_provider_error(self):
        e, i, p, c = self.fixture()
        for bad in ({"epoch": True}, {"epoch": 0}, {"role": "unknown"}, {"network": "mainnet"},
                    {"suite": "ed25519"}, {"subject": "bad subject"}):
            with self.assertRaises(ValueError):
                replace(i, **bad)
        with patch("pq_shield._policy", side_effect=RuntimeError("test failure")):
            self.assertFalse(verify_fixture(e, i, p, c))
        with patch.dict(sys.modules, {"cryptography.hazmat.primitives.asymmetric.mldsa": None}):
            self.assertFalse(verify_fixture(e, i, p, c))
        self.assertFalse(verify_fixture({}, i, p, c))

    def test_demo(self):
        r = demo()
        self.assertTrue(r["detached_verified"])
        self.assertTrue(r["missing_pq_rejected"])
        self.assertTrue(r["missing_classical_rejected"])
        self.assertTrue(r["changed_request_rejected"])
        for key in ("native_transaction_verified", "settlement_authorized", "encryption_implemented", "broadcast"):
            self.assertFalse(r[key])


if __name__ == "__main__":
    unittest.main()
