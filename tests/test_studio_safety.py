"""Studio's own rules: no keys, read-only mainnet, a confined compiler, verified networks, honest evidence."""
import base64
import http.client
import json
import os
import re
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from http.server import ThreadingHTTPServer

from crustcli import solana_ops as ops
from studio import __main__ as server, evidence, hub, sandbox
from studio.playground import build, deploy_plan

ROOT = Path(__file__).resolve().parents[1]
HELLO = (ROOT / "native/examples/hello.crust").read_text(encoding="utf-8")
FINANCE = (ROOT / "native/examples/finance_amm.crust").read_text(encoding="utf-8")
KEY = [7] * 64


def genesis(answer):
    def call(cluster, method, params=None, rpc_url_override=None, timeout=12):
        if isinstance(answer, Exception):
            raise answer
        return answer if method == "getGenesisHash" else {"absoluteSlot": 5}
    return patch.object(ops, "rpc_call", side_effect=call)


class Server(unittest.TestCase):
    def setUp(self):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.LocalHandler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        for name in ("BUILD_LIMITER", "MACHINE_LIMITER"):
            p = patch.object(server, name, hub.SlidingWindowLimiter(5, 60.0))
            p.start()
            self.addCleanup(p.stop)

    def post(self, path, body):
        port = self.httpd.server_port
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
        c.request("POST", path, json.dumps(body), {"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}"})
        r = c.getresponse()
        return r.status, json.loads(r.read())


class Keys(Server):
    def test_the_server_no_longer_makes_keys(self):
        self.assertEqual(self.post("/api/solana/keygen", {})[0], 404)

    def test_requests_that_carry_a_key_are_refused_without_echoing_it(self):
        for body in ({"keypair": KEY}, {"program_keypair": json.dumps(KEY)}, {"x": {"y": KEY}}, {"note": json.dumps(KEY)},
                     {"secret_key": "abc"}, {"mnemonic": "word " * 12}, {"list": [KEY[:32]]},
                     {"note": "  [ " + " , ".join(["7"] * 64) + " ] "},
                     {"pq_secret_key": "abc"}, {"bunker_secret": "abc"}):
            code, answer = self.post("/api/solana/balance", dict(body, cluster="devnet", pubkey="1" * 32))
            self.assertEqual(code, 422, body)
            self.assertRegex(answer["error"], "key")
            self.assertNotIn("7, 7", json.dumps(answer))

    def test_ordinary_marker_substrings_are_accepted_before_dispatch(self):
        source = HELLO + "\n// risk-free example\n"
        code, answer = self.post("/api/check", {"source": source})
        self.assertEqual(code, 200, answer)
        self.assertEqual(answer["status"], "type_checked")
        code, answer = self.post("/api/github/scaffold", {"name": "task-runner", "source": HELLO})
        self.assertEqual(code, 200, answer)
        self.assertEqual(answer["status"], "scaffolded")
        self.assertEqual(answer["name"], "task-runner")

    def test_token_shaped_secrets_are_refused_on_ordinary_routes(self):
        token = "sk-" + "A" * 24
        code, answer = self.post("/api/check", {"source": HELLO + "\n// " + token + "\n"})
        self.assertEqual(code, 422)
        self.assertRegex(answer["error"], "key")
        self.assertNotIn(token, json.dumps(answer))
        code, answer = self.post("/api/github/scaffold", {"name": "ghp_" + "B" * 36, "source": HELLO})
        self.assertEqual(code, 422)
        self.assertRegex(answer["error"], "key")

    def test_the_page_has_no_place_for_a_key(self):
        page = (ROOT / "studio/index.html").read_text(encoding="utf-8")
        script = (ROOT / "studio/studio.js").read_text(encoding="utf-8")
        for text in (page, script):
            self.assertNotRegex(text, r"pg-keypair|pg-keygen|secret_key|keygen|confirm_mainnet")
        ids = set(re.findall(r'\bid="([^"]+)"', page))
        optional = {"hero-wallet-btn"}                      # the script checks that it exists
        self.assertEqual(set(re.findall(r'\$\("([^"]+)"\)', script)) - ids - optional, set())


