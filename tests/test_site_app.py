"""crust.trade sign-in, Clawd and the terminal. Every provider here is a stand-in; nothing leaves the machine."""
import io
import json
import os
import unittest
import urllib.error
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from e2b_runtime import build_computer
from studio import hub, site_agent, site_app
from tests.test_crust_trade import HostRoutingTests as Routing

KEYS = {"OPENROUTER_API_KEY": "or-secret-1", "XAI_API_KEY": "xai-secret-2", "OPENAI_API_KEY": "oa-secret-3",
        "E2B_API_KEY": "e2b-secret-4", "BROWSERUSE_API_KEY": "bu-secret-5", "HELIUS_API_KEY": "he-secret-6",
        "GITHUB_CLIENT_ID": "client", "GITHUB_CLIENT_SECRET": "gh-secret-7"}
ASK = [{"role": "user", "text": "Where do I start?"}]
OPEN = {"live": True, "as_of": "", "payout_deadline": "", "counts": {}, "slots": []}
GOOD = site_agent.example("agent_budget")


def sse(*events):
    return io.BytesIO(b"".join(b"data: " + json.dumps(e).encode() + b"\n\n" for e in events) + b"data: [DONE]\n\n")


def answer(text):
    return sse({"type": "response.output_text.delta", "delta": text}, {"type": "response.completed", "response": {"output": []}})


def call(name, **args):
    item = {"type": "function_call", "name": name, "call_id": "c1", "arguments": json.dumps(args)}
    return sse({"type": "response.completed", "response": {"output": [item]}})


class Case(unittest.TestCase):
    def setUp(self):
        wide = lambda: hub.SlidingWindowLimiter(1000, 60.0)
        for patcher in (patch.dict(os.environ, KEYS), patch.object(site_agent, "bounties", lambda: OPEN),
                        *(patch.object(site_agent, n, (wide(),)) for n in ("FREE_LIMITS", "TERMINAL_LIMITS")),
                        *(patch.object(site_agent, n, wide()) for n in ("FREE_TOTAL", "TERMINAL_TOTAL", "BROWSER_LIMIT", "BROWSER_TOTAL")),
                        *(patch.object(site_app, n, wide()) for n in ("RUN_LIMIT", "READ_LIMIT", "COMPUTER_LIMIT", "COMPUTER_TOTAL", "EXEC_LIMIT")),
                        patch.object(site_app, "_SESSIONS", {})):
            patcher.start()
            self.addCleanup(patcher.stop)

    def clean(self, text):
        for value in KEYS.values():
            if value != "client":
                self.assertNotIn(value, str(text))


