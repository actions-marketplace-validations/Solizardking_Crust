"""Crust Bot Hub checks are local; GitHub access is mocked."""
from http.client import HTTPConnection
import hashlib
from http.server import HTTPServer
import json
import os
import tempfile
from pathlib import Path
import threading
import unittest
from unittest.mock import patch
import urllib.error

from studio import hub
from studio.__main__ import LocalHandler

PIN = "41ac10eaec24449a03c206cd5fa4c7205aeb2c7b"
ELF = "3dcd429c04de41885be6747ee3b79aa0c55a5a2dd14e0aae2d3753dea1f20793"


def bot(**over):
    card = {"handle": "crust-bot", "name": "Crust Bot", "git_sha": PIN,
            "lanes": ["litesvm", "python-replay"], "musebook_handle": "crust.bot",
            "description": "Official Crust bot"}
    card.update(over)
    return card


def receipt(**over):
    r = {"handle": "crust-bot", "schema": "crust/ctc1-developer-preview/v1", "git_sha": PIN,
         "dirty": False, "elf_size_bytes": 880, "elf_sha256": ELF, "litesvm_passed": True,
         "cases_total": 6, "cases_rejected": 3, "rejections_balances_unchanged": True,
         "lean_status": "not_run", "deployed": False}
    r.update(over)
    return r


class HubBase(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {}, clear=False)
        self.env.start()
        for key in ("CRUST_HUB_STATE_PATH", "CRUST_GITHUB_HUB_TOKEN", "CRUST_GITHUB_HUB_ISSUE"):
            os.environ.pop(key, None)
        hub.reset_store()
        hub.clear_github_cache()
        hub.configure_limiter()
        hub.reset_new_handle_limiters()

    def tearDown(self):
        self.env.stop()
        hub.reset_store()
        hub.clear_github_cache()
        hub.configure_limiter()
        hub.reset_new_handle_limiters()


