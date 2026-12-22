"""Tests for chain specs (compiler/spec.py + compiler/codegen_lean.py)
and the prover engine (prover/engine.py, prover/v2client.py).

All network-shaped paths are tested against local stubs only: an
in-process HTTP stub for the prover v2 endpoint and the conformance
adapter's deterministic StubAristotleBackend. No live calls, no
credits, no submissions.
"""
import hashlib
import http.server
import json
import os
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from chains import get_chain
from compiler.codegen_lean import (generate_module, obligations_manifest,
                                   statement_sha256)
from compiler.errors import CompileError
from compiler.spec import check_spec, parse_spec_source
from prover.engine import (find_lean, prove_spec, run_lean, verify_receipt)

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "chains" / "examples"

FALSE_SPEC = """spec false_claim {
  chain solana;
  obligation impossible {
    statement: "∀ (a b : Nat), a * b = b * a";
  }
}
"""

CLEAN_ENV = {k: v for k, v in os.environ.items()
             if not k.startswith("CRUST_PROVER") and k != "CRUST_ARISTOTLE_LIVE"}


def write_tmp(tmp, text, name="spec.crust"):
    path = Path(tmp) / name
    path.write_text(text)
    return path


class SpecParseTests(unittest.TestCase):
    def test_examples_parse(self):
        for path in sorted(EXAMPLES.glob("*.crust")):
            with self.subTest(spec=path.name):
                spec = check_spec(parse_spec_source(path.read_text()))
                self.assertTrue(spec.obligations)

    def test_unknown_chain_refused(self):
        with self.assertRaises(CompileError):
            parse_spec_source("spec x {\n  chain dogecoin;\n"
                              "  obligation o {\n"
                              "    statement: \"True\";\n  }\n}\n")

    def test_bytecode_fidelity_refused(self):
        with self.assertRaises(CompileError):
            parse_spec_source(
                "spec x {\n  chain solana;\n  obligation o {\n"
                "    statement: \"True\";\n    fidelity: bytecode;\n  }\n}\n")

    def test_duplicate_obligation_refused(self):
        with self.assertRaises(CompileError):
            parse_spec_source(
                "spec x {\n  chain solana;\n"
                "  obligation o {\n    statement: \"True\";\n  }\n"
                "  obligation o {\n    statement: \"True\";\n  }\n}\n")

    def test_missing_statement_refused(self):
        with self.assertRaises(CompileError):
            parse_spec_source(
                "spec x {\n  chain solana;\n"
                "  obligation o {\n    proof: \"by decide\";\n  }\n}\n")

    def test_statement_hash_rule(self):
        statement = "  step [] = none  "
        self.assertEqual(
            statement_sha256(statement),
            hashlib.sha256(b"step [] = none").hexdigest())

    def test_helper_translation(self):
        spec = check_spec(parse_spec_source(
            "spec with_helper {\n  chain solana;\n"
            "  fn double(x: u64) -> u64 { x + x }\n"
            "  obligation total_zero {\n"
            "    statement: \"total [] = 0\";\n"
            "    proof: \"by decide\";\n  }\n}\n"))
        module = generate_module(spec, get_chain("solana"))
        self.assertIn("def double (x : Nat) : Nat :=", module)
        manifest = obligations_manifest(spec, "source")
        self.assertEqual(manifest["schema"], "crust/obligations/v1")
        self.assertEqual(manifest["obligations"][0]["proof"], "provided")

    def test_match_helper_not_translatable(self):
        spec = check_spec(parse_spec_source(
            "spec with_match {\n  chain solana;\n"
            "  fn pick(x: u64) -> u64 { match x { 0 => 1, _ => 2 } }\n"
            "  obligation o {\n    statement: \"True\";\n  }\n}\n"))
        with self.assertRaises(CompileError):
            generate_module(spec, get_chain("solana"))