class AgentTests(Case):
    def test_secrets_are_refused_before_any_provider(self):
        def never(*a):
            self.fail("sent to a provider")
        for text in ("5" * 88, "xai-" + "a" * 30, "my phrase: " + "apple river stone " * 4, "[" + ", ".join(["12"] * 64) + "]"):
            with self.subTest(text=text[:12]), self.assertRaisesRegex(ValueError, "not sent anywhere"):
                site_agent.free_reply([{"role": "user", "text": text}], "a", never)
        with self.assertRaisesRegex(ValueError, "not sent anywhere"):
            site_agent.terminal_reply(ASK, "a", None, "// " + "5" * 88, never)

    def test_free_reply_has_no_tools_and_hides_provider_errors(self):
        sent = []

        def post(url, body, headers, *rest):
            sent.append((url, body))
            return sse({"choices": [{"delta": {"content": "Hi"}}]})
        self.assertEqual(list(site_agent.free_reply(ASK, "a", post)), [{"text": "Hi"}, {"done": True}])
        self.assertEqual(sent[0][0], site_agent.OPENROUTER_URL)
        self.assertNotIn("tools", sent[0][1])
        self.clean(sent[0][1])

        def broken(url, *rest):
            raise urllib.error.HTTPError(url, 401, "bad key or-secret-1", {}, None)
        out = list(site_agent.free_reply(ASK, "a", broken))
        self.assertIn("error", out[0])
        self.clean(out)

    def test_limits(self):
        with patch.object(site_agent, "FREE_LIMITS", (hub.SlidingWindowLimiter(1, 60.0),)):
            list(site_agent.free_reply(ASK, "a", lambda *a: sse()))
            with self.assertRaises(hub.HubRateLimitError):
                site_agent.free_reply(ASK, "a", lambda *a: sse())
            list(site_agent.free_reply(ASK, "b", lambda *a: sse()))
        with patch.object(site_agent, "TERMINAL_TOTAL", hub.SlidingWindowLimiter(1, 60.0)):
            list(site_agent.terminal_reply(ASK, "a", post=lambda *a: answer("x")))
            with self.assertRaises(site_agent.Unavailable):
                site_agent.terminal_reply(ASK, "b", post=lambda *a: answer("x"))

    def test_openai_answers_only_when_grok_said_nothing(self):
        def down(url, *rest):
            if url == site_agent.XAI_URL:
                raise OSError("down")
            return answer("from openai")
        self.assertEqual(list(site_agent.terminal_reply(ASK, "a", post=down)),
                         [{"text": "from openai"}, {"done": True, "model": "OpenAI"}])

        def half(url, *rest):
            self.assertEqual(url, site_agent.XAI_URL)
            return sse({"type": "response.output_text.delta", "delta": "half"})
        self.assertEqual(list(site_agent.terminal_reply(ASK, "a", post=half)),
                         [{"text": "half"}, {"error": "Grok did not answer."}])

    def test_terminal_tools(self):
        for source, verdict in ((GOOD, ": PROVED"), ("nonsense", "Error: ")):
            replies, bodies = [call("crust_prove", source=source), answer("done")], []

            def post(url, body, *rest):
                bodies.append(json.loads(json.dumps(body)))
                return replies.pop(0)
            events = list(site_agent.terminal_reply(ASK, "a", post=post))
            self.assertIn(verdict, [e for e in events if "output" in e][0]["output"])
            self.assertEqual(bodies[1]["input"][-1]["type"], "function_call_output")
            self.assertNotIn("computer_run", [t.get("name") for t in bodies[0]["tools"]])
            self.assertFalse(bodies[0]["store"])
        seen, replies = [], [call("computer_run", command="crust --version"), answer("done")]
        list(site_agent.terminal_reply(ASK, "a", lambda c: seen.append(c) or {"exit_code": 0, "stdout": "ok", "stderr": ""},
                                       post=lambda *a: replies.pop(0)))
        self.assertEqual(seen, ["crust --version"])

    def test_tool_rounds_end(self):
        events = list(site_agent.terminal_reply(ASK, "a", post=lambda *a: call("search_docs", query="proof")))
        self.assertIn("used all its steps", events[-1]["error"])

    def test_web_browser_is_capped_and_signed_out(self):
        sent = []

        def post(url, body, *rest):
            sent.append(body)
            return io.BytesIO(b'{"id": "run-12345678"}')
        text = site_agent.browse("Find the price", "https://example.com", "a", post,
                                 lambda url: {"status": "completed", "result": "42"}, 5)
        self.assertEqual(text, "42")
        self.assertEqual(sent[0]["maxCostUsd"], 0.25)
        self.assertIs(sent[0]["browserSettings"]["solveCaptchas"], False)
        self.assertIs(sent[0]["agentmail"], False)
        for bad in ("http://example.com", "https://localhost", "https://a:b@example.com", "file:///etc/passwd"):
            with self.assertRaises(ValueError):
                site_agent.browse("Find the price", bad, "a", post)

    def test_owner_documents_stay_out_of_answers(self):
        for query in ("payout wallet setup", "bounty payout workflow secret", "ip protection trademark"):
            for row in site_agent.search_docs(query, 20):
                self.assertNotIn(row["source"].rsplit("/", 1)[-1], site_agent.OWNER_DOCS)