class Machines(Server):
    STARTS = (("/api/e2b/computer/start", {}), ("/api/e2b/run", {"operation": "compile"}), ("/api/e2b/test-template", {}),
              ("/api/e2b/interpreter", {"code": "1"}), ("/api/trigger/dispatch", {"task_id": "t"}),
              ("/api/clawd/prove", {"source": HELLO}), ("/api/clawd/prove", {"source": HELLO, "mode": "e2b-lean"}),
              ("/api/solana/rehearsal", {"kind": "transfer", "use_e2b": True}))
    USES = (("/api/e2b/computer/exec", {"sandbox_id": "s", "command": "id"}), ("/api/e2b/computer/screenshot", {"sandbox_id": "s"}),
            ("/api/e2b/computer/stop", {"sandbox_id": "s"}), ("/api/trigger/status", {"run_id": "r"}))

    def setUp(self):
        super().setUp()
        self.httpd.public_mode = True
        self.ran = []
        for name, value in (("dispatch", lambda path, body: self.ran.append((path, body)) or {"ok": True}),
                            ("oauth_config", lambda: {"configured": True}), ("get_oauth_session", self.session)):
            p = patch.object(server, name, side_effect=value) if name != "dispatch" else patch.object(server, name, value)
            p.start()
            self.addCleanup(p.stop)

    def session(self, cookie):
        return {"login": cookie} if cookie in ("Alice", "bob") else None

    def ask(self, path, body, cookie=None):
        port = self.httpd.server_port
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        head = {"Content-Type": "application/json", "Origin": f"https://127.0.0.1:{port}"}
        if cookie:
            head["Cookie"] = f"crust_gh_session={cookie}"
        c.request("POST", path, json.dumps(body), head)
        r = c.getresponse()
        return r.status, json.loads(r.read())

    def test_every_machine_route_needs_github_sign_in(self):
        for path, body in self.STARTS + self.USES:
            for cookie in (None, "forged"):
                code, answer = self.ask(path, body, cookie)
                self.assertEqual((code, answer["login_path"]), (401, "/oauth/login?for=machines"), path)
        self.assertEqual(self.ran, [])

    def test_machine_sign_in_asks_for_no_repository_access(self):
        from crustcli.github_app import build_oauth_authorize_url
        with patch.dict(os.environ, {"GITHUB_CLIENT_ID": "id"}):
            self.assertTrue(build_oauth_authorize_url(True)[0].endswith("scope=read%3Auser"))
            self.assertIn("scope=repo+workflow", build_oauth_authorize_url()[0])

    def test_no_e2b_route_is_missing_from_the_rule(self):
        for path in server.POSTS:
            if "e2b" in path or "trigger" in path:
                self.assertTrue(server.uses_machine(path, {}), path)

    def test_the_github_account_owns_the_machine_and_the_quota(self):
        for _ in range(5):
            self.assertEqual(self.ask("/api/e2b/computer/start", {"_owner_id": "github:bob"}, "Alice")[0], 200)
        self.assertEqual({b["_owner_id"] for _, b in self.ran}, {"github:alice"})
        self.assertEqual(self.ask("/api/e2b/run", {}, "Alice")[0], 429)
        self.assertEqual(self.ask("/api/e2b/computer/stop", {"sandbox_id": "s"}, "Alice")[0], 200)
        self.assertEqual(self.ask("/api/e2b/computer/start", {}, "bob")[0], 200)

    def test_work_that_needs_no_machine_needs_no_account(self):
        for path, body in (("/api/check", {"source": HELLO}), ("/api/clawd/prove", {"source": HELLO, "mode": "generate"}),
                           ("/api/solana/rehearsal", {"kind": "transfer"})):
            self.assertEqual(self.ask(path, body)[0], 200, path)

    def test_a_server_without_github_setup_stays_closed(self):
        with patch.object(server, "oauth_config", return_value={"configured": False}):
            self.assertEqual(self.ask("/api/e2b/run", {})[0], 503)

    def test_health_never_lists_other_peoples_machines(self):
        from e2b_runtime import controller
        from e2b_runtime.computer import CrustComputerSession
        from unittest.mock import Mock
        machine = Mock(spec=CrustComputerSession)
        machine.to_dict.return_value = {"sandbox_id": "s1", "stream_url": "https://secret-link"}
        with patch.dict(controller._SESSIONS, {("github:alice", "s1"): machine}, clear=True):
            self.assertEqual((controller.e2b_status()["active_computers"], controller.e2b_status()["computers"]), (1, []))
            self.assertEqual(len(controller.e2b_status("github:alice")["computers"]), 1)
            self.assertEqual(controller.e2b_status("github:bob")["computers"], [])