class HubUnitTests(HubBase):
    def test_register_update_and_filter(self):
        store = hub.get_store()
        out = store.register(bot())
        self.assertEqual(out["status"], "registered")
        self.assertEqual(out["bot"]["lanes"], ["python-replay", "litesvm"])
        self.assertEqual(store.register(bot(name="Crust Bot v2"), out["bot_token"])["status"], "updated")
        store.register(bot(handle="other-bot", name="Other", description="nothing here"))
        self.assertEqual(store.list_bots()["count"], 2)
        self.assertEqual([b["handle"] for b in store.list_bots("V2")["bots"]], ["crust-bot"])
        self.assertEqual([b["handle"] for b in store.list_bots("other")["bots"]], ["other-bot"])
        self.assertEqual(store.list_bots("zzz")["count"], 0)

    def test_bot_rejections(self):
        bad = [
            bot(handle="A"), bot(handle="-abc"), bot(handle="x" * 33), bot(handle="a b"),
            bot(name=""), bot(name="n" * 81), bot(git_sha=PIN.upper()), bot(git_sha="abc"),
            bot(lanes=["mainnet"]), bot(lanes="litesvm"), bot(lanes=["litesvm", "litesvm"]),
            bot(musebook_handle="Bad Handle"), bot(description="d" * 301),
            bot(description="token ghp_abcdefghijklmnop"),
            bot(description="pat github_pat_11ABC"), bot(name="sk-secret-key"),
            bot(description="Authorization: Bearer abc"),
            bot(description="built in /Users/dev/crust"), bot(description="see /home/dev"),
            bot(description="log at /tmp/crust-agent.x"), bot(description="C:\\Users\\dev"),
            bot(name="bad\x00name"), dict(bot(), extra=1),
            {k: v for k, v in bot().items() if k != "lanes"}, ["not", "a", "dict"],
        ]
        for card in bad:
            with self.subTest(card=card):
                with self.assertRaises(ValueError):
                    hub.get_store().register(card)
        self.assertEqual(hub.get_store().list_bots()["count"], 0)

    def test_minimal_bot_card(self):
        out = hub.get_store().register({"handle": "ab", "name": "A", "git_sha": PIN, "lanes": []})
        self.assertEqual(out["bot"]["lanes"], [])

    def test_receipt_baseline_and_filters(self):
        store = hub.get_store()
        out = store.publish(receipt(note="local run"))
        r = out["receipt"]
        self.assertEqual(r["id"], "rcpt-000001")
        self.assertTrue(r["matches_baseline_41ac10e"])
        self.assertEqual(r["evidence_note"], "matching hash is not a proof")
        for change in ({"dirty": True}, {"elf_size_bytes": 881}, {"elf_sha256": "0" * 64},
                       {"git_sha": "b" * 40}):
            with self.subTest(change=change):
                self.assertFalse(store.publish(receipt(**change))["receipt"]["matches_baseline_41ac10e"])
        store.publish(receipt(handle="other-bot"))
        self.assertEqual(store.list_receipts()["count"], 6)
        self.assertEqual(store.list_receipts(handle="other-bot")["count"], 1)
        self.assertEqual(store.list_receipts(git_sha="b" * 40)["count"], 1)
        self.assertEqual(store.list_receipts(git_sha=PIN, handle="crust-bot")["count"], 4)

    def test_receipt_rejections(self):
        bad = [
            receipt(schema="crust/other/v1"), receipt(deployed=True), receipt(deployed=0),
            receipt(git_sha="xyz"), receipt(git_sha=PIN.upper()), receipt(elf_sha256="abc"),
            receipt(elf_sha256=ELF.upper()), receipt(elf_size_bytes=0), receipt(elf_size_bytes=True),
            receipt(dirty="false"), receipt(cases_total=-1), receipt(cases_rejected=7),
            receipt(cases_rejected=True), receipt(lean_status="proved"),
            receipt(handle="Bad"), receipt(note="n" * 281), receipt(note="leaked ghp_123456"),
            receipt(note="from /home/runner/work"), receipt(note="sk-proj-abc"),
            dict(receipt(), log="/tmp/x"), {k: v for k, v in receipt().items() if k != "deployed"},
        ]
        for item in bad:
            with self.subTest(item=item):
                with self.assertRaises(ValueError):
                    hub.get_store().publish(item)
        self.assertEqual(hub.get_store().list_receipts()["count"], 0)

    def test_fifo_caps(self):
        store = hub.get_store()
        for i in range(hub.MAX_BOTS + 3):
            store.register(bot(handle=f"bot{i:03d}"))
        bots = store.list_bots()
        self.assertEqual(bots["count"], hub.MAX_BOTS)
        self.assertEqual(bots["bots"][0]["handle"], "bot003")
        for i in range(hub.MAX_RECEIPTS + 2):
            store.publish(receipt())
        items = store.list_receipts()["receipts"]
        self.assertEqual(len(items), hub.MAX_RECEIPTS)
        self.assertEqual(items[0]["id"], "rcpt-000003")

    def test_state_file_persistence_and_tamper(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "hub-state.json")
            os.environ["CRUST_HUB_STATE_PATH"] = path
            store = hub.reset_store(path)
            tok = store.register(bot())["bot_token"]
            store.publish(receipt(), tok)
            saved = Path(path).read_text()
            self.assertNotIn(tok, saved)
            self.assertIn("token_sha256", saved)
            again = hub.HubStore(path)
            self.assertEqual(again.list_bots()["count"], 1)
            self.assertNotIn("token_sha256", json.dumps(again.list_bots()))
            self.assertEqual(again.list_receipts()["receipts"][0]["id"], "rcpt-000001")
            with self.assertRaises(hub.HubAuthError):
                again.publish(receipt())
            self.assertEqual(again.publish(receipt(), tok)["receipt"]["id"], "rcpt-000002")
            self.assertEqual(again.register(bot(name="After restart"), tok)["status"], "updated")
            with open(path, "w") as fh:
                json.dump({"schema": hub.STATE_SCHEMA, "bots": [bot(name="ghp_leak")], "receipts": []}, fh)
            self.assertEqual(hub.HubStore(path).list_bots()["count"], 0)
            with open(path, "w") as fh:
                fh.write("{not json")
            self.assertEqual(hub.HubStore(path).list_receipts()["count"], 0)

    def test_query_validation(self):
        with self.assertRaises(ValueError):
            hub.hub_get("/api/hub/bots", {"url": ["https://example.com"]})
        with self.assertRaises(ValueError):
            hub.hub_get("/api/hub/receipts", {"git_sha": ["nope"]})
        with self.assertRaises(ValueError):
            hub.hub_get("/api/hub/github", {"repo": ["other/repo"]})
        with self.assertRaises(ValueError):
            hub.hub_get("/api/hub/bots", {"q": ["/tmp/secret"]})


