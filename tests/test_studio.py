"""Crust Studio checks are local and do not call public RPCs."""
from http.client import HTTPConnection
from http.server import HTTPServer
import json
import threading
import unittest
from unittest.mock import patch

from studio.__main__ import LocalHandler
from studio.service import compile_source, dispatch, examples, policy_fixture, proof_artifact
from compiler.errors import CompileError
from conformance.verify_receipt import verify


class StudioServiceTests(unittest.TestCase):
    def setUp(self):
        self.source = examples()["policy"]

    def test_compile_and_generate_without_kernel_claim(self):
        result = compile_source(self.source)
        self.assertEqual(result["policy_count"], 1)
        self.assertEqual(result["kernel_proof"], "not_attached")
        self.assertEqual(json.loads(result["ir_text"])["schema"], "crust/ir/v1")
        fn = compile_source(examples()["function"])
        self.assertEqual(fn["function_count"], 1)
        proof = proof_artifact(self.source)
        self.assertEqual(proof["status"], "generated_not_checked")
        self.assertIn("Crust.Interop.selectable", proof["lean_source"])
        self.assertEqual(len(proof["artifact_sha256"]), 64)

    def test_all_target_and_scenario_paths(self):
        expected = {"exact":"accepted", "wrong_amount":"quote_mismatch",
                    "wrong_recipient":"quote_mismatch", "wrong_finality":"invalid_evidence",
                    "replay":"already_consumed"}
        for target in examples()["targets"]:
            for scenario in examples()["scenarios"]:
                with self.subTest(target=target["id"], scenario=scenario):
                    output = policy_fixture(self.source, target["id"], scenario)
                    if target["executes"]:
                        self.assertEqual(output["verdict"], expected[scenario])
                    else:
                        self.assertEqual(output["verdict"], "invalid_evidence" if scenario == "wrong_finality" else "interface_only")
                        self.assertTrue(all(not s["state_changed"] for s in output["steps"]))
                    bundle = json.loads(output["receipt_text"])
                    for step in bundle["steps"]:
                        self.assertEqual(verify(step["inputs"], step["receipt"])[0], 0)
                        self.assertEqual(step["receipt"]["kernel_proof"], "not_attached")
                        self.assertEqual(step["receipt"]["chain_anchor"], "none")

    def test_u64_exact_and_replay(self):
        largest = self.source.replace("1000000", str(2**64 - 1))
        output = policy_fixture(largest, "solana.edgenet", "replay")
        self.assertEqual(output["amount_atoms"], str(2**64 - 1))
        self.assertEqual([step["verdict"] for step in output["steps"]], ["accepted", "already_consumed"])
        self.assertEqual(json.loads(output["receipt_text"])["steps"][0]["inputs"]["policy"]["amount_atoms"], 2**64 - 1)

    def test_declared_protections_never_downgrade(self):
        for original, new in (("pq_signature none","pq_signature pq_required"),
                              ("encryption none","encryption aead_required"),
                              ("boundary public_fixture","boundary isolated")):
            source = self.source.replace(original,new)
            with self.assertRaises((CompileError, ValueError, NotImplementedError)):
                compile_source(source)
            with self.assertRaises((ValueError, NotImplementedError)):
                policy_fixture(source,"solana.edgenet","exact")
            with self.assertRaises((ValueError, NotImplementedError)):
                proof_artifact(source)

    def test_bad_requests(self):
        for body in ({"source": self.source,"mode":"live"}, {"source": ""},
                     {"source": "x"*4097}, {"source": True}):
            with self.assertRaises(ValueError):
                dispatch("/api/check", body)
        with self.assertRaises(ValueError):
            dispatch("/api/run", {"source":self.source,"target":"mainnet","scenario":"exact"})
        with self.assertRaises(ValueError):
            dispatch("/api/shield", {"intent": "caller payload"})
        with self.assertRaises(ValueError):
            dispatch("/api/edgenet", {"url": "caller supplied"})
        with self.assertRaises(ValueError):
            dispatch("/api/unknown", {})

    def test_explicit_read_only_and_fixed_demo_dispatch(self):
        with patch("studio.service.check_edgenet", return_value={"mode":"read_only_rpc","genesis_matches":True}) as probe:
            with patch("studio.service.run_demo", return_value={"mode":"local_detached_demo"}) as shield:
                compile_source(self.source)
                policy_fixture(self.source,"solana.edgenet","exact")
                proof_artifact(self.source)
                probe.assert_not_called()
                shield.assert_not_called()
                self.assertTrue(dispatch("/api/edgenet",{})["genesis_matches"])
                self.assertEqual(dispatch("/api/shield",{})["mode"],"local_detached_demo")
                probe.assert_called_once_with()
                shield.assert_called_once_with()


class StudioHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), LocalHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.port = cls.server.server_port
        cls.origin = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join(timeout=5)
        cls.server.server_close()

    def call(self, method, path, body=None, headers=None):
        c = HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            c.request(method, path, body=body, headers=headers or {})
            response = c.getresponse()
            return response.status, response.read(), dict(response.getheaders())
        finally:
            c.close()

    def test_static_allowlist_and_headers(self):
        code, body, headers = self.call("GET", "/")
        self.assertEqual(code, 200)
        self.assertIn(b"Crust Studio", body)
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        for route in ("/studio.css","/studio.js","/api/examples"):
            self.assertEqual(self.call("GET",route)[0],200)
        for route in ("/LICENSE","/compiler/parser.py","/api/edgenet","/api/shield"):
            self.assertEqual(self.call("GET",route)[0],404)

    def test_local_origin_and_bounded_requests(self):
        body = json.dumps({"source": examples()["policy"]})
        headers = {"Content-Type":"application/json","Origin":self.origin}
        code, output, _ = self.call("POST","/api/check",body,headers)
        self.assertEqual(code,200)
        self.assertEqual(json.loads(output)["status"],"type_checked")
        self.assertEqual(self.call("POST","/api/check",body,{"Content-Type":"application/json"})[0],403)
        self.assertEqual(self.call("POST","/api/check",body,{**headers,"Host":"not-local"})[0],403)
        self.assertEqual(self.call("POST","/api/check","{} ",{**headers,"Content-Type":"text/plain"})[0],415)
        self.assertEqual(self.call("POST","/api/check","x"*25000,headers)[0],413)


if __name__ == "__main__":
    unittest.main()