class Deploys(unittest.TestCase):
    def test_mainnet_is_read_only_by_default(self):
        with patch.dict(os.environ, {"CRUST_STUDIO_MAINNET": ""}), genesis(ops.GENESIS["mainnet-beta"]):
            with self.assertRaisesRegex(ValueError, "read-only"):
                deploy_plan({"cluster": "mainnet-beta", "source": HELLO, "target": "sbpf-hello", "confirm_mainnet": True})

    def test_a_plan_is_commands_and_nothing_is_signed(self):
        with genesis(ops.GENESIS["devnet"]), patch.object(ops.subprocess, "run", side_effect=AssertionError("ran a command")):
            plan = deploy_plan({"cluster": "devnet", "source": HELLO, "target": "sbpf-hello"})
        self.assertEqual(plan["status"], "sign_locally")
        self.assertIn(plan["elf"]["sha256"], plan["commands"][0])
        self.assertIn("<YOUR_KEYPAIR_FILE>", plan["commands"][-1])

    def test_no_plan_for_a_network_that_is_not_verified(self):
        for answer in ("someOtherGenesis", OSError("down")):
            with genesis(answer), self.assertRaisesRegex(ValueError, "not verified"):
                deploy_plan({"cluster": "edgenet", "source": HELLO, "target": "sbpf-hello"})


class Networks(unittest.TestCase):
    def test_every_cluster_needs_its_own_genesis(self):
        for cluster in ops.CLUSTERS:
            with genesis(ops.GENESIS[cluster]):
                self.assertTrue(ops.network_identity(cluster)["verified"])
            with genesis("wrong"):
                self.assertEqual(ops.network_identity(cluster)["status"], "wrong_network")
            with genesis(RuntimeError("down")):
                self.assertEqual(ops.network_identity(cluster)["status"], "unreachable")

    def test_cluster_info_does_not_assume_a_match(self):
        with patch.object(ops, "rpc_batch", return_value=["wrong", {}, 1, {}]):
            info = ops.cluster_info("mainnet-beta")
        self.assertTrue(info["online"])
        self.assertFalse(info["verified"] or info["genesis_matches_pin"])

    def test_edgenet_route_reports_failure_instead_of_a_connection(self):
        from studio.service import dispatch
        with patch("studio.service.check_edgenet", side_effect=ValueError("did not return the pinned genesis")):
            self.assertIs(dispatch("/api/edgenet", {})["genesis_matches"], False)


