"""Offline synthetic OAuth tokens; no real account, secret or network needed."""
import concurrent.futures
import http.client
import json
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from studio import hub, mcp_oauth
from studio.__main__ import LocalHandler


class MCPOAuthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.check = patch.object(mcp_oauth, "_key_for", return_value=cls.key.public_key())
        cls.check.start()
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), LocalHandler)
        cls.server.public_mode = True
        cls.worker = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.worker.join()
        cls.server.server_close()
        cls.check.stop()

    def token(self, header_type="at+jwt", **overrides):
        claims = dict(iss=mcp_oauth.ISSUER, aud=mcp_oauth.RESOURCE,
                      sub="synthetic-user", exp=int(time.time()) + 300)
        claims.update(overrides)
        return jwt.encode(claims, self.key, algorithm="RS256",
                          headers={"typ": header_type, "kid": "synthetic-key"})

    def request(self, method="POST", path="/mcp", token=None, body=None,
                host="crust.trade", **extra):
        headers = {"Host": host, "Content-Type": "application/json", **extra}
        if token is not None:
            headers["Authorization"] = "Bearer " + token
        if method == "POST" and body is None:
            body = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        try:
            conn.request(method, path, json.dumps(body) if body is not None else None, headers)
            response = conn.getresponse()
            data = response.read()
            return response.status, json.loads(data) if data else None, response.headers
        finally:
            conn.close()

    def test_public_metadata(self):
        status, obj, headers = self.request("GET", mcp_oauth.METADATA_PATH)
        self.assertEqual(status, 200)
        self.assertEqual(obj, mcp_oauth.metadata())
        self.assertEqual(headers["Content-Type"], "application/json")

    def test_every_protected_method_challenges(self):
        for method in ("GET", "POST", "HEAD", "DELETE", "OPTIONS", "PUT", "PATCH"):
            with self.subTest(method=method):
                status, _, headers = self.request(method)
                self.assertEqual(status, 401)
                self.assertEqual(headers["WWW-Authenticate"], mcp_oauth.challenge())

    def test_rejects_invalid_tokens(self):
        for token in (self.token(exp=int(time.time()) - 10),
                      self.token(aud="https://other.example/mcp"),
                      self.token(aud=[mcp_oauth.RESOURCE, "https://other.example/mcp"]),
                      self.token(iss="https://other.example"),
                      self.token(header_type="JWT"),
                      self.token(aud=None), self.token(exp=None), "opaque-test-token"):
            self.assertEqual(self.request(token=token)[0], 401)

    def test_invalid_signature_never_dispatches(self):
        other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        token = jwt.encode(dict(iss=mcp_oauth.ISSUER, aud=mcp_oauth.RESOURCE,
                                sub="synthetic-user", exp=int(time.time()) + 300),
                           other, algorithm="RS256",
                           headers={"typ": "at+jwt", "kid": "synthetic-key"})
        with patch.object(hub, "mcp_handle") as dispatch:
            self.assertEqual(self.request(token=token)[0], 401)
            dispatch.assert_not_called()

    def test_authenticated_discovery_and_tool(self):
        token = self.token()
        for method, params in (("initialize", {}), ("tools/list", {}),
                               ("tools/call", {"name": "crust_targets", "arguments": {}})):
            status, result, _ = self.request(token=token, body={
                "jsonrpc": "2.0", "id": 42, "method": method, "params": params})
            self.assertEqual(status, 200)
            self.assertIn("result", result)
            if method == "tools/list":
                self.assertEqual(result["result"]["tools"], hub.MCP_TOOLS)
            if method == "tools/call":
                self.assertFalse(result["result"]["isError"])

    def test_concurrent_stateless(self):
        token = self.token()
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            statuses = list(pool.map(lambda i: self.request(
                token=token if i % 2 == 0 else None)[0], range(24)))
        self.assertEqual(statuses, [200, 401] * 12)

    def test_canonical_resource_and_bot_credential_separation(self):
        token = self.token(aud=[mcp_oauth.RESOURCE])
        for host in ("studio.crust.trade", "mcp.crust.trade", "www.crust.trade"):
            self.assertEqual(self.request(host=host, token=token)[0], 421)
        with patch.object(hub, "mcp_handle", return_value=(200, {"ok": True})) as dispatch:
            self.assertEqual(self.request(token=token, **{"X-Crust-Bot-Token": "synthetic-bot"})[0], 200)
            self.assertEqual(dispatch.call_args.kwargs["token"], "synthetic-bot")
            self.assertEqual(self.request(token=token)[0], 200)
            self.assertIsNone(dispatch.call_args.kwargs["token"])


if __name__ == "__main__":
    unittest.main()
