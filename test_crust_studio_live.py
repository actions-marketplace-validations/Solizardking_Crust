"""Tests for Crust codegen, native sBPF compile, Solana ops, GitHub App/OAuth, Trigger.dev, and Studio routes."""
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import hashlib
import hmac
import json
import os
import threading
import unittest
from unittest.mock import patch

from crustcli.codegen import generate_code, list_templates
from crustcli.github_app import handle_webhook, oauth_config
from crustcli.github_ops import scaffold_repo_files
from crustcli.solana_ops import cluster_config, deploy_program, generate_keypair, inspect_elf
from e2b_runtime.trigger_ops import trigger_status
from studio.__main__ import LocalHandler
from studio.playground import compile_any, studio_health


class CrustLivePlatformTests(unittest.TestCase):
    def test_templates_and_codegen_compile_across_chains(self):
        templates = list_templates()
        self.assertGreaterEqual(len(templates), 12)
        hello = generate_code("solana-hello", {"greeting": "Crust Live!"})
        self.assertIn("Crust Live!", hello["source"])
        elf_res = compile_any(hello["source"], "sbpf-hello")
        self.assertEqual(elf_res["status"], "compiled_sbpf")
        self.assertTrue(elf_res["elf"]["valid_sbpf"])
        self.assertGreater(elf_res["size_bytes"], 100)

        tok = generate_code("solana-token")
        tok_res = compile_any(tok["source"], "sbpf-token")
        self.assertEqual(tok_res["size_bytes"], 880)
        self.assertEqual(tok_res["sha256"], "3dcd429c04de41885be6747ee3b79aa0c55a5a2dd14e0aae2d3753dea1f20793")

        life_res = compile_any(tok["source"], "sbpf-lifecycle")
        self.assertEqual(life_res["status"], "compiled_sbpf")
        self.assertTrue(life_res["elf"]["valid_sbpf"])

        for tid, expected_chain in (
            ("bitcoin-payment", "bitcoin"),
            ("ethereum-counter", "ethereum"),
            ("zcash-sapling", "zcash"),
        ):
            gen = generate_code(tid)
            pkg = compile_any(gen["source"], gen["target"])
            self.assertEqual(pkg["status"], "compiled_chain_package")
            self.assertEqual(pkg["chain"], expected_chain)
            self.assertGreaterEqual(pkg["file_count"], 2)

    def test_solana_cluster_configs_and_mainnet_guard(self):
        with patch.dict(os.environ, {
            "TATUM_DEVNET": "https://solana-devnet.gateway.tatum.io",
            "TATUM_API_KEY": "test-tatum-key",
            "SOLANA_TRACKER_RPC_URL": "https://rpc.solanatracker.io/public",
            "SOLANA_TRACKER_WSS_URL": "wss://rpc.solanatracker.io/public",
            "SOLANA_TRACKER_ACCESS_KEY": "test-tracker-key",
        }, clear=False):
            dev = cluster_config("devnet")
            self.assertEqual(dev["provider"], "tatum-devnet")
            self.assertTrue(dev["tatum_devnet_configured"])
            main = cluster_config("mainnet-beta")
            self.assertEqual(main["provider"], "solana-tracker")
            self.assertTrue(main["requires_mainnet_confirmation"])
            self.assertNotIn("test-tracker-key", json.dumps(main))

        kp = generate_keypair()
        self.assertEqual(len(kp["secret_key_array"]), 64)
        self.assertGreaterEqual(len(kp["pubkey"]), 32)

        tok = generate_code("solana-token")
        elf = compile_any(tok["source"], "sbpf-token")
        import base64
        raw = base64.b64decode(elf["binary_b64"])
        self.assertTrue(inspect_elf(raw)["valid_sbpf"])
        with self.assertRaises(ValueError):
            deploy_program(raw, "mainnet-beta", confirm_mainnet=False)

    def test_github_scaffold_and_webhook_hmac(self):
        tok = generate_code("solana-token")
        files = scaffold_repo_files("my-token", tok["source"], "sbpf-token", "solana", "edgenet")
        self.assertIn(".github/workflows/crust-e2b-ci.yml", files)
        self.assertIn(".github/workflows/solana-deploy.yml", files)
        self.assertIn("SOLANA_TRACKER_RPC_URL", files[".github/workflows/solana-deploy.yml"])

        raw = b'{"zen":"Keep it logically awesome."}'
        with patch.dict(os.environ, {"GITHUB_APP_WEBHOOK_SECRET": "topsecret"}, clear=False):
            sig = "sha256=" + hmac.new(b"topsecret", raw, hashlib.sha256).hexdigest()
            res = handle_webhook("ping", json.loads(raw), raw, sig)
            self.assertTrue(res["ok"])
            with self.assertRaises(PermissionError):
                handle_webhook("ping", json.loads(raw), raw, "sha256=bad")

    def test_oauth_and_trigger_config(self):
        with patch.dict(os.environ, {
            "GITHUB_CLIENT_ID": "Ov23libo01BDpRQa1Ufz",
            "GITHUB_OAUTH_REDIRECT_URI": "https://studio.lean.trading/oauth/redirect",
            "TRIGGER_API_KEY": "tr_prod_sk_dummy",
        }, clear=False):
            oc = oauth_config()
            self.assertEqual(oc["client_id"], "Ov23libo01BDpRQa1Ufz")
            self.assertEqual(oc["redirect_uri"], "https://studio.lean.trading/oauth/redirect")
            ts = trigger_status()
            self.assertTrue(ts["configured"])
            self.assertEqual(ts["mode"], "prod")
            health = studio_health()
            self.assertEqual(health["status"], "ok")


class StudioExtendedHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), LocalHandler)
        cls.server.public_mode = False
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
        c = HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            c.request(method, path, body=body, headers=headers or {})
            r = c.getresponse()
            return r.status, r.read(), dict(r.getheaders())
        finally:
            c.close()

    def test_health_templates_compile_and_webhook_ping(self):
        code, body, _ = self.call("GET", "/api/health")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["service"], "crust-studio")

        code, body, _ = self.call("GET", "/api/templates")
        self.assertEqual(code, 200)
        self.assertGreaterEqual(len(json.loads(body)["templates"]), 12)

        headers = {"Content-Type": "application/json", "Origin": self.origin}
        gen_body = json.dumps({"template_id": "solana-hello", "params": {"greeting": "Hi"}})
        code, body, _ = self.call("POST", "/api/generate", gen_body, headers)
        self.assertEqual(code, 200)
        src = json.loads(body)["source"]

        comp_body = json.dumps({"source": src, "target": "sbpf-hello"})
        code, body, _ = self.call("POST", "/api/compile-native", comp_body, headers)
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["status"], "compiled_sbpf")

        # Webhook ping does not require browser Origin header
        code, body, _ = self.call(
            "POST",
            "/api/github/webhook",
            json.dumps({"zen": "ok"}),
            {"Content-Type": "application/json", "X-GitHub-Event": "ping"},
        )
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(body)["ok"])

        # Reference & real AST/pipeline inspection
        code, body, _ = self.call("GET", "/api/reference")
        self.assertEqual(code, 200)
        ref = json.loads(body)
        self.assertGreaterEqual(len(ref["sections"]), 5)
        self.assertIn("getSlot", ref["allowed_rpc_methods"])

        code, body, _ = self.call("POST", "/api/pipeline", json.dumps({"source": src}), headers)
        self.assertEqual(code, 200)
        pipe = json.loads(body)
        self.assertEqual(pipe["mode"], "module")
        self.assertEqual(len(pipe["stages"]), 4)
        self.assertGreater(pipe["token_count"], 5)

        # Disallowed RPC method must be rejected with 422
        code, _, _ = self.call(
            "POST",
            "/api/solana/rpc",
            json.dumps({"cluster": "edgenet", "method": "sendTransaction", "params": []}),
            headers,
        )
        self.assertEqual(code, 422)

        # PR #2: Benchmarks & sBPF Disassembler
        code, body, _ = self.call("GET", "/api/benchmarks")
        self.assertEqual(code, 200)
        bm = json.loads(body)
        self.assertEqual(bm["pinocchio"]["crust_elf_bytes"], 880)
        self.assertEqual(len(bm["rootbit"]), 14)
        self.assertEqual(bm["rootbit_summary"]["crust_elf_bytes"], 10184)
        self.assertEqual(bm["rootbit_summary"]["wins"], 140000)
        self.assertEqual(bm["rootbit_summary"]["losses"], 0)

        fin_src = generate_code("solana-finance-full")["source"]
        code, fin_body, _ = self.call("POST", "/api/compile-native", json.dumps({"source": fin_src, "target": "sbpf-finance-full"}), headers)
        self.assertEqual(code, 200)
        fin_comp = json.loads(fin_body)
        self.assertEqual(fin_comp["elf"]["size_bytes"], 10184)
        self.assertEqual(fin_comp["elf"]["sha256"], "b7cb6b158144b1ee0d9aa1c3425e6343d69e56125fb53b55f61df22e529cd3d1")

        code, body, _ = self.call("POST", "/api/sbpf/disassemble", comp_body, headers)
        self.assertEqual(code, 200)
        dis = json.loads(body)
        self.assertGreater(dis["total_instructions"], 0)

        # PR #3: CLAWD Prover generate receipt
        pol = generate_code("solana-policy")["source"]
        code, body, _ = self.call("POST", "/api/clawd/prove", json.dumps({"source": pol, "mode": "generate"}), headers)
        self.assertEqual(code, 200)
        rec = json.loads(body)
        self.assertEqual(rec["schema"], "crust/clawd-prover-receipt/v1")
        self.assertEqual(len(rec["receipt_sha256"]), 64)

        # PR #4: Multisig proposal & Separate ML-DSA-44 PQ attestation
        kp = generate_keypair()
        code, body, _ = self.call(
            "POST",
            "/api/solana/multisig-proposal",
            json.dumps({
                "source": src, "target": "sbpf-hello", "cluster": "devnet",
                "authority": kp["pubkey"], "signers": [kp["pubkey"]], "threshold": 1,
            }),
            headers,
        )
        self.assertEqual(code, 200)
        ms = json.loads(body)
        self.assertTrue(ms["pq_authorization_separate"])
        self.assertEqual(len(ms["proposal_digest_sha256"]), 64)

        code, body, _ = self.call(
            "POST",
            "/api/pq/attest",
            json.dumps({"source": src, "target": "sbpf-hello", "network": "solana.edgenet", "sign_ephemeral": True}),
            headers,
        )
        self.assertEqual(code, 200)
        pq = json.loads(body)
        self.assertTrue(pq["verification"]["signature_verified"])


if __name__ == "__main__":
    unittest.main()
