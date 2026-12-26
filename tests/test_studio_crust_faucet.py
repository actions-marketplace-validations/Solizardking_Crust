"""Studio playground asks the Crust faucet, and shows its own answer."""
import io
import json
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from crustcli.solana_ops import (
    _b58encode,
    _validate_pubkey,
    _validate_spendable_pubkey,
    decode_pubkey,
    request_airdrop,
)
from compiler.pda import on_curve
from studio import __main__ as server, hub, playground
from tests.test_studio_safety import Server

# On-curve fixture wallets. The all-zero System Program address is not spendable.
WALLET = "FAe4sisG95oZ42w7buUn5qEE4TAnfTTFPiguZUHmhiF"
WALLET_B = "9hSR6S7WPtxmTojgo6GG3k4yDPecgJY292j7xrsUGWBu"
ZERO_WALLET = "1" * 32
PDA = "jreJHtErV8wzyVGk5hvpQDDdhhzdSuXjcvtEBRAn6WU"
SECRET_B58 = "1" * 64
# A 64-byte value with no leading zeros, the same length class as a transaction signature.
SIGNATURE_B58 = "67rpwLCuS5DGA8KGZXKsVQ7dnPb9goRLoKfgGbLfQg9WoLUgNY77E2jT11fem3coV9nAkguBACzrU1iyZM4B8roQ"
KEY31 = "2mbH5rt9zKT1mTivFAie88onmfQtBU9RQhjNPLwFQs"
KEY33 = "bTdjzaWCb6UY9AZqTMMbPSc3VzHeVR9By6ueiqrY2uVZ"
IDENTITY = _b58encode(bytes([1]) + bytes(31))
ORDER2 = _b58encode((2**255 - 20).to_bytes(32, "little"))
NONCANONICAL = _b58encode((2**255 - 19).to_bytes(32, "little"))
SHA256_HEX = "3dcd429c04de41885be6747ee3b79aa0c55a5a2dd14e0aae2d3753dea1f20793"
HEX_SECRET = "11" * 64


class FakeResponse:
    def __init__(self, status, body):
        self.status = status
        self._body = body if isinstance(body, bytes) else json.dumps(body).encode()

    def read(self, n=-1):
        return self._body[:n] if n and n > 0 else self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FakeOpener:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def open(self, req, timeout=None):
        self.calls.append(req)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def refusal(status, body):
    raw = json.dumps(body).encode()
    return HTTPError("https://launch.crust.trade/api/faucet/claim", status, "refused", {}, io.BytesIO(raw))