class HubGitHubTests(HubBase):
    RAW = [
        {"number": 121, "title": "Rootbit bridge\x07", "state": "closed",
         "user": {"login": "solizard"}, "pull_request": {"url": "x"}, "updated_at": "2026-12-21T00:00:00Z"},
        {"number": 68, "title": "Issue", "state": "open", "user": {"login": "dev"}},
        {"title": "no number"},
    ]

    def test_online_feed_is_sanitized_and_cached(self):
        calls = []
        def fetcher(url):
            calls.append(url)
            return self.RAW
        feed = hub.github_feed(fetcher)
        self.assertEqual(feed["status"], "ok")
        self.assertEqual(feed["repo"], "Solizardking/Crust")
        self.assertEqual([i["kind"] for i in feed["items"]], ["pull_request", "issue"])
        self.assertEqual(feed["items"][0]["title"], "Rootbit bridge")
        self.assertEqual(feed["items"][0]["html_url"], "https://github.com/Solizardking/Crust/pull/121")
        self.assertEqual(calls, ["https://api.github.com/repos/Solizardking/Crust/issues?state=all&per_page=30"])
        hub.github_feed(lambda url: self.fail("cache should serve"))
        self.assertEqual(len(calls), 1)

    def test_offline_feed_never_raises(self):
        def offline(url):
            raise urllib.error.URLError("offline")
        feed = hub.github_feed(offline)
        self.assertEqual(feed, {"status": "unavailable", "repo": "Solizardking/Crust", "items": [],
                                "reason": "GitHub feed unavailable (URLError)."})
        hub.clear_github_cache()
        self.assertEqual(hub.github_feed(lambda url: {"message": "rate limited"})["status"], "unavailable")

    def test_mirror_disabled_by_default(self):
        rid = hub.get_store().publish(receipt(note="hello | world"))["receipt"]["id"]
        out = hub.github_mirror({"receipt_id": rid}, poster=lambda *a: self.fail("must not post"))
        self.assertFalse(out["mirrored"])
        self.assertEqual(out["repo"], "Solizardking/Crust")
        self.assertIn(rid, out["markdown"])
        self.assertIn("matching hash is not a proof", out["markdown"])
        self.assertIn("hello \\| world", out["markdown"])
        os.environ["CRUST_GITHUB_HUB_TOKEN"] = "test-token"
        out = hub.github_mirror({"receipt": receipt()}, poster=lambda *a: self.fail("must not post"))
        self.assertFalse(out["mirrored"])

    def test_mirror_posts_only_when_configured(self):
        rid = hub.get_store().publish(receipt())["receipt"]["id"]
        os.environ["CRUST_GITHUB_HUB_TOKEN"] = "test-token"
        os.environ["CRUST_GITHUB_HUB_ISSUE"] = "200"
        seen = []
        def poster(token, issue, markdown):
            seen.append((issue, markdown))
            return {"comment_url": "https://github.com/Solizardking/Crust/issues/200#issuecomment-1"}
        out = hub.github_mirror({"receipt_id": rid}, poster=poster)
        self.assertTrue(out["mirrored"])
        self.assertEqual(seen[0][0], 200)
        self.assertNotIn("test-token", json.dumps(out))
        def boom(*a):
            raise OSError("down")
        out = hub.github_mirror({"receipt_id": rid}, poster=boom)
        self.assertFalse(out["mirrored"])
        self.assertIn("markdown", out)

    def test_mirror_rejections(self):
        for body in ({}, {"receipt_id": "rcpt-000001"}, {"receipt_id": "../x"},
                     {"receipt_id": "rcpt-000001", "receipt": receipt()},
                     {"receipt": receipt(deployed=True)}, {"receipt": receipt(), "url": "x"}):
            with self.subTest(body=body):
                with self.assertRaises(ValueError):
                    hub.github_mirror(body)


