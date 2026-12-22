"""Ephemeral local fixtures only; no user keys, signing service, or RPC."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from crustcli.main import main
from crustcli.pq import payload_for

try:
    from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA44PrivateKey
except ImportError:
    MLDSA44PrivateKey = None


@unittest.skipUnless(MLDSA44PrivateKey, "install requirements-pq.txt")
class PQAttestation(unittest.TestCase):
    def test_real_cli_roundtrip_and_rejections(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            artifact, pub, sig, payload = [root / f for f in ("a.so", "pub", "sig", "msg")]
            artifact.write_bytes(b"Crust test artifact")
            key = MLDSA44PrivateKey.generate()
            pub.write_bytes(key.public_key().public_bytes_raw())
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["pq", "payload", str(artifact), "--network",
                                       "solana-edgenet", "--out", str(payload)]), 0)
            sig.write_bytes(key.sign(payload.read_bytes()))
            args = ["pq", "verify", str(artifact), "--trusted-key", str(pub),
                    "--signature", str(sig), "--network"]
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(main(args + ["solana-edgenet"]), 0)
            receipt = json.loads(out.getvalue())
            self.assertTrue(receipt["signature_verified"])
            self.assertFalse(receipt["chain_verified"])
            self.assertFalse(receipt["transaction_authorized"])
            self.assertFalse(receipt["bytecode_proof_checked"])
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(args + ["offline"]), 2)
                original = artifact.read_bytes()
                artifact.write_bytes(original + b"!")
                self.assertEqual(main(args + ["solana-edgenet"]), 2)
                artifact.write_bytes(original)
                other = MLDSA44PrivateKey.generate().public_key()
                pub.write_bytes(other.public_bytes_raw())
                self.assertEqual(main(args + ["solana-edgenet"]), 2)
                pub.write_bytes(key.public_key().public_bytes_raw())
                sig.write_bytes(sig.read_bytes()[:-1])
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(main(args + ["solana-edgenet"]), 3)

    def test_domain_differs_from_detached_intent(self):
        with tempfile.TemporaryDirectory() as folder:
            artifact = Path(folder) / "fixture"
            artifact.write_bytes(b"test")
            _, payload = payload_for(artifact, "offline")
            self.assertTrue(payload.startswith(b"crust/pq/artifact-attestation/v1\x00"))