class CrustFaucet(unittest.TestCase):
    def call(self, body, result):
        opener = FakeOpener(result)
        with patch.object(playground, "build_opener", return_value=opener):
            answer = playground.crust_faucet_claim(body)
        return answer, opener

    def test_devnet_and_edgenet_send_only_the_public_address(self):
        for cluster in ("devnet", "edgenet"):
            answer, opener = self.call(
                {"cluster": cluster, "pubkey": WALLET, "sol": 2, "rpc_url": "https://example.invalid"},
                FakeResponse(200, {"ok": True, "network": cluster, "wallet": WALLET, "amountSol": 0.25,
                                   "signature": "sig", "confirmed": True}),
            )
            self.assertEqual(len(opener.calls), 1)
            req = opener.calls[0]
            self.assertEqual(req.full_url, "https://launch.crust.trade/api/faucet/claim")
            self.assertEqual(req.get_method(), "POST")
            sent = json.loads(req.data.decode())
            self.assertEqual(sent, {"wallet": WALLET, "network": cluster})
            self.assertTrue(answer["ok"])
            self.assertTrue(answer["claimed"])
            self.assertEqual(answer["amountSol"], 0.25)
            self.assertEqual(answer["source"], "crust-faucet")
            self.assertNotIn("rpc_url", answer)
            self.assertNotIn("secret", answer)

    def test_upstream_fields_are_allowlisted(self):
        answer, opener = self.call(
            {"cluster": "devnet", "pubkey": WALLET},
            FakeResponse(200, {"ok": True, "network": "devnet", "wallet": WALLET, "amountSol": 0.25,
                               "signature": "sig", "confirmed": True, "internalNote": "drop-me",
                               "rpc_url": "https://example.invalid"}),
        )
        self.assertEqual(len(opener.calls), 1)
        self.assertTrue(answer["ok"])
        self.assertEqual(set(answer) <= {
            "ok", "network", "wallet", "amountSol", "signature", "confirmed",
            "code", "error", "retryAt", "balanceSol", "source", "faucet_status", "claimed",
        }, True)
        self.assertNotIn("internalNote", answer)
        self.assertNotIn("rpc_url", answer)

    def test_refusals_keep_the_faucet_reason(self):
        cases = [
            (429, {"ok": False, "network": "devnet", "code": "cooldown",
                   "error": "This wallet or connection already got Devnet SOL in the last 24 hours.",
                   "retryAt": 1}),
            (409, {"ok": False, "network": "edgenet", "code": "funded",
                   "error": "This wallet already has 0.250 EdgeNet SOL, enough to launch.",
                   "balanceSol": 0.25}),
        ]
        for status, body in cases:
            answer, opener = self.call({"cluster": body["network"], "pubkey": WALLET}, refusal(status, body))
            self.assertEqual(len(opener.calls), 1)
            self.assertFalse(answer["ok"])
            self.assertFalse(answer["claimed"])
            self.assertEqual(answer["code"], body["code"])
            self.assertEqual(answer["error"], body["error"])
            self.assertEqual(answer["faucet_status"], status)

    def test_mainnet_is_refused_without_calling_the_faucet(self):
        for cluster in ("mainnet", "mainnet-beta"):
            answer, opener = self.call({"cluster": cluster, "pubkey": WALLET}, FakeResponse(200, {"ok": True}))
            self.assertEqual(opener.calls, [])
            self.assertFalse(answer["ok"])
            self.assertFalse(answer["claimed"])
            self.assertEqual(answer["code"], "bad_network")
            self.assertIn("never pays on mainnet", answer["error"])

    def test_bad_wallet_is_not_forwarded(self):
        answer, opener = self.call({"cluster": "devnet", "pubkey": "not-a-wallet"}, FakeResponse(200, {"ok": True}))
        self.assertEqual(opener.calls, [])
        self.assertEqual(answer["code"], "bad_wallet")
        self.assertFalse(answer["claimed"])
        for pubkey in (KEY31, KEY33, ZERO_WALLET, PDA, IDENTITY, ORDER2, NONCANONICAL):
            answer, opener = self.call({"cluster": "devnet", "pubkey": pubkey}, FakeResponse(200, {"ok": True}))
            self.assertEqual(opener.calls, [])
            self.assertEqual(answer["code"], "bad_wallet")

    def test_pasted_secret_key_is_refused_before_the_faucet(self):
        with self.assertRaises(ValueError) as cm:
            self.call({"cluster": "devnet", "pubkey": SECRET_B58}, FakeResponse(200, {"ok": True}))
        self.assertRegex(str(cm.exception), "private key")

    def test_page_uses_the_crust_faucet_and_not_the_cluster_airdrop(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        page = (root / "studio/index.html").read_text(encoding="utf-8")
        script = (root / "studio/studio.js").read_text(encoding="utf-8")
        self.assertIn("Request Crust Faucet", page)
        self.assertNotIn("pg-airdrop-sol", page)
        self.assertNotIn("pg-airdrop-sol", script)
        handler = script[script.find('$("pg-airdrop").addEventListener'):script.find('$("pg-deploy-btn").addEventListener')]
        self.assertIn("/api/solana/crust-faucet", handler)
        self.assertNotIn("/api/solana/airdrop", handler)
        self.assertIn("never pays on mainnet", handler)
        self.assertNotIn("Airdropped", handler)


class FaucetLimits(unittest.TestCase):
    def test_wallet_limit_is_shared_across_clients(self):
        with patch.object(playground, "FAUCET_CLIENT_LIMITER", hub.SlidingWindowLimiter(5, 60.0)), \
                patch.object(playground, "FAUCET_WALLET_LIMITER", hub.SlidingWindowLimiter(1, 60.0)):
            playground.check_faucet_limits("client-a", WALLET, "devnet")
            with self.assertRaises(hub.HubRateLimitError):
                playground.check_faucet_limits("client-b", WALLET, "devnet")
            playground.check_faucet_limits("client-b", WALLET, "edgenet")
            playground.check_faucet_limits("client-b", WALLET_B, "devnet")

    def test_invalid_claims_do_not_charge_the_wallet_bucket(self):
        with patch.object(playground, "FAUCET_CLIENT_LIMITER", hub.SlidingWindowLimiter(10, 60.0)), \
                patch.object(playground, "FAUCET_WALLET_LIMITER", hub.SlidingWindowLimiter(1, 60.0)):
            playground.check_faucet_limits("client-a", WALLET, "mainnet-beta")
            playground.check_faucet_limits("client-a", "not-a-wallet", "devnet")
            playground.check_faucet_limits("client-a", ZERO_WALLET, "devnet")
            playground.check_faucet_limits("client-a", PDA, "devnet")
            playground.check_faucet_limits("client-b", WALLET, "devnet")
            with self.assertRaises(hub.HubRateLimitError):
                playground.check_faucet_limits("client-c", WALLET, "devnet")

    def test_bot_handle_limit_survives_rotated_clients_and_wallets(self):
        with patch.object(playground, "FAUCET_CLIENT_LIMITER", hub.SlidingWindowLimiter(10, 60.0)), \
                patch.object(playground, "FAUCET_WALLET_LIMITER", hub.SlidingWindowLimiter(10, 60.0)), \
                patch.object(playground, "FAUCET_HANDLE_LIMITER", hub.SlidingWindowLimiter(1, 60.0)):
            playground.check_faucet_limits("client-a", WALLET, "devnet", "crust-bot")
            with self.assertRaises(hub.HubRateLimitError):
                playground.check_faucet_limits("client-b", WALLET_B, "edgenet", "crust-bot")
            playground.check_faucet_limits("client-b", WALLET_B, "edgenet", "other-bot")

    def test_wallet_rejection_does_not_spend_caller_or_handle_quotas(self):
        with patch.object(playground, "FAUCET_CLIENT_LIMITER", hub.SlidingWindowLimiter(1, 60.0)), \
                patch.object(playground, "FAUCET_WALLET_LIMITER", hub.SlidingWindowLimiter(1, 60.0)), \
                patch.object(playground, "FAUCET_HANDLE_LIMITER", hub.SlidingWindowLimiter(1, 60.0)):
            playground.check_faucet_limits("client-a", WALLET, "devnet", "crust-bot")
            with self.assertRaises(hub.HubRateLimitError):
                playground.check_faucet_limits("client-b", WALLET, "devnet", "other-bot")
            playground.check_faucet_limits("client-b", WALLET_B, "devnet", "other-bot")


class PubkeyCheck(unittest.TestCase):
    def test_exact_32_byte_decode_is_required(self):
        self.assertEqual(_validate_pubkey(WALLET), WALLET)
        self.assertEqual(_validate_pubkey(ZERO_WALLET), ZERO_WALLET)
        self.assertEqual(_validate_pubkey(PDA), PDA)
        for bad in (KEY31, KEY33, "not-a-wallet", SECRET_B58, "1" * 31, "1" * 33):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                _validate_pubkey(bad)

    def test_spendable_wallets_reject_zero_and_off_curve_addresses(self):
        self.assertEqual(_validate_spendable_pubkey(WALLET), WALLET)
        self.assertEqual(decode_pubkey(PDA), decode_pubkey(PDA))
        for bad in (ZERO_WALLET, PDA):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                _validate_spendable_pubkey(bad)

    def test_spendable_wallets_reject_torsion_and_noncanonical_encodings(self):
        identity = bytes([1]) + bytes(31)
        self.assertTrue(on_curve(identity))
        self.assertTrue(on_curve((2**255 - 19).to_bytes(32, "little")))
        self.assertEqual(_validate_pubkey(IDENTITY), IDENTITY)
        self.assertEqual(_validate_pubkey(PDA), PDA)
        for bad in (IDENTITY, ORDER2, NONCANONICAL):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                _validate_spendable_pubkey(bad)

    def test_airdrop_destination_must_be_spendable(self):
        for bad in (ZERO_WALLET, PDA, KEY31, IDENTITY, ORDER2, NONCANONICAL):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                request_airdrop("devnet", bad)


class KeyScan(unittest.TestCase):
    def test_long_base58_strings_skip_the_expensive_decode(self):
        long_text = "2" * 10_000
        started = time.monotonic()
        server.refuse_keys({"note": long_text, "blob": "3" * 524288})
        self.assertLess(time.monotonic() - started, 1.0)
        with patch.object(server, "b58_decoded_length") as decode:
            server.refuse_keys({"note": long_text})
            decode.assert_not_called()
        with self.assertRaises(ValueError):
            server.refuse_keys({"note": SECRET_B58})

    def test_depth_limit_fails_closed(self):
        nested = "ok"
        for i in range(6):
            nested = {f"k{i}": nested}
        server.refuse_keys(nested)
        nested = {"k": nested}
        with self.assertRaises(ValueError) as cm:
            server.refuse_keys(nested)
        self.assertRegex(str(cm.exception), "nested too deeply")
        buried = SECRET_B58
        for i in range(7):
            buried = {f"k{i}": buried}
        with self.assertRaises(ValueError):
            server.refuse_keys(buried)

    def test_sixty_four_byte_public_values_are_still_refused_as_keys(self):
        # Studio and MCP routes do not take a transaction signature as input.
        with self.assertRaises(ValueError) as cm:
            server.refuse_keys({"note": SIGNATURE_B58})
        self.assertRegex(str(cm.exception), "private key")

    def test_secret_names_hex_keys_and_markers_are_refused(self):
        for body in ({"pq_secret_key": "abc"}, {"bunker_secret": "abc"}, {"note": HEX_SECRET},
                     {"note": "ghp_abcdefghijklmnop"}, {"note": "-----BEGIN PRIVATE KEY-----"}):
            with self.subTest(body=body), self.assertRaises(ValueError):
                server.refuse_keys(body)
        server.refuse_keys({"pubkey": WALLET, "elf_sha256": SHA256_HEX, "git_sha": "41ac10eaec24449a03c206cd5fa4c7205aeb2c7b"})
        server.refuse_keys({"github_token": "ghp_visitor_token_value"})

    def test_marker_substrings_in_ordinary_text_are_accepted(self):
        server.refuse_keys({"name": "task-runner"})
        server.refuse_keys({"source": "// risk-free example"})
        server.refuse_keys({"branch": "task-runner", "command": "echo risk-free"})

    def test_token_shaped_secrets_are_still_refused(self):
        secrets = (
            "sk-" + "A" * 24,
            "sk-proj-" + "B" * 24,
            "ghp_" + "C" * 36,
            "github_pat_" + "D" * 22,
            "gho_" + "E" * 36,
            "xoxb-" + "1" * 24,
            "Authorization: Bearer " + "F" * 24,
            "-----BEGIN PRIVATE KEY-----",
        )
        for note in secrets:
            with self.subTest(note=note[:12]), self.assertRaises(ValueError):
                server.refuse_keys({"note": note})

    def test_walk_cap_fails_closed(self):
        server.refuse_keys({"items": list(range(100))})
        with self.assertRaises(ValueError) as cm:
            server.refuse_keys({"items": list(range(server.MAX_KEY_SCAN_VALUES + 1))})
        self.assertRegex(str(cm.exception), "too many values")


class CrustFaucetRoute(Server):
    def test_route_refuses_mainnet_and_a_private_key_field(self):
        code, answer = self.post("/api/solana/crust-faucet", {"cluster": "mainnet-beta", "pubkey": WALLET})
        self.assertEqual(code, 200)
        self.assertFalse(answer["ok"])
        self.assertEqual(answer["code"], "bad_network")
        code, answer = self.post("/api/solana/crust-faucet", {"cluster": "devnet", "pubkey": WALLET, "secret_key": "abc"})
        self.assertEqual(code, 422)
        self.assertRegex(answer["error"], "key")

    def test_pasted_base58_secret_is_refused_on_every_route(self):
        for path, body in (
            ("/api/solana/crust-faucet", {"cluster": "devnet", "pubkey": SECRET_B58}),
            ("/api/solana/balance", {"cluster": "devnet", "pubkey": SECRET_B58}),
            ("/api/solana/airdrop", {"cluster": "devnet", "pubkey": SECRET_B58}),
        ):
            code, answer = self.post(path, body)
            self.assertEqual(code, 422, path)
            self.assertRegex(answer["error"], "private key")
            self.assertNotIn(SECRET_B58, json.dumps(answer))
        code, answer = self.post("/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                          "params": {"name": "crust_faucet_claim",
                                                     "arguments": {"pubkey": SECRET_B58, "cluster": "devnet"}}})
        self.assertEqual(code, 422)
        self.assertRegex(answer["error"], "private key")
        self.assertNotIn(SECRET_B58, json.dumps(answer))

    def test_local_airdrop_route_stays_available(self):
        with patch.object(playground, "request_airdrop", return_value={"ok": True, "local": True}) as drop, \
                patch.object(playground, "require_network", return_value={"verified": True}):
            code, answer = self.post("/api/solana/airdrop", {"cluster": "devnet", "pubkey": WALLET, "sol": 1})
        self.assertEqual(code, 200)
        self.assertTrue(answer["local"])
        drop.assert_called_once()