@unittest.skipUnless(find_lean(), "lean toolchain not available")
class ProveLocalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tempfile
        cls._tmp = tempfile.TemporaryDirectory()
        cls.false_path = write_tmp(cls._tmp.name, FALSE_SPEC, "false.crust")
        cls.solana_receipt = prove_spec(
            EXAMPLES / "solana_transfer.crust", environ=CLEAN_ENV)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_solana_example_all_proved(self):
        receipt = self.solana_receipt
        self.assertEqual(receipt["schema"], "crust/verification-receipt/v1")
        self.assertEqual(receipt["kind"], "toolchain")
        self.assertEqual(receipt["fidelity"], "model-level")
        self.assertTrue(receipt["summary"]["verified"])
        self.assertEqual(receipt["verdict"], "proved")
        self.assertIsNone(receipt["chain_anchor"])
        for record in receipt["obligations"]:
            self.assertEqual(record["status"], "proved")
            self.assertEqual(record["backend"], "lean-local")
            self.assertIsInstance(record["axioms"], list)
            self.assertEqual(record["kernel_evidence"]["outcome"],
                             "kernel_checked")
            self.assertEqual(record["kernel_evidence"]["schema"],
                             "crust/kernel-check-evidence/v1")
        self.assertEqual(len(receipt["kernel_evidence"]), 5)

    def test_bitcoin_and_zcash_examples_prove(self):
        for name in ("bitcoin_spend.crust", "zcash_spend.crust"):
            with self.subTest(spec=name):
                receipt = prove_spec(EXAMPLES / name, environ=CLEAN_ENV)
                self.assertTrue(receipt["summary"]["verified"], receipt)

    def test_false_obligation_stays_open(self):
        receipt = prove_spec(self.false_path, environ=CLEAN_ENV)
        record = receipt["obligations"][0]
        self.assertEqual(record["status"], "failed")
        self.assertFalse(receipt["summary"]["verified"])
        self.assertEqual(receipt["verdict"], "open")
        self.assertIn("refused", record["reason"])
        self.assertEqual(record["kernel_evidence"]["outcome"],
                         "kernel_rejected")
        # the gated fallbacks were recorded, not silently skipped
        outcomes = {(a["backend"], a["outcome"]) for a in record["attempts"]}
        self.assertIn(("aristotle", "not_attempted"), outcomes)

    def test_verify_good_receipt(self):
        code, messages = verify_receipt(self.solana_receipt,
                                        environ=CLEAN_ENV)
        self.assertEqual(code, 0, messages)

    def test_verify_rejects_overclaim(self):
        import copy
        receipt = copy.deepcopy(self.solana_receipt)
        receipt["obligations"][0]["status"] = "failed"
        code, _ = verify_receipt(receipt, environ=CLEAN_ENV)
        self.assertEqual(code, 2)

    def test_verify_rejects_statement_substitution(self):
        import copy
        receipt = copy.deepcopy(self.solana_receipt)
        receipt["obligations"][0]["statement"] = "total [] = 1"
        code, _ = verify_receipt(receipt, environ=CLEAN_ENV)
        self.assertEqual(code, 2)

    def test_verify_rejects_model_drift(self):
        import copy
        receipt = copy.deepcopy(self.solana_receipt)
        receipt["model_module"] += "\n-- tampered\n"
        code, _ = verify_receipt(receipt, environ=CLEAN_ENV)
        self.assertEqual(code, 2)

    def test_verify_open_receipt_is_consistent_but_not_verified(self):
        receipt = prove_spec(self.false_path, environ=CLEAN_ENV)
        code, messages = verify_receipt(receipt, environ=CLEAN_ENV)
        self.assertEqual(code, 2)
        self.assertTrue(any("NOT verified" in m for m in messages))


class _StubHandler(http.server.BaseHTTPRequestHandler):
    response = {}
    hits = 0

    def do_POST(self):
        type(self).hits += 1
        length = int(self.headers.get("Content-Length", 0))
        self.rfile.read(length)
        body = json.dumps(type(self).response).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@unittest.skipUnless(find_lean(), "lean toolchain not available")
