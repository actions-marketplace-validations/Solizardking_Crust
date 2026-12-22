import io
import json
import unittest
from unittest.mock import patch
from shield_edgenet import ENDPOINT, GENESIS, check_edgenet, run_demo, signing_bytes, verify_detached

class EdgeProbeTests(unittest.TestCase):
    def probe(self, body):
        with patch("shield_edgenet.build_opener") as opener:
            opener.return_value.open.return_value = io.BytesIO(body)
            result = check_edgenet()
            args, kwargs = opener.return_value.open.call_args
            self.assertEqual(args[0].full_url, ENDPOINT)
            self.assertEqual(json.loads(args[0].data)["method"], "getGenesisHash")
            self.assertEqual(kwargs["timeout"], 8)
            return result

    def test_genesis(self):
        self.assertTrue(self.probe(json.dumps(
            dict(jsonrpc="2.0", id=1, result=GENESIS)).encode())["genesis_matches"])

    def test_bad_rpc_responses(self):
        for body in [b"junk", b" " * 8193, b"[]",
                     b'{"jsonrpc":"2.0","id":1,"result":"wrong"}',
                     json.dumps(dict(jsonrpc="2.0", id=True, result=GENESIS)).encode(),
                     json.dumps(dict(jsonrpc="2.0", id=1, result=GENESIS, error={})).encode()]:
            with self.subTest(body=body[:100]), self.assertRaises(ValueError):
                self.probe(body)

    def test_intent_bounds(self):
        for value in (b"", b"x" * 4097, "string"):
            with self.assertRaises(ValueError):
                signing_bytes(value)

class PQTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA44PrivateKey
        except ImportError as error:
            raise unittest.SkipTest("optional PQ dependency unavailable") from error
        cls.key = MLDSA44PrivateKey.generate()
        cls.pub = cls.key.public_key().public_bytes_raw()

    def test_detached_demo(self):
        self.assertTrue(run_demo()["valid_intent_verified"])
        self.assertTrue(run_demo()["changed_intent_rejected"])

    def test_corrupt_and_wrong_domain(self):
        msg=b"request"
        sig=self.key.sign(signing_bytes(msg))
        self.assertTrue(verify_detached(self.pub,msg,sig))
        self.assertFalse(verify_detached(self.pub,msg,sig[:-1]))
        self.assertFalse(verify_detached(self.pub,msg,bytes([sig[0]^1])+sig[1:]))
        self.assertFalse(verify_detached(self.pub,msg,self.key.sign(msg)))
        self.assertFalse(verify_detached(self.pub[:-1],msg,sig))