class HostedFaucetRoute(Server):
    def setUp(self):
        super().setUp()
        self.httpd.public_mode = True
        for target, limiter in (
            (playground, "FAUCET_CLIENT_LIMITER"),
            (playground, "FAUCET_WALLET_LIMITER"),
        ):
            p = patch.object(target, limiter, hub.SlidingWindowLimiter(1, 60.0))
            p.start()
            self.addCleanup(p.stop)

    def post(self, path, body):
        port = self.httpd.server_port
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
        c.request("POST", path, json.dumps(body), {
            "Content-Type": "application/json",
            "Origin": f"http://127.0.0.1:{port}",
            "Host": f"127.0.0.1:{port}",
        })
        r = c.getresponse()
        return r.status, json.loads(r.read())

    def test_public_airdrop_is_local_only(self):
        with patch.object(playground, "request_airdrop") as drop:
            code, answer = self.post("/api/solana/airdrop", {"cluster": "devnet", "pubkey": WALLET})
        self.assertEqual(code, 403)
        self.assertIn("local Studio", answer["error"])
        drop.assert_not_called()

    def test_hosted_faucet_is_limited_by_client_and_wallet(self):
        opener = FakeOpener(FakeResponse(200, {"ok": True, "network": "devnet", "wallet": WALLET,
                                               "amountSol": 0.25, "signature": "sig", "confirmed": True}))
        with patch.object(playground, "build_opener", return_value=opener):
            code, answer = self.post("/api/solana/crust-faucet", {"cluster": "devnet", "pubkey": WALLET})
            self.assertEqual(code, 200)
            self.assertTrue(answer["claimed"])
            code, answer = self.post("/api/solana/crust-faucet", {"cluster": "devnet", "pubkey": WALLET})
            self.assertEqual(code, 429)
            # A second wallet from the same caller is also limited by the client window.
            other = WALLET_B
            code, answer = self.post("/api/solana/crust-faucet", {"cluster": "devnet", "pubkey": other})
            self.assertEqual(code, 429)
        self.assertEqual(len(opener.calls), 1)

    def test_hosted_mainnet_does_not_consume_the_wallet_slot(self):
        opener = FakeOpener(FakeResponse(200, {"ok": True, "network": "devnet", "wallet": WALLET,
                                               "amountSol": 0.25, "signature": "sig", "confirmed": True}))
        with patch.object(playground, "FAUCET_CLIENT_LIMITER", hub.SlidingWindowLimiter(10, 60.0)), \
                patch.object(playground, "build_opener", return_value=opener):
            code, answer = self.post("/api/solana/crust-faucet", {"cluster": "mainnet-beta", "pubkey": WALLET})
            self.assertEqual(code, 200)
            self.assertEqual(answer["code"], "bad_network")
            code, answer = self.post("/api/solana/crust-faucet", {"cluster": "devnet", "pubkey": WALLET})
            self.assertEqual(code, 200)
            self.assertTrue(answer["claimed"])
        self.assertEqual(len(opener.calls), 1)