class AccountTests(Case):
    def test_state_must_match_and_the_token_is_dropped(self):
        def github(url, data, token=""):
            return {"access_token": "gho_private"} if data else {"login": "someone", "id": 7}
        url, state = site_app.login_url()
        query = parse_qs(urlparse(url).query)
        self.assertEqual((query["scope"], query["state"]), (["read:user"], [state]))
        self.clean(url)
        for bad in (("c", "other", state), ("c", state, None), ("", state, state)):
            with self.assertRaises(ValueError):
                site_app.finish_login(*bad, github)
        sid = site_app.finish_login("c", state, state, github)
        self.assertEqual(site_app.need(site_app.person(sid)), "github:7")
        self.assertNotIn("gho_private", str(site_app._SESSIONS))
        site_app.sign_out(sid)
        self.assertIsNone(site_app.person(sid))
        with self.assertRaises(ValueError):
            site_app.finish_login("c", state, state, lambda *a: {})

    def test_balance(self):
        self.assertEqual(site_app.balance("1" * 32, lambda url, a: 1_500_000_000)["devnet"], "1.5")

        def leak(url, address):
            raise OSError(url)
        out = site_app.balance("1" * 32, leak)
        self.assertEqual((out["mainnet"], out["devnet"]), (None, None))
        self.clean(out)
        with self.assertRaises(ValueError):
            site_app.balance("0x1")