class ProveV2StubTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tempfile
        cls._tmp = tempfile.TemporaryDirectory()
        cls.false_path = write_tmp(cls._tmp.name, FALSE_SPEC, "false.crust")
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0),
                                                     _StubHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever,
                                      daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        # The stub is on loopback: an HTTP(S)_PROXY in the environment must not carry the
        # request elsewhere (urllib reads proxies from os.environ, not from `environ`).
        loopback = ",".join(filter(None, ("127.0.0.1", "localhost", os.environ.get("NO_PROXY"))))
        cls._no_proxy = mock.patch.dict(os.environ, {"NO_PROXY": loopback, "no_proxy": loopback})
        cls._no_proxy.start()

    @classmethod
    def tearDownClass(cls):
        cls._no_proxy.stop()
        cls.server.shutdown()
        cls._tmp.cleanup()

    def env(self, **extra):
        env = dict(CLEAN_ENV)
        env.update(extra)
        return env

    def test_endpoint_kernel_verdict_proves(self):
        _StubHandler.response = {
            "status": "proved", "kernel_checked": True,
            "backend": "stub-backend", "attempts": 2,
            "axioms": ["propext"]}
        _StubHandler.hits = 0
        receipt = prove_spec(self.false_path, environ=self.env(
            CRUST_PROVER_URL=self.url, CRUST_PROVER_API_KEY="stub-key"))
        record = receipt["obligations"][0]
        self.assertEqual(_StubHandler.hits, 1)
        self.assertEqual(record["status"], "proved")
        self.assertEqual(record["backend"], "stub-backend")
        self.assertEqual(record["endpoint_result"]["attempts"], 2)
        self.assertTrue(record["caveats"])

    def test_endpoint_without_kernel_verdict_does_not_prove(self):
        _StubHandler.response = {"status": "proved"}
        receipt = prove_spec(self.false_path, environ=self.env(
            CRUST_PROVER_URL=self.url, CRUST_PROVER_API_KEY="stub-key"))
        record = receipt["obligations"][0]
        self.assertEqual(record["status"], "failed")
        outcomes = {(a["backend"], a["outcome"]) for a in record["attempts"]}
        self.assertIn(("prover-v2", "no_kernel_verdict"), outcomes)

    def test_endpoint_without_key_fails_closed(self):
        _StubHandler.hits = 0
        receipt = prove_spec(self.false_path, environ=self.env(
            CRUST_PROVER_URL=self.url))
        record = receipt["obligations"][0]
        self.assertEqual(_StubHandler.hits, 0)
        self.assertEqual(record["status"], "failed")
        outcomes = {(a["backend"], a["outcome"]) for a in record["attempts"]}
        self.assertIn(("prover-v2", "not_attempted"), outcomes)


@unittest.skipUnless(find_lean(), "lean toolchain not available")
class ProveAristotleStubTests(unittest.TestCase):
    def test_stub_backend_proves_behind_the_gate(self):
        import tempfile
        from conformance.aristotle import StubAristotleBackend
        with tempfile.TemporaryDirectory() as tmp:
            path = write_tmp(tmp, FALSE_SPEC, "false.crust")
            backend = StubAristotleBackend(
                outcomes={"impossible": ("COMPLETE", "PROVED")})
            env = dict(CLEAN_ENV, CRUST_ARISTOTLE_LIVE="1")
            receipt = prove_spec(path, environ=env,
                                 aristotle_backend=backend)
            record = receipt["obligations"][0]
            self.assertEqual(record["status"], "proved")
            self.assertEqual(record["backend"], "aristotle")
            self.assertEqual(record["kernel_evidence"]["outcome"],
                             "kernel_checked")
            self.assertTrue(any("host-only" in c for c in record["caveats"]))

    def test_gate_blocks_submission(self):
        import tempfile
        from conformance.aristotle import StubAristotleBackend
        with tempfile.TemporaryDirectory() as tmp:
            path = write_tmp(tmp, FALSE_SPEC)
            backend = StubAristotleBackend(
                outcomes={"impossible": ("COMPLETE", "PROVED")})
            receipt = prove_spec(path, environ=CLEAN_ENV,
                                 aristotle_backend=backend)
            record = receipt["obligations"][0]
            self.assertEqual(record["status"], "failed")
            self.assertEqual(backend.submitted, [])


class CorpusTests(unittest.TestCase):
    def test_corpus_manifest_consistent(self):
        from prover.corpus import check_corpus
        self.assertEqual(check_corpus(), [])


if __name__ == "__main__":
    unittest.main()