class Sandbox(Server):
    def test_the_child_sees_no_server_secrets(self):
        seen = {}
        real = sandbox.subprocess.Popen

        def spy(*args, **kw):
            seen.update(kw["env"])
            return real(*args, **kw)
        with patch.dict(os.environ, {"E2B_API_KEY": "sentinel", "GITHUB_CLIENT_SECRET": "sentinel"}), \
                patch.object(sandbox.subprocess, "Popen", side_effect=spy):
            sandbox.run("build", HELLO, "sbpf-hello")
        self.assertNotIn("sentinel", json.dumps(seen))
        self.assertLessEqual(set(seen), {"PATH", "LANG", "SYSTEMROOT", "HOME", "TMPDIR", "PYTHONDONTWRITEBYTECODE",
                                         "PYTHONHASHSEED", "CRUST_COMMIT"})

    def test_a_slow_job_is_stopped_and_frees_its_slot(self):
        for _ in range(sandbox.JOBS + 1):
            with self.assertRaisesRegex(sandbox.SandboxLimit, "limit"):
                sandbox.run("build", HELLO, "sbpf-hello", wall_seconds=0.001)
        self.assertEqual(sandbox.run("build", HELLO, "sbpf-hello")["status"], "compiled_sbpf")

    def test_memory_is_capped(self):
        with patch.object(sandbox, "ROOT", ROOT):
            code = ("import runpy,sys; m=runpy.run_path(sys.argv[1]); m['_confine'](); bytearray(m['MEMORY_BYTES'])")
            import subprocess, sys
            done = subprocess.run([sys.executable, "-I", "-c", code, str(ROOT / "studio/sandbox.py")], capture_output=True)
        if sys.platform == "linux":
            self.assertIn(b"MemoryError", done.stderr)

    def test_a_full_house_says_try_again(self):
        with patch.object(sandbox, "_SLOTS", threading.BoundedSemaphore(1)) as slots:
            slots.acquire()
            code, answer = self.post("/api/compile-native", {"source": HELLO, "target": "sbpf-hello"})
        self.assertEqual((code, answer["retry_after"]), (429, 5))

    def test_builds_have_a_quota(self):
        codes = [self.post("/api/check", {"source": "nope"})[0] for _ in range(6)]
        self.assertEqual(codes, [422] * 5 + [429])

    def test_compiler_errors_keep_their_position(self):
        code, answer = self.post("/api/compile-native", {"source": "fn f( {", "target": "sbpf-hello"})
        self.assertEqual(code, 422)
        self.assertIn("playground.crust", answer["error"])


class Evidence(unittest.TestCase):
    def test_a_known_build_shows_only_what_was_proved(self):
        e = build(FINANCE, "sbpf-finance-full")["evidence"]
        self.assertEqual(e["built_twice"], "same bytes")
        self.assertEqual([p["covers"] for p in e["proof"]["proved"]], ["Vault Coverage", "Block Capacity", "Unknown opcode"])
        self.assertIn("Nothing else", e["proof"]["summary"])
        self.assertIn("verify/receipts/finance-proofs.json", e["recorded_in"])
        self.assertRegex(e["toolchain"]["compiler_sha256"], "^[0-9a-f]{64}$")

    def test_other_builds_claim_nothing(self):
        e = build(HELLO, "sbpf-hello", replay=True)["evidence"]
        # The program prover's receipt names this image, but that adds no proof claim here.
        self.assertEqual((e["proof"]["status"], e["proof"]["proved"], e["recorded_in"]),
                         ("none", [], ["verify/receipts/program-proofs.json"]))
        self.assertEqual(e["replay"]["status"], "not_run")
        self.assertEqual(evidence.proof_scope("0" * 64)["status"], "none")

    def test_a_wrong_program_fails_its_replay(self):
        try:
            import solders  # noqa: F401
        except ImportError:
            self.skipTest("solders is not installed")
        good = build((ROOT / "native/examples/draft_amm.crust").read_text(encoding="utf-8"), "sbpf-draft-amm", True)
        self.assertEqual((good["evidence"]["replay"]["status"], good["evidence"]["replay"]["cases"]), ("passed", 200))
        other = base64.b64decode(build(HELLO, "sbpf-hello")["binary_b64"])
        self.assertEqual(evidence.live_replay("sbpf-draft-amm", other)["status"], "failed")


if __name__ == "__main__":
    unittest.main()
