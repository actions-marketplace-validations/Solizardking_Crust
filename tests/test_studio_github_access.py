"""On the hosted Studio, a visitor must never act with the server's own GitHub access."""
import hashlib
import hmac
import http.client
from http.server import ThreadingHTTPServer
import json
import threading
import unittest
from unittest import mock

from crustcli import github_app
import studio.__main__ as studio_main

SOURCE = "fn main() {}"
INSTALLS = [
    {"id": 1, "account": {"login": "Alice", "type": "User"}},
    {"id": 2, "account": {"login": "Bob", "type": "User"}},
]


def fake_api(method, path, token, payload=None):
    if path == "/app":
        return 200, {"id": 9, "slug": "demo", "name": "demo"}
    if path == "/app/installations":
        return 200, INSTALLS
    if path.endswith("/access_tokens"):
        return 201, {"token": "app-token-" + path.split("/")[3]}
    owner = {"app-token-1": "Alice", "app-token-2": "Bob"}[token]
    return 200, {"repositories": [{"full_name": owner + "/secret", "private": True}]}


class GitHubAccess(unittest.TestCase):
    def setUp(self):
        for target, kwargs in (
            ("crustcli.github_app._gh_api", {"side_effect": fake_api}),
            ("crustcli.github_app.generate_app_jwt", {"return_value": "jwt"}),
            ("crustcli.github_app.is_configured", {"return_value": True}),
            ("crustcli.github_app._run_pr_verification", {}),
            ("studio.playground.push_to_github", {"return_value": {"status": "pushed"}}),
        ):
            patcher = mock.patch(target, **kwargs)
            setattr(self, target.rsplit(".", 1)[1].strip("_"), patcher.start())
            self.addCleanup(patcher.stop)
        with github_app._OAUTH_LOCK:
            github_app._OAUTH_SESSIONS["alice-session"] = {"login": "alice", "access_token": "alice-token"}
        self.addCleanup(github_app.delete_oauth_session, "alice-session")
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), studio_main.LocalHandler)
        self.server.public_mode = True
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def call(self, path, body=None, signed_in=False, headers=None):
        port = self.server.server_address[1]
        host = "studio.crust.trade" if self.server.public_mode else f"127.0.0.1:{port}"
        send = {"Host": host, "Content-Type": "application/json", **(headers or {})}
        send["Origin"] = "https://studio.crust.trade" if self.server.public_mode else f"http://{host}"
        if signed_in:
            send["Cookie"] = "crust_gh_session=alice-session"
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        self.addCleanup(conn.close)
        conn.request("POST" if body is not None else "GET", path,
                     json.dumps(body) if body is not None else None, send)
        response = conn.getresponse()
        return response.status, json.loads(response.read())

    def push(self, signed_in=False, **extra):
        status, _ = self.call("/api/github/push", {"repo": "Bob/secret", "source": SOURCE, **extra}, signed_in)
        return status

    def test_push_needs_the_visitors_own_token(self):
        for token in ({}, {"github_token": ""}, {"github_token": "  "}, {"github_token": None},
                      {"github_token": ["x"]}, {"github_token": 1}):
            self.assertEqual(self.push(**token), 401, token)
        self.push_to_github.assert_not_called()

    def test_push_uses_the_visitors_token(self):
        self.assertEqual(self.push(signed_in=True), 200)
        self.assertEqual(self.push_to_github.call_args.kwargs["token"], "alice-token")
        self.assertEqual(self.push(github_token=" mine "), 200)
        self.assertEqual(self.push_to_github.call_args.kwargs["token"], "mine")

    def test_local_studio_can_still_use_its_own_access(self):
        self.server.public_mode = False
        self.assertEqual(self.push(), 200)
        self.assertFalse(self.push_to_github.call_args.kwargs["token"])
        self.assertEqual(self.call("/api/github/installations")[1]["count"], 2)

    def test_repositories_are_shown_only_to_their_owner(self):
        self.assertEqual(self.call("/api/github/installations")[0], 401)
        status, body = self.call("/api/github/installations", signed_in=True)
        self.assertEqual((status, [r["full_name"] for r in body["repositories"]]), (200, ["Alice/secret"]))
        self.assertEqual(self.call("/api/github/app")[1]["installations"], [])
        mine = self.call("/api/github/app", signed_in=True)[1]["installations"]
        self.assertEqual([i["account"] for i in mine], ["Alice"])

    def test_webhooks_need_a_secret_and_a_valid_signature(self):
        event = {"after": "a" * 40, "repository": {"full_name": "Bob/secret"}, "installation": {"id": 2}}
        head = {"X-GitHub-Event": "push"}
        with mock.patch.dict("os.environ", {"GITHUB_APP_WEBHOOK_SECRET": ""}):
            self.assertEqual(self.call("/api/github/webhook", event, headers=head)[0], 503)
        with mock.patch.dict("os.environ", {"GITHUB_APP_WEBHOOK_SECRET": "s3cret"}):
            self.assertEqual(self.call("/api/github/webhook", event, headers=head)[0], 401)
            self.run_pr_verification.assert_not_called()
            digest = hmac.new(b"s3cret", json.dumps(event).encode(), hashlib.sha256).hexdigest()
            signed = {**head, "X-Hub-Signature-256": "sha256=" + digest}
            self.assertEqual(self.call("/api/github/webhook", event, headers=signed)[0], 200)


if __name__ == "__main__":
    unittest.main()