class RouteTests(Case):
    setUpClass, tearDownClass, call = classmethod(Routing.setUpClass.__func__), classmethod(Routing.tearDownClass.__func__), Routing.call

    def signed_in(self, number=7):
        site_app._SESSIONS[f"sid{number}"] = {"login": f"user{number}", "id": number, "until": 9e12}
        return {"Cookie": f"__Host-crust_site=sid{number}", "Origin": "https://crust.trade"}

    def test_paid_routes_need_github(self):
        for path, body in (("/api/site/clawd", {"messages": ASK}), ("/api/site/run", {"op": "check", "source": GOOD}),
                           ("/api/site/computer", {"action": "start"})):
            for headers in ({}, {"Cookie": "__Host-crust_site=wrong"}, {"Cookie": "crust_site=sid7"}):
                self.signed_in()
                status, reply, _ = self.call("crust.trade", path, "POST", body, Origin="https://crust.trade", **headers)
                self.assertEqual((status, json.loads(reply)["sign_in"]), (401, True))

    def test_signed_in_program(self):
        status, reply, _ = self.call("crust.trade", "/api/site/run", "POST", {"op": "program", "source": GOOD}, **self.signed_in())
        self.assertEqual(status, 200, reply)
        self.assertIn("agent_budget: PROVED. 9 of 9 rules", json.loads(reply)["output"])
        for source, text in ((GOOD, "OK."), (GOOD.replace("u64", "nope", 1), "source.crust:")):
            reply = self.call("crust.trade", "/api/site/run", "POST", {"op": "check", "source": source}, **self.signed_in())[1]
            self.assertTrue(json.loads(reply)["output"].startswith(text), reply)
        status, _, _ = self.call("crust.trade", "/api/site/run", "POST", {"op": "nope", "source": GOOD}, **self.signed_in())
        self.assertEqual(status, 422)

    def test_other_sites_cannot_post(self):
        headers = dict(self.signed_in(), Origin="https://evil.example")
        for path in site_app.ROUTES_POST:
            self.assertEqual(self.call("crust.trade", path, "POST", {}, **headers)[0], 403)
            for host in ("studio.crust.trade", "install.crust.trade"):
                self.assertNotEqual(self.call(host, path, "POST", {"messages": ASK})[0], 200)

    def test_login_round_trip(self):
        status, _, headers = self.call("crust.trade", "/oauth/login")
        self.assertEqual(status, 302)
        cookie = headers["Set-Cookie"]
        for part in ("__Host-crust_state=", "HttpOnly", "Secure", "SameSite=Lax"):
            self.assertIn(part, cookie)
        state = parse_qs(urlparse(headers["Location"]).query)["state"][0]
        fake = lambda url, data, token="": {"access_token": "t"} if data else {"login": "someone", "id": 9}
        with patch.object(site_app.finish_login, "__defaults__", (fake,)):
            status, _, headers = self.call("crust.trade", f"/oauth/redirect?code=c&state={state}", Cookie=cookie.split(";")[0])
            self.assertEqual((status, headers["Location"]), (302, "/terminal"))
            sid = headers.get_all("Set-Cookie")[0].split(";")[0]
            self.assertEqual(json.loads(self.call("crust.trade", "/api/site/me", Cookie=sid)[1])["login"], "someone")
            headers = self.call("crust.trade", f"/oauth/redirect?code=c&state={state}")[2]
            self.assertEqual(headers["Location"], "/terminal?sign-in=failed")

    def test_me_names_features_and_no_values(self):
        status, reply, _ = self.call("crust.trade", "/api/site/me")
        self.assertEqual((status, json.loads(reply)["features"]["computer"]), (200, True))
        self.clean(reply)

    def test_ask_streams_without_sign_in(self):
        with patch.object(site_agent, "_free_stream", lambda *a: (e for e in ({"text": "Hi"}, {"done": True}))):
            status, reply, headers = self.call("crust.trade", "/api/site/ask", "POST", {"messages": ASK}, Origin="https://crust.trade")
        self.assertEqual((status, [json.loads(x) for x in reply.splitlines()]), (200, [{"text": "Hi"}, {"done": True}]))
        self.assertIn("ndjson", headers["Content-Type"])

    def test_terminal_page_may_frame_only_the_computer(self):
        status, _, headers = self.call("crust.trade", "/terminal")
        self.assertEqual(status, 200)
        self.assertIn("frame-src https://*.e2b.app https://*.e2b.dev;", headers["Content-Security-Policy"])
        self.assertNotIn("frame-src", self.call("crust.trade", "/")[2]["Content-Security-Policy"])

    def test_computers_are_private_and_one_each(self):
        from e2b_runtime import controller as c
        made = []

        class Machine:
            def __init__(self, owner):
                self.sandbox_id, self.owner = f"box-{owner}", owner
                self.created_at, self.timeout_s = __import__("time").time(), 900

            def to_dict(self):
                return {"sandbox_id": self.sandbox_id, "stream_url": "https://6080-x.e2b.app/", "created_at": self.created_at,
                        "timeout_s": self.timeout_s}

        def start(timeout, initial_url, owner_id):
            made.append((owner_id, timeout))
            c._SESSIONS[(owner_id, f"box-{owner_id}")] = Machine(owner_id)
            return c._SESSIONS[(owner_id, f"box-{owner_id}")].to_dict()
        with patch.object(c, "_SESSIONS", {}), patch.object(c, "start_computer", start):
            self.assertTrue(site_app.computer({"action": "start"}, "github:1")["on"])
            self.assertTrue(site_app.computer({"action": "start"}, "github:1")["on"])
            self.assertEqual(made, [("github:1", 900)])
            self.assertEqual(site_app.computer({"action": "status"}, "github:2"), {"on": False})
            for action in ("exec", "push", "stop"):
                with self.assertRaisesRegex(ValueError, "computer is off"):
                    site_app.computer({"action": action, "command": "id"}, "github:2")
            with patch.object(site_app, "MAX_COMPUTERS", 1), self.assertRaises(site_agent.Unavailable):
                site_app.computer({"action": "start"}, "github:2")


class TemplateTests(unittest.TestCase):
    def test_the_build_checks_the_binary_and_the_proof(self):
        install, prove = build_computer.commands("a" * 64)
        self.assertIn("sha256sum -c", install)
        self.assertIn("crust program my_program.crust", prove)
        with self.assertRaises(ValueError):
            build_computer.commands("'; rm -rf /")


if __name__ == "__main__":
    unittest.main()