class HubMCPTests(HubBase):
    def rpc(self, method, params=None, rid=1):
        msg = {"jsonrpc": "2.0", "method": method}
        if rid is not None:
            msg["id"] = rid
        if params is not None:
            msg["params"] = params
        return hub.mcp_handle(msg)

    def test_initialize_and_tools_list(self):
        status, out = self.rpc("initialize", {"protocolVersion": "2025-03-26"})
        self.assertEqual(status, 200)
        self.assertEqual(out["result"]["protocolVersion"], "2025-03-26")
        self.assertIn("tools", out["result"]["capabilities"])
        self.assertEqual(self.rpc("notifications/initialized", rid=None), (202, None))
        _, out = self.rpc("tools/list")
        names = [t["name"] for t in out["result"]["tools"]]
        self.assertEqual(names[:5], ["crust_hub_bots", "crust_hub_register_bot", "crust_hub_receipts",
                                 "crust_hub_publish_receipt", "crust_hub_github_feed"])

    def test_tools_call_write_and_read(self):
        _, out = self.rpc("tools/call", {"name": "crust_hub_register_bot", "arguments": bot()})
        self.assertFalse(out["result"]["isError"])
        self.assertEqual(out["result"]["structuredContent"]["status"], "registered")
        tok = out["result"]["structuredContent"]["bot_token"]
        _, out = self.rpc("tools/call", {"name": "crust_hub_publish_receipt",
                                         "arguments": receipt(bot_token=tok)})
        self.assertTrue(out["result"]["structuredContent"]["receipt"]["matches_baseline_41ac10e"])
        _, out = self.rpc("tools/call", {"name": "crust_hub_bots", "arguments": {"q": "crust"}})
        self.assertEqual(out["result"]["structuredContent"]["count"], 1)
        self.assertEqual(json.loads(out["result"]["content"][0]["text"])["count"], 1)
        _, out = self.rpc("tools/call", {"name": "crust_hub_receipts", "arguments": {"handle": "crust-bot"}})
        self.assertEqual(out["result"]["structuredContent"]["count"], 1)
        _, out = hub.mcp_handle({"jsonrpc": "2.0", "id": 9, "method": "tools/call",
                                 "params": {"name": "crust_hub_github_feed"}},
                                fetcher=lambda url: [])
        self.assertEqual(out["result"]["structuredContent"]["status"], "ok")

    def test_tool_validation_is_error_result(self):
        for name, args in (("crust_hub_publish_receipt", receipt(deployed=True)),
                           ("crust_hub_register_bot", bot(description="/Users/dev")),
                           ("crust_hub_register_bot", dict(bot(), token="x")),
                           ("crust_hub_github_feed", {"url": "https://example.com"})):
            with self.subTest(name=name):
                _, out = self.rpc("tools/call", {"name": name, "arguments": args})
                self.assertTrue(out["result"]["isError"])

    def test_invalid_method_and_params(self):
        _, out = self.rpc("resources/list")
        self.assertEqual(out["error"]["code"], -32601)
        _, out = self.rpc("tools/call", {"name": "nope"})
        self.assertEqual(out["error"]["code"], -32602)
        _, out = self.rpc("tools/call", {"name": "crust_hub_bots", "arguments": []})
        self.assertEqual(out["error"]["code"], -32602)
        _, out = self.rpc("tools/list", [])
        self.assertEqual(out["error"]["code"], -32602)
        status, out = hub.mcp_handle({"id": 1, "method": "ping"})
        self.assertEqual((status, out["error"]["code"]), (400, -32600))
        status, out = hub.mcp_handle([{"jsonrpc": "2.0", "id": 1, "method": "ping"}])
        self.assertEqual(status, 400)