class AgentFaucetClaim(unittest.TestCase):
    def setUp(self):
        hub.reset_store()
        self.addCleanup(hub.reset_store)
        for name in ("FAUCET_CLIENT_LIMITER", "FAUCET_WALLET_LIMITER", "FAUCET_HANDLE_LIMITER"):
            p = patch.object(playground, name, hub.SlidingWindowLimiter(2, 60.0))
            p.start()
            self.addCleanup(p.stop)
        p = patch.object(hub, "_LIMITER", hub.SlidingWindowLimiter(30, 60.0))
        p.start()
        self.addCleanup(p.stop)

    def rpc(self, args, token=None):
        return hub.mcp_handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                               "params": {"name": "crust_faucet_claim", "arguments": args}},
                              token=token, client="agent-1")

    def register(self):
        out = hub.get_store().register({
            "handle": "crust-bot", "name": "Crust Bot",
            "git_sha": "41ac10eaec24449a03c206cd5fa4c7205aeb2c7b",
            "lanes": ["litesvm"],
        })
        return out["bot_token"]

    def test_unauthenticated_agent_cannot_claim(self):
        status, out = self.rpc({"pubkey": WALLET, "cluster": "devnet"})
        self.assertEqual(status, 401)
        self.assertEqual(out["error"]["code"], -32001)

    def test_registered_bot_can_claim_devnet_with_mocked_faucet(self):
        token = self.register()
        opener = FakeOpener(FakeResponse(200, {"ok": True, "network": "devnet", "wallet": WALLET,
                                               "amountSol": 0.25, "signature": "sig", "confirmed": True,
                                               "internalNote": "drop-me"}))
        with patch.object(playground, "build_opener", return_value=opener):
            status, out = self.rpc({"pubkey": WALLET, "cluster": "devnet", "bot_token": token})
        self.assertEqual(status, 200)
        self.assertFalse(out["result"]["isError"])
        claimed = out["result"]["structuredContent"]
        self.assertTrue(claimed["claimed"])
        self.assertEqual(claimed["amountSol"], 0.25)
        self.assertNotIn("internalNote", claimed)
        self.assertEqual(len(opener.calls), 1)
        sent = json.loads(opener.calls[0].data.decode())
        self.assertEqual(sent, {"wallet": WALLET, "network": "devnet"})

    def test_agent_mainnet_claim_is_refused_without_calling_the_faucet(self):
        token = self.register()
        opener = FakeOpener(FakeResponse(200, {"ok": True}))
        with patch.object(playground, "build_opener", return_value=opener):
            status, out = self.rpc({"pubkey": WALLET, "cluster": "mainnet-beta", "bot_token": token})
        self.assertEqual(status, 200)
        self.assertTrue(out["result"]["isError"])
        self.assertEqual(out["result"]["structuredContent"]["code"], "bad_network")
        self.assertEqual(opener.calls, [])

    def test_agent_claim_uses_the_same_rate_limit(self):
        token = self.register()
        opener = FakeOpener(FakeResponse(200, {"ok": True, "network": "edgenet", "wallet": WALLET,
                                               "amountSol": 0.25}))
        with patch.object(playground, "build_opener", return_value=opener):
            self.assertEqual(self.rpc({"pubkey": WALLET, "cluster": "edgenet"}, token)[0], 200)
            self.assertEqual(self.rpc({"pubkey": WALLET, "cluster": "edgenet"}, token)[0], 200)
            status, out = self.rpc({"pubkey": WALLET, "cluster": "edgenet"}, token)
        self.assertEqual(status, 429)
        self.assertEqual(out["error"]["code"], -32029)
        self.assertEqual(len(opener.calls), 2)

    def test_one_bot_handle_cannot_rotate_clients_to_bypass_the_limit(self):
        token = self.register()
        opener = FakeOpener(FakeResponse(200, {"ok": True, "network": "devnet", "wallet": WALLET,
                                               "amountSol": 0.25}))
        with patch.object(playground, "FAUCET_CLIENT_LIMITER", hub.SlidingWindowLimiter(10, 60.0)), \
                patch.object(playground, "FAUCET_WALLET_LIMITER", hub.SlidingWindowLimiter(10, 60.0)), \
                patch.object(playground, "FAUCET_HANDLE_LIMITER", hub.SlidingWindowLimiter(1, 60.0)), \
                patch.object(playground, "build_opener", return_value=opener):
            status, out = hub.mcp_handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                          "params": {"name": "crust_faucet_claim",
                                                     "arguments": {"pubkey": WALLET, "cluster": "devnet"}}},
                                         token=token, client="agent-a")
            self.assertEqual(status, 200)
            self.assertFalse(out["result"]["isError"])
            status, out = hub.mcp_handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                          "params": {"name": "crust_faucet_claim",
                                                     "arguments": {"pubkey": WALLET_B, "cluster": "edgenet"}}},
                                         token=token, client="agent-b")
        self.assertEqual(status, 429)
        self.assertEqual(out["error"]["code"], -32029)
        self.assertEqual(len(opener.calls), 1)


if __name__ == "__main__":
    unittest.main()