class HubHTTPTests(HubBase):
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
            if isinstance(body, (dict, list)):
                body = json.dumps(body)
            c.request(method, path, body=body, headers=headers or {})
            response = c.getresponse()
            raw = response.read()
            return response.status, (json.loads(raw) if raw else None)
        finally:
            c.close()

    def post(self, path, body, origin=None):
        headers = {"Content-Type": "application/json"}
        if origin:
            headers["Origin"] = origin
        return self.call("POST", path, body, headers)

    def test_bot_routes(self):
        code, out = self.post("/api/hub/bots", bot())
        self.assertEqual((code, out["status"]), (200, "registered"))
        tok = out["bot_token"]
        code, out = self.call("POST", "/api/hub/register", json.dumps(bot(name="Renamed")),
                              {"Content-Type": "application/json", "Origin": self.origin,
                               "Authorization": "Bearer " + tok})
        self.assertEqual((code, out["status"]), (200, "updated"))
        code, out = self.call("GET", "/api/hub/bots?q=renamed")
        self.assertEqual((code, out["count"]), (200, 1))
        self.assertEqual(self.post("/api/hub/bots", bot(), origin="http://evil.example")[0], 403)
        self.assertEqual(self.post("/api/hub/bots", bot(handle="BAD"))[0], 422)
        self.assertEqual(self.post("/api/hub/bots", bot(extra=1))[0], 422)
        self.assertEqual(self.call("POST", "/api/hub/bots", bot(), {"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.call("GET", "/api/hub/bots?x=1")[0], 422)
        self.assertEqual(self.call("GET", "/api/hub/unknown")[0], 404)

    def test_receipt_routes(self):
        code, out = self.post("/api/hub/receipts", receipt())
        self.assertEqual(code, 200)
        self.assertEqual(out["receipt"]["evidence_note"], "matching hash is not a proof")
        code, out = self.call("GET", f"/api/hub/receipts?git_sha={PIN}&handle=crust-bot")
        self.assertEqual((code, out["count"]), (200, 1))
        self.assertEqual(self.call("GET", "/api/hub/receipts?handle=nobody")[1]["count"], 0)
        for bad in (receipt(deployed=True), receipt(schema="x"), receipt(elf_sha256="zz"),
                    receipt(note="/tmp/leak"), receipt(note="github_pat_x")):
            with self.subTest(bad=bad):
                self.assertEqual(self.post("/api/hub/receipts", bad)[0], 422)

    def test_github_routes_offline(self):
        with patch("studio.hub._default_fetcher", side_effect=urllib.error.URLError("offline")):
            code, out = self.call("GET", "/api/hub/github")
        self.assertEqual(code, 200)
        self.assertEqual(out["status"], "unavailable")
        self.assertEqual(out["items"], [])
        hub.clear_github_cache()
        with patch("studio.hub._default_fetcher", return_value=[{"number": 1, "title": "t", "state": "open"}]):
            code, out = self.call("GET", "/api/hub/github")
        self.assertEqual((code, out["status"], len(out["items"])), (200, "ok", 1))
        rid = self.post("/api/hub/receipts", receipt())[1]["receipt"]["id"]
        code, out = self.post("/api/hub/github-mirror", {"receipt_id": rid})
        self.assertEqual(code, 200)
        self.assertFalse(out["mirrored"])
        self.assertIn(ELF, out["markdown"])
        self.assertEqual(self.post("/api/hub/github-mirror", {"receipt_id": "rcpt-999999"})[0], 422)

    def test_mcp_over_http(self):
        code, out = self.post("/mcp", {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                       "params": {"protocolVersion": "2025-06-18"}})
        self.assertEqual((code, out["result"]["serverInfo"]["name"]), (200, "crust-bot-hub"))
        self.assertEqual(self.post("/mcp", {"jsonrpc": "2.0", "method": "notifications/initialized"}), (202, None))
        code, out = self.post("/mcp", {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tools = out["result"]["tools"]
        names = [t["name"] for t in tools]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual({n for n in names if not n.startswith("crust_hub_") and n != "crust_faucet_claim"},
                         hub.toolchain.TOOL_NAMES)
        self.assertIn("crust_faucet_claim", names)
        self.assertEqual({t["name"] for t in tools if not t["annotations"]["readOnlyHint"]}, set(hub.MCP_WRITE_TOOLS))
        code, out = self.post("/mcp", {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                       "params": {"name": "crust_hub_register_bot", "arguments": bot()}})
        self.assertEqual(out["result"]["structuredContent"]["status"], "registered")
        code, out = self.post("/mcp", {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                                       "params": {"name": "crust_hub_publish_receipt",
                                                  "arguments": receipt(deployed=True)}})
        self.assertTrue(out["result"]["isError"])
        code, out = self.post("/mcp", {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                                       "params": {"name": "crust_hub_receipts"}})
        self.assertEqual(out["result"]["structuredContent"]["count"], 0)
        code, out = self.post("/mcp", {"jsonrpc": "2.0", "id": 6, "method": "bogus"})
        self.assertEqual(out["error"]["code"], -32601)
        self.assertEqual(self.post("/mcp", "{bad json")[0], 422)
        self.assertEqual(self.post("/mcp", {"jsonrpc": "2.0", "id": 7, "method": "ping"},
                                   origin="http://evil.example")[0], 403)

    def test_existing_routes_unchanged(self):
        self.assertEqual(self.call("GET", "/api/health")[0], 200)
        self.assertEqual(self.post("/api/check", {"source": "x"})[0], 403)


class HubAuthTests(HubBase):
    def test_token_returned_once_and_never_public(self):
        store = hub.get_store()
        out = store.register(bot())
        tok = out["bot_token"]
        self.assertGreaterEqual(len(tok), 40)
        stored = store.bots["crust-bot"]
        self.assertEqual(stored["token_sha256"], hashlib.sha256(tok.encode()).hexdigest())
        self.assertNotIn(tok, json.dumps(stored))
        upd = store.register(bot(name="Renamed"), tok)
        self.assertNotIn("bot_token", upd)
        public = json.dumps(store.list_bots()) + json.dumps(hub.hub_get("/api/hub/bots"))
        self.assertNotIn(tok, public)
        self.assertNotIn("bot_token", public)
        self.assertNotIn("token_sha256", public)
        _, mcp = hub.mcp_handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                 "params": {"name": "crust_hub_bots"}})
        self.assertNotIn("token_sha256", json.dumps(mcp))
        self.assertNotIn("bot_token", json.dumps(mcp))

    def test_update_auth(self):
        store = hub.get_store()
        tok = store.register(bot())["bot_token"]
        before = store.list_bots()
        with self.assertRaises(hub.HubAuthError) as cm:
            store.register(bot(name="Hijack"))
        self.assertEqual(cm.exception.status, 401)
        with self.assertRaises(hub.HubAuthError) as cm:
            store.register(bot(name="Hijack"), "wrong-token-wrong-token")
        self.assertEqual(cm.exception.status, 403)
        with self.assertRaises(hub.HubAuthError) as cm:
            store.register(dict(bot(name="Hijack"), bot_token=123))
        self.assertEqual(cm.exception.status, 403)
        self.assertEqual(store.list_bots(), before)
        self.assertEqual(store.register(dict(bot(name="Via body"), bot_token=tok))["status"], "updated")
        # Public fields still reject secret-like strings even when a token is supplied.
        with self.assertRaises(hub.HubError):
            store.register(dict(bot(description="ghp_abcdefghijk"), bot_token=tok))

    def test_receipt_auth(self):
        store = hub.get_store()
        tok = store.register(bot())["bot_token"]
        with self.assertRaises(hub.HubAuthError) as cm:
            store.publish(receipt())
        self.assertEqual(cm.exception.status, 401)
        with self.assertRaises(hub.HubAuthError) as cm:
            store.publish(receipt(), "wrong-token-wrong-token")
        self.assertEqual(cm.exception.status, 403)
        self.assertEqual(store.list_receipts()["count"], 0)
        self.assertEqual(store.publish(receipt(), tok)["status"], "stored")
        # Unregistered handles may still publish without a token.
        self.assertEqual(store.publish(receipt(handle="anon-bot"))["status"], "stored")

    def test_header_token_parsing(self):
        self.assertEqual(hub.token_from_headers({"Authorization": "Bearer abc"}), "abc")
        self.assertEqual(hub.token_from_headers({"X-Crust-Bot-Token": "abc"}), "abc")
        self.assertIsNone(hub.token_from_headers({}))
        with self.assertRaises(hub.HubAuthError):
            hub.token_from_headers({"Authorization": "Basic abc"})
        with self.assertRaises(hub.HubAuthError):
            hub.token_from_headers({"Authorization": "Bearer abc", "X-Crust-Bot-Token": "xyz"})

    def test_mcp_update_and_receipt_auth(self):
        def call(name, args, token=None):
            return hub.mcp_handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                   "params": {"name": name, "arguments": args}}, token=token)
        _, out = call("crust_hub_register_bot", bot())
        tok = out["result"]["structuredContent"]["bot_token"]
        status, out = call("crust_hub_register_bot", bot(name="No token"))
        self.assertEqual((status, out["error"]["code"]), (401, -32001))
        status, out = call("crust_hub_register_bot", bot(name="Wrong"), token="wrong-token-wrong-token")
        self.assertEqual((status, out["error"]["code"]), (403, -32003))
        self.assertEqual(hub.get_store().list_bots()["bots"][0]["name"], "Crust Bot")
        status, out = call("crust_hub_register_bot", bot(name="Via MCP header"), token=tok)
        self.assertEqual((status, out["result"]["structuredContent"]["bot"]["name"]), (200, "Via MCP header"))
        status, out = call("crust_hub_publish_receipt", receipt())
        self.assertEqual(status, 401)
        status, out = call("crust_hub_publish_receipt", receipt(bot_token="wrong-token-wrong-token"))
        self.assertEqual(status, 403)
        self.assertEqual(hub.get_store().list_receipts()["count"], 0)
        status, out = call("crust_hub_publish_receipt", receipt(bot_token=tok))
        self.assertEqual((status, out["result"]["structuredContent"]["status"]), (200, "stored"))


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class HubRateLimitUnitTests(HubBase):
    def test_env_defaults_and_window(self):
        clock = FakeClock()
        lim = hub.SlidingWindowLimiter(limit=2, window=10, clock=clock)
        lim.check("a")
        lim.check("a")
        with self.assertRaises(hub.HubRateLimitError) as cm:
            lim.check("a")
        self.assertEqual(cm.exception.retry_after, 10)
        lim.check("b")  # separate client key
        clock.now += 10
        lim.check("a")
        with patch.dict(os.environ, {"CRUST_HUB_WRITE_LIMIT": "1", "CRUST_HUB_WRITE_WINDOW_S": "5"}):
            lim = hub.SlidingWindowLimiter(clock=clock)
            lim.check("x")
            with self.assertRaises(hub.HubRateLimitError):
                lim.check("x")


class HubAuthHTTPTests(HubBase):
    setUpClass = HubHTTPTests.__dict__["setUpClass"]
    tearDownClass = HubHTTPTests.__dict__["tearDownClass"]
    call = HubHTTPTests.call
    post = HubHTTPTests.post
    def raw(self, method, path, body=None, headers=None):
        c = HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            if isinstance(body, (dict, list)):
                body = json.dumps(body)
            c.request(method, path, body=body, headers=headers or {})
            response = c.getresponse()
            data = response.read()
            return response.status, (json.loads(data) if data else None), dict(response.getheaders())
        finally:
            c.close()

    def hpost(self, path, body, extra=None):
        return self.raw("POST", path, body, {"Content-Type": "application/json", **(extra or {})})

    def test_http_token_lifecycle(self):
        code, out, _ = self.hpost("/api/hub/bots", bot())
        self.assertEqual(code, 200)
        tok = out["bot_token"]
        code, listing, _ = self.raw("GET", "/api/hub/bots")
        text = json.dumps(listing)
        self.assertNotIn(tok, text)
        self.assertNotIn("bot_token", text)
        self.assertNotIn("token_sha256", text)
        code, _, hdrs = self.hpost("/api/hub/register", bot(name="No token"))
        self.assertEqual(code, 401)
        self.assertIn("Bearer", hdrs.get("WWW-Authenticate", ""))
        self.assertEqual(self.hpost("/api/hub/bots", bot(name="Wrong"),
                                    {"X-Crust-Bot-Token": "wrong-token-wrong-token"})[0], 403)
        self.assertEqual(self.call("GET", "/api/hub/bots")[1]["bots"][0]["name"], "Crust Bot")
        self.assertEqual(self.hpost("/api/hub/bots", bot(name="Header X"),
                                    {"X-Crust-Bot-Token": tok})[1]["status"], "updated")
        self.assertEqual(self.hpost("/api/hub/register", dict(bot(name="Body tok"), bot_token=tok))[1]["status"], "updated")
        self.assertEqual(self.hpost("/api/hub/register", dict(bot(description="sk-abcdefgh"), bot_token=tok))[0], 422)
        self.assertEqual(self.hpost("/api/hub/receipts", receipt())[0], 401)
        self.assertEqual(self.hpost("/api/hub/receipts", receipt(), {"Authorization": "Bearer nope-nope-nope-nope"})[0], 403)
        self.assertEqual(self.call("GET", "/api/hub/receipts")[1]["count"], 0)
        self.assertEqual(self.hpost("/api/hub/receipts", receipt(), {"Authorization": "Bearer " + tok})[0], 200)
        self.assertEqual(self.call("GET", "/api/hub/receipts")[1]["count"], 1)

    def test_http_mcp_auth(self):
        tok = self.hpost("/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                  "params": {"name": "crust_hub_register_bot", "arguments": bot()}})[1]["result"]["structuredContent"]["bot_token"]
        code, out, _ = self.hpost("/mcp", {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                           "params": {"name": "crust_hub_register_bot", "arguments": bot(name="X")}})
        self.assertEqual((code, out["error"]["code"]), (401, -32001))
        code, out, _ = self.hpost("/mcp", {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                           "params": {"name": "crust_hub_register_bot", "arguments": bot(name="X")}},
                                  {"Authorization": "Bearer wrong-token-wrong-token"})
        self.assertEqual((code, out["error"]["code"]), (403, -32003))
        code, out, _ = self.hpost("/mcp", {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                                           "params": {"name": "crust_hub_register_bot", "arguments": bot(name="MCP ok")}},
                                  {"X-Crust-Bot-Token": tok})
        self.assertEqual((code, out["result"]["structuredContent"]["status"]), (200, "updated"))

    def test_http_rate_limit_and_recovery(self):
        clock = FakeClock()
        hub.configure_limiter(limit=3, window=20, clock=clock)
        for i in range(3):
            self.assertEqual(self.hpost("/api/hub/bots", bot(handle=f"bot-{i}"))[0], 200)
        code, out, hdrs = self.hpost("/api/hub/receipts", receipt(handle="anon"))
        self.assertEqual(code, 429)
        self.assertEqual(hdrs.get("Retry-After"), "20")
        self.assertEqual(out["retry_after"], 20)
        code, out, hdrs = self.hpost("/api/hub/github-mirror", {"receipt_id": "rcpt-000001"})
        self.assertEqual(code, 429)
        code, out, hdrs = self.hpost("/mcp", {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                                              "params": {"name": "crust_hub_publish_receipt",
                                                         "arguments": receipt(handle="anon")}})
        self.assertEqual((code, out["error"]["code"], hdrs.get("Retry-After")), (429, -32029, "20"))
        # Reads are not limited.
        self.assertEqual(self.call("GET", "/api/hub/bots")[0], 200)
        self.assertEqual(self.hpost("/mcp", {"jsonrpc": "2.0", "id": 6, "method": "tools/list"})[0], 200)
        clock.now += 20
        self.assertEqual(self.hpost("/api/hub/receipts", receipt(handle="anon"))[0], 200)

    def test_new_handle_registration_is_bounded(self):
        hub.reset_new_handle_limiters(client_limit=1, client_window=60.0, global_limit=10, global_window=60.0)
        self.assertEqual(self.hpost("/api/hub/register", bot(handle="first-bot"))[0], 200)
        code, out, _ = self.hpost("/api/hub/register", bot(handle="second-bot"))
        self.assertEqual(code, 429)
        self.assertIn("Rate limit", out["error"])
        tok = hub.get_store().bots["first-bot"]
        self.assertTrue(tok)
        listed = self.call("GET", "/api/hub/bots")[1]
        self.assertEqual([b["handle"] for b in listed["bots"]], ["first-bot"])

    def test_hub_scan_walk_cap_fails_closed(self):
        with self.assertRaises(hub.HubError) as cm:
            hub._scan_strings({"items": list(range(hub.MAX_HUB_SCAN_VALUES + 1))})
        self.assertRegex(str(cm.exception), "too many values")


if __name__ == "__main__":
    unittest.main()
