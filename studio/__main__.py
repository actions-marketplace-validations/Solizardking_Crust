"""Run Crust Studio locally (127.0.0.1:8040) or in hosted cloud mode (CRUST_STUDIO_PUBLIC=1)."""
from __future__ import annotations

import argparse
import re
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from compiler.errors import CompileError
from crustcli.codegen import list_templates
from crustcli.solana_ops import (
    B58_SECRET_KEY_MAX_CHARS,
    B58_SECRET_KEY_MIN_CHARS,
    b58_decoded_length,
)
from crustcli.github_app import (
    build_oauth_authorize_url,
    delete_oauth_session,
    exchange_oauth_code,
    get_app_info,
    get_oauth_session,
    handle_webhook,
    list_installed_repositories,
    oauth_config,
    webhook_secret_set,
)
import secrets
from studio.playground import check_faucet_limits, crust_reference, studio_health
from studio.sandbox import SandboxBusy
from studio.service import dispatch, examples
from studio.workbench import load_benchmarks
from studio import gateway, hub, lab, mcp_oauth, site_agent, site_app

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent
CRUST_MD = ROOT / "CRUST.md"
CRUST_MD_ROUTES = {"/CRUST.md", "/crust.md"}
MARKDOWN_TYPE = "text/markdown; charset=utf-8"
MAX_BODY = 24576
LARGE_BODY_ROUTES = {
    "/api/solana/deploy", "/api/github/push", "/api/github/scaffold",
    "/api/github/webhook", "/api/compile-native", "/api/prove-program", "/api/e2b/run",
    "/api/e2b/computer/push", "/api/e2b/interpreter", "/api/pipeline",
    "/api/sbpf/disassemble", "/api/clawd/prove", "/api/solana/multisig-proposal",
    "/api/pq/attest", "/mcp",
}
MAX_LARGE_BODY = 524288
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/studio.css": ("studio.css", "text/css; charset=utf-8"),
    "/studio.js": ("studio.js", "text/javascript; charset=utf-8"),
    "/lab.js": ("lab.js", "text/javascript; charset=utf-8"),
    "/web3_client.js": ("web3_client.js", "text/javascript; charset=utf-8"),
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
    "/fonts/inter.woff2": ("../site/fonts/inter.woff2", "font/woff2"),
    "/fonts/jetbrains-mono.woff2": ("../site/fonts/jetbrains-mono.woff2", "font/woff2"),
}
# For search engines: the page, and nothing behind it.
PAGES = {
    "/robots.txt": ("User-agent: *\nAllow: /\nDisallow: /api/\nDisallow: /oauth/\n"
                    "Sitemap: https://studio.crust.trade/sitemap.xml\n", "text/plain; charset=utf-8"),
    "/sitemap.xml": ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                     "  <url><loc>https://studio.crust.trade/</loc></url>\n</urlset>\n", "application/xml; charset=utf-8"),
}
POSTS = {
    "/api/payment",
    "/api/check",
    "/api/run",
    "/api/prover",
    "/api/shield",
    "/api/edgenet",
    "/api/generate",
    "/api/compile-native",
    "/api/prove-program",
    "/api/pipeline",
    "/api/sbpf/disassemble",
    "/api/e2b/run",
    "/api/e2b/test-template",
    "/api/e2b/interpreter",
    "/api/e2b/computer/start",
    "/api/e2b/computer/exec",
    "/api/e2b/computer/files",
    "/api/e2b/computer/open",
    "/api/e2b/computer/push",
    "/api/e2b/computer/screenshot",
    "/api/e2b/computer/stop",
    "/api/solana/info",
    "/api/solana/rpc",
    "/api/solana/probe-all",
    "/api/solana/rehearsal",
    "/api/solana/readback",
    "/api/solana/multisig-proposal",
    "/api/solana/balance",
    "/api/solana/airdrop",
    "/api/solana/crust-faucet",
    "/api/solana/deploy",
    "/api/clawd/prove",
    "/api/pq/attest",
    "/api/github/scaffold",
    "/api/github/push",
    "/api/github/webhook",
    "/api/github/logout",
    "/api/trigger/dispatch",
    "/api/trigger/status",
} | set(hub.POST_ROUTES)


# Requests that start a compiler job, and requests that start a paid cloud machine.
BUILD_ROUTES = {"/api/compile-native", "/api/prove-program", "/api/check", "/api/pipeline", "/api/sbpf/disassemble", "/api/solana/deploy",
                "/api/solana/multisig-proposal", "/api/pq/attest"}
MACHINE_ROUTES = {"/api/e2b/run", "/api/e2b/test-template", "/api/e2b/interpreter", "/api/e2b/computer/start",
                  "/api/trigger/dispatch"}
BUILD_LIMITER = hub.SlidingWindowLimiter(30, 60.0)
MACHINE_LIMITER = hub.SlidingWindowLimiter(10, 600.0)
SECRET_FIELDS = {"keypair", "program_keypair", "secret_key", "secretkey", "secret_key_array", "secret_key_b64",
                 "private_key", "privatekey", "seed_phrase", "mnemonic"}
# Hub receipts take a 64-character SHA-256. A 64-byte key or signature is 128 hex characters.
# Studio POST routes do not take a transaction signature as input.
HEX_SECRET_RE = re.compile(r"^(?:0x)?[0-9a-fA-F]{128}$")
MAX_KEY_SCAN_VALUES = 8192
LEAK_SCAN_SKIP_FIELDS = {"github_token"}
# Ordinary Studio POST bodies include source, names, branches, and commands.
# Match token shapes, not raw marker substrings such as the "sk-" inside
# "task-runner" or "risk-free". Hub metadata keeps its own substring scan.
LEAK_TOKEN_MIN_CHARS = 16
_LEAK_PREFIXES = tuple(
    marker for marker in hub.SECRET_MARKERS if marker not in {"bearer ", "-----begin"}
)
_LEAK_PREFIX_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:"
    + "|".join(re.escape(marker) for marker in sorted(_LEAK_PREFIXES, key=len, reverse=True))
    + r")[A-Za-z0-9_-]{" + str(LEAK_TOKEN_MIN_CHARS) + r",}",
    re.IGNORECASE,
)
_BEARER_LEAK_RE = re.compile(
    r"(?<![A-Za-z0-9])bearer\s+[A-Za-z0-9._~+/=-]{" + str(LEAK_TOKEN_MIN_CHARS) + r",}",
    re.IGNORECASE,
)


def uses_machine(path: str, body) -> bool:
    """True for a request that starts, drives or reads a cloud machine or task."""
    if path.startswith(("/api/e2b/", "/api/trigger/")):
        return True
    if path == "/api/clawd/prove":
        return not isinstance(body, dict) or body.get("mode", "auto") != "generate"
    return path == "/api/solana/rehearsal" and isinstance(body, dict) and bool(body.get("use_e2b"))


def starts_machine(path: str, body) -> bool:
    return path in MACHINE_ROUTES or path in ("/api/clawd/prove", "/api/solana/rehearsal") and uses_machine(path, body)


def _normalized_field(name) -> str:
    return str(name).lower().replace("-", "_")


def _secret_field_name(name) -> bool:
    field = _normalized_field(name)
    if field in SECRET_FIELDS:
        return True
    if "secret" in field:
        return True
    return "private_key" in field or "privatekey" in field or field in {"privkey", "priv_key"}


def _looks_like_secret_text(text: str) -> bool:
    if (B58_SECRET_KEY_MIN_CHARS <= len(text) <= B58_SECRET_KEY_MAX_CHARS
            and b58_decoded_length(text) == 64):
        return True
    return bool(HEX_SECRET_RE.fullmatch(text))


def _looks_like_leaked_secret(text: str) -> bool:
    """True for token-shaped leaks. Harmless substrings such as sk- inside words stay accepted."""
    if "-----begin" in text.lower():
        return True
    return bool(_LEAK_PREFIX_RE.search(text) or _BEARER_LEAK_RE.search(text))


def refuse_keys(value, depth=0, walked=None, field="") -> None:
    """Stop a request that carries a wallet key, whatever field it is in. The value is never echoed."""
    if walked is None:
        walked = [0]
    walked[0] += 1
    if walked[0] > MAX_KEY_SCAN_VALUES:
        raise ValueError("Request has too many values.")
    if depth > 6:
        raise ValueError("Request is nested too deeply.")
    if isinstance(value, dict):
        for name, item in value.items():
            if _secret_field_name(name) and item not in (None, "", [], {}):
                raise ValueError("Studio does not accept private keys or seed phrases. Sign in your own wallet or terminal.")
            refuse_keys(item, depth + 1, walked, _normalized_field(name))
    elif isinstance(value, list):
        if len(value) in (32, 64) and all(type(x) is int and 0 <= x <= 255 for x in value):
            raise ValueError("That looks like a private key. Studio does not accept keys. Nothing was stored.")
        for item in value:
            refuse_keys(item, depth + 1, walked, field)
    elif isinstance(value, str):
        text = value.strip()
        # A 64-byte secret key is 64-88 base58 characters. Skip the decoder otherwise.
        if _looks_like_secret_text(text):
            raise ValueError("That looks like a private key. Studio does not accept keys. Nothing was stored.")
        if field not in LEAK_SCAN_SKIP_FIELDS and _looks_like_leaked_secret(text):
            raise ValueError("Studio does not accept private keys or seed phrases. Sign in your own wallet or terminal.")
        if len(value) < 2000 and text[:1] == "[":
            try:
                parsed = json.loads(value)
            except (ValueError, RecursionError):
                return
            refuse_keys(parsed, depth + 1, walked, field)


class LocalHandler(BaseHTTPRequestHandler):
    timeout = 180

    def _public_mode(self) -> bool:
        return bool(getattr(self.server, "public_mode", False))

    def _cookie(self, name: str) -> str | None:
        raw = self.headers.get("Cookie")
        if not raw:
            return None
        c = SimpleCookie()
        c.load(raw)
        return c[name].value if name in c else None

    def _own_installations(self, installations) -> list[dict]:
        """On the hosted Studio, a visitor sees only installations on their own GitHub account."""
        sess = get_oauth_session(self._cookie("crust_gh_session"))
        login = str((sess or {}).get("login") or "").lower()
        return [i for i in installations or [] if login and str(i.get("account") or "").lower() == login]

    def _user_id(self) -> tuple[str, list[tuple[str, str]]]:
        uid = self._cookie("crust_uid")
        if uid and len(uid) >= 8:
            return uid, []
        new_uid = secrets.token_urlsafe(16)
        sec = "; Secure" if self._public_mode() else ""
        return new_uid, [("Set-Cookie", f"crust_uid={new_uid}; HttpOnly; SameSite=Lax; Path=/; Max-Age=604800{sec}")]

    def _redirect(self, location: str, cookies: list[str] | None = None):
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Cache-Control", "no-store")
        for ck in cookies or ():
            self.send_header("Set-Cookie", ck)
        self.end_headers()

    def origin(self):
        return f"http://127.0.0.1:{self.server.server_port}"

    def allowed(self):
        if self._public_mode():
            return bool(self.headers.get("Host"))
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def _same_origin_ok(self) -> bool:
        origin = self.headers.get("Origin")
        if not self._public_mode():
            return origin == self.origin()
        if not origin:
            return False
        parsed = urlparse(origin)
        host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or ""
        return parsed.netloc == host

    def _site(self) -> str:
        override = getattr(self.server, "site", None)
        if override:
            return override
        return gateway.site_for(self.headers.get("Host")) if self._public_mode() else "studio"

    def _public_site(self, site: str, path: str):
        status, body, headers = gateway.respond(site, path, self.headers.get("If-None-Match"),
                                                self.headers.get("Range"))
        self.send_response(status)
        if status != 304:
            self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        for key, value in headers:
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD" and body:
            self.wfile.write(body)

    def _mcp_oauth_required(self):
        # Local Studio is unchanged. Hosted MCP has one registered public URI.
        return self._public_mode()

    def _mcp_authorize(self):
        if not self._mcp_oauth_required():
            return True
        if not mcp_oauth.canonical_host(self.headers.get("Host")):
            self.json(421, {"error": "Connect to the registered MCP resource: " + mcp_oauth.RESOURCE})
            return False
        auth = self.headers.get_all("Authorization") or []
        parts = auth[0].split() if len(auth) == 1 else []
        if len(parts) == 2 and parts[0].lower() == "bearer":
            try:
                mcp_oauth.verify(parts[1])
                return True
            except mcp_oauth.InvalidToken:
                pass
            except ImportError:
                self.json(503, {"error": "OAuth verifier unavailable."})
                return False
        self.json(401, {"jsonrpc": "2.0", "id": None, "error": {
            "code": -32001, "message": "Clerk OAuth access token required."}},
            [("WWW-Authenticate", mcp_oauth.challenge(bool(auth)))])
        return False

    def _mcp_unsupported_method(self):
        if self.path.split("?", 1)[0] == "/mcp" and self._mcp_oauth_required():
            if not self._mcp_authorize():
                return
            return self.json(405, {"error": "Send JSON-RPC with POST."}, [("Allow", "POST")])
        return self.send_error(501, "Unsupported method")

    do_DELETE = do_PUT = do_PATCH = do_OPTIONS = do_TRACE = do_CONNECT = _mcp_unsupported_method

    def _mcp_get(self, site: str):
        """This server has no event stream. Hosted clients authenticate first."""
        if not self._mcp_oauth_required() and "text/html" in (self.headers.get("Accept") or ""):
            return self._redirect("/" if site == "mcp" else "/#agents" if site == "landing" else "https://crust.trade/#agents")
        if not self._mcp_authorize():
            return
        self.json(405, {"jsonrpc": "2.0", "id": None,
                        "error": {"code": -32000, "message": "Send JSON-RPC with POST."}},
                  [("Allow", "POST")])

    def do_HEAD(self):
        self.do_GET()

    def reply(self, status, payload, content_type, extra_headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'self'; "
            "connect-src 'self'; font-src 'self'; img-src 'self' data: https://avatars.githubusercontent.com; "
            "frame-src https://*.e2b.app https://*.e2b.dev; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        )
        for k, v in (extra_headers or []):
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)

    def json(self, status, payload, extra_headers=None):
        self.reply(status, json.dumps(payload, ensure_ascii=True).encode(), "application/json", extra_headers)

    def do_GET(self):
        if not self.allowed():
            return self.json(403, {"error": "Localhost host required."})
        parsed_req = urlparse(self.path)
        path = parsed_req.path
        site = self._site()
        if path == mcp_oauth.METADATA_PATH and mcp_oauth.canonical_host(self.headers.get("Host")):
            return self.json(200, mcp_oauth.metadata())
        if path == "/mcp" and site in ("studio", "landing", "mcp"):
            return self._mcp_get(site)
        if site != "studio" and path == "/api/health":
            return self.json(200, {"status": "ok", "service": f"crust-{site}"})
        if site in ("landing", "mcp") and path == "/api/site/mcp-board":
            from studio import contributor_preview
            try:
                site_app.READ_LIMIT.check(self._client())
                return self.json(200, contributor_preview.catalog())
            except Exception as exc:
                return self._site_error(exc)
        if site == "landing" and path in site_app.ROUTES_GET:
            return self._site_get(path, parse_qs(parsed_req.query))
        if site != "studio":
            return self._public_site(site, path)
        if path in hub.GET_ROUTES:
            try:
                return self.json(200, hub.hub_get(path, parse_qs(parsed_req.query, keep_blank_values=True)))
            except ValueError as exc:
                return self.json(422, {"error": str(exc)})
        if path == "/api/health":
            signed_in = bool(get_oauth_session(self._cookie("crust_gh_session")))
            return self.json(200, dict(studio_health(), machines_need_sign_in=self._public_mode() and not signed_in))
        if path == "/api/examples":
            return self.json(200, examples())
        if path == "/api/templates":
            return self.json(200, {"templates": list_templates()})
        if path == "/api/reference":
            return self.json(200, crust_reference())
        if path == "/api/lab":
            return self.json(200, lab.payload())
        if path == "/api/benchmarks":
            return self.json(200, load_benchmarks())
        if path == "/api/github/app":
            try:
                info = get_app_info()
                if self._public_mode():
                    info["installations"] = self._own_installations(info.get("installations"))
                info["oauth"] = oauth_config()
                return self.json(200, info)
            except Exception as exc:
                return self.json(502, {"error": str(exc)})
        if path == "/api/github/installations":
            try:
                if not self._public_mode():
                    return self.json(200, list_installed_repositories())
                sess = get_oauth_session(self._cookie("crust_gh_session"))
                if not sess or not sess.get("login"):
                    return self.json(401, {"error": "Sign in with GitHub to list your repositories."})
                return self.json(200, list_installed_repositories(account=sess["login"]))
            except Exception as exc:
                return self.json(502, {"error": str(exc)})
        if path == "/api/github/me":
            sess = get_oauth_session(self._cookie("crust_gh_session"))
            cfg = oauth_config()
            if sess:
                return self.json(200, {
                    "authenticated": True,
                    "login": sess["login"],
                    "name": sess["name"],
                    "avatar_url": sess["avatar_url"],
                    "html_url": sess["html_url"],
                    "oauth": cfg,
                })
            return self.json(200, {"authenticated": False, "oauth": cfg})
        if path == "/oauth/login":
            try:
                url, state = build_oauth_authorize_url(parse_qs(parsed_req.query).get("for") == ["machines"])
            except ValueError as exc:
                return self.json(503, {"error": str(exc)})
            sec = "; Secure" if self._public_mode() else ""
            return self._redirect(url, [f"crust_gh_state={state}; HttpOnly; SameSite=Lax; Path=/; Max-Age=600{sec}"])
        if path == "/oauth/redirect":
            qs = parse_qs(parsed_req.query)
            code = (qs.get("code") or [""])[0]
            state = (qs.get("state") or [""])[0]
            expected_state = self._cookie("crust_gh_state")
            if not code or not state or not expected_state or state != expected_state:
                return self.json(400, {"error": "Invalid or expired GitHub OAuth state/code."})
            try:
                ex = exchange_oauth_code(code)
            except Exception as exc:
                return self.json(502, {"error": str(exc)})
            sec = "; Secure" if self._public_mode() else ""
            return self._redirect(
                "/?github=connected",
                [
                    f"crust_gh_session={ex['session_id']}; HttpOnly; SameSite=Lax; Path=/; Max-Age=86400{sec}",
                    "crust_gh_state=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0",
                ],
            )
        if path in CRUST_MD_ROUTES:
            try:
                payload = CRUST_MD.read_bytes()
            except OSError:
                return self.json(404, {"error": "Unknown route."})
            return self.reply(200, payload, MARKDOWN_TYPE)
        if path in PAGES:
            return self.reply(200, PAGES[path][0].encode(), PAGES[path][1])
        if path not in STATIC:
            return self.json(404, {"error": "Unknown route."})
        file, media = STATIC[path]
        extra = []
        if path == "/":
            _, extra = self._user_id()
        self.reply(200, (BASE / file).read_bytes(), media, extra)

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        site = self._site()
        if site == "landing" and path in site_app.ROUTES_POST:
            return self._site_post(path)
        if site in ("install", "benchmarks") or (site in ("landing", "mcp") and path != "/mcp"):
            return self.json(404, {"error": "Unknown route."})
        is_webhook = path == "/api/github/webhook"
        is_hub = path in hub.POST_ROUTES
        # Hub/MCP writes come from installed bots (no browser Origin header). A
        # browser request still must be same-origin when it sends Origin.
        if is_hub:
            origin_ok = not self.headers.get("Origin") or self._same_origin_ok()
        else:
            origin_ok = is_webhook or self._same_origin_ok()
        if not self.allowed() or not origin_ok:
            return self.json(403, {"error": "Same-origin localhost request required."})
        if path not in POSTS:
            return self.json(404, {"error": "Unknown route."})
        if path == "/mcp" and not self._mcp_authorize():
            return
        ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if ctype != "application/json" or self.headers.get("Transfer-Encoding"):
            return self.json(415, {"error": "Expected bounded JSON."})
        length_str = self.headers.get("Content-Length", "")
        if not length_str.isascii() or not length_str.isdecimal() or len(length_str) > 7:
            return self.json(400, {"error": "Invalid request length."})
        length = int(length_str)
        limit = MAX_LARGE_BODY if path in LARGE_BODY_ROUTES else MAX_BODY
        if not 1 <= length <= limit:
            return self.json(413, {"error": "Request too large or empty."})
        raw_bytes = self.rfile.read(length)
        uid, uid_headers = self._user_id()
        try:
            body = json.loads(raw_bytes)
            # OAuth is the transport credential, never the existing per-bot credential.
            if path == "/mcp" and self._mcp_oauth_required():
                hub_token = hub.token_from_headers({"X-Crust-Bot-Token": self.headers.get("X-Crust-Bot-Token")})
            else:
                hub_token = hub.token_from_headers(self.headers) if is_hub else None
            hub_client = gateway.client_key(
                self.headers, self.client_address[0] if self.client_address else "local")
            if path == "/mcp":
                refuse_keys(body)
                return self._mcp(body, hub_token, hub_client)
            if not is_webhook:
                refuse_keys(body)
            if path == "/api/solana/airdrop" and self._public_mode():
                return self.json(403, {"error": "Cluster airdrop is available only on local Studio. Use the Crust faucet."}, uid_headers)
            if path == "/api/solana/crust-faucet" and self._public_mode():
                wallet = body.get("pubkey") if isinstance(body, dict) else None
                cluster = body.get("cluster", "edgenet") if isinstance(body, dict) else None
                check_faucet_limits(
                    hub_client,
                    wallet if isinstance(wallet, str) else None,
                    cluster if isinstance(cluster, str) else None,
                )
            if path in BUILD_ROUTES:
                BUILD_LIMITER.check(hub_client)
            owner = uid
            if uses_machine(path, body):
                if self._public_mode():
                    login = str((get_oauth_session(self._cookie("crust_gh_session")) or {}).get("login") or "").lower()
                    if not login:
                        ready = oauth_config()["configured"]
                        return self.json(401 if ready else 503, {
                            "error": "Sign in with GitHub to use cloud machines." if ready else
                                     "Cloud machines need GitHub sign-in, which is not set up on this server.",
                            "login_path": "/oauth/login?for=machines" if ready else None}, uid_headers)
                    owner = f"github:{login}"
                if starts_machine(path, body):
                    MACHINE_LIMITER.check(owner if self._public_mode() else hub_client)
            if is_hub:
                return self.json(200, hub.hub_post(path, body, hub_token, hub_client), uid_headers)
            if path == "/api/github/logout":
                delete_oauth_session(self._cookie("crust_gh_session"))
                return self.json(200, {"status": "logged_out"}, [
                    ("Set-Cookie", "crust_gh_session=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0")
                ])
            if is_webhook:
                if self._public_mode() and not webhook_secret_set():
                    return self.json(503, {"error": "Webhooks are off: GITHUB_APP_WEBHOOK_SECRET is not set."})
                event = self.headers.get("X-GitHub-Event", "ping")
                sig = self.headers.get("X-Hub-Signature-256")
                result = handle_webhook(event, body, raw_bytes, sig)
            else:
                if path == "/api/github/push" and isinstance(body, dict):
                    token = body.get("github_token")
                    token = token.strip() if isinstance(token, str) else ""
                    if not token:
                        sess = get_oauth_session(self._cookie("crust_gh_session"))
                        token = (sess or {}).get("access_token") or ""
                    # Without a token, push falls back to the server's own GitHub access.
                    # That is right on your own machine and never right for a visitor.
                    if not token and self._public_mode():
                        raise PermissionError("Sign in with GitHub or enter your own token to push.")
                    body = dict(body, github_token=token)
                if path.startswith("/api/e2b/computer/") and isinstance(body, dict):
                    body = dict(body, _owner_id=owner)
                result = dispatch(path, body)
        except hub.HubRateLimitError as exc:
            return self.json(429, {"error": str(exc), "retry_after": exc.retry_after},
                             list(uid_headers) + [("Retry-After", str(exc.retry_after))])
        except SandboxBusy as exc:
            return self.json(429, {"error": str(exc), "retry_after": 5}, list(uid_headers) + [("Retry-After", "5")])
        except hub.HubAuthError as exc:
            extra = [("WWW-Authenticate", "Bearer")] if exc.status == 401 else []
            return self.json(exc.status, {"error": str(exc)}, list(uid_headers) + extra)
        except PermissionError as exc:
            return self.json(401, {"error": str(exc)})
        except CompileError as exc:
            return self.json(422, {"error": exc.format("playground.crust")})
        except (ValueError, NotImplementedError, RecursionError) as exc:
            return self.json(422, {"error": str(exc)})
        except ImportError as exc:
            return self.json(503, {"error": f"Optional dependency unavailable: {exc}"})
        except RuntimeError as exc:
            return self.json(502, {"error": str(exc)})
        except OSError:
            return self.json(503, {"error": "Upstream network or probe unavailable."})
        except Exception:
            return self.json(500, {"error": "Studio operation failed; no verdict produced."})
        self.json(200, result, uid_headers)

    # ---- crust.trade: sign-in, wallet balance, Clawd and the terminal. See site_app.py.

    def _site_cookie(self, name: str) -> str:
        """With this prefix a browser accepts the cookie only over HTTPS and only from this exact host."""
        return ("__Host-" if self._public_mode() else "") + name

    def _set(self, name: str, value: str, seconds: int) -> str:
        return (f"{self._site_cookie(name)}={value}; HttpOnly; SameSite=Lax; Path=/; Max-Age={seconds}"
                + ("; Secure" if self._public_mode() else ""))

    def _client(self) -> str:
        return gateway.client_key(self.headers, self.client_address[0] if self.client_address else "local")

    def _site_error(self, exc):
        if isinstance(exc, site_app.SignIn):
            return self.json(401, {"error": str(exc), "sign_in": True})
        if isinstance(exc, hub.HubRateLimitError):
            return self.json(429, {"error": "That is a lot of requests. Try again in a while.", "retry_after": exc.retry_after},
                             [("Retry-After", str(exc.retry_after))])
        if isinstance(exc, site_agent.Unavailable):
            return self.json(503, {"error": str(exc)})
        if isinstance(exc, SandboxBusy):
            return self.json(429, {"error": str(exc)}, [("Retry-After", "5")])
        if isinstance(exc, (ValueError, NotImplementedError, RecursionError)):
            return self.json(422, {"error": str(exc)})
        return self.json(502, {"error": "That did not work. Try again."})

    def _site_get(self, path: str, query: dict):
        try:
            if path == "/oauth/login":
                home = urlparse(site_app.redirect_uri())
                if self._public_mode() and (self.headers.get("Host") or "").lower() != home.netloc:
                    return self._redirect(f"{home.scheme}://{home.netloc}/oauth/login")
                url, state = site_app.login_url()
                return self._redirect(url, [self._set("crust_state", state, site_app.STATE_SECONDS)])
            if path == "/oauth/redirect":
                sid = site_app.finish_login((query.get("code") or [""])[0], (query.get("state") or [""])[0],
                                            self._cookie(self._site_cookie("crust_state")))
                return self._redirect("/terminal", [self._set("crust_site", sid, site_app.SESSION_SECONDS),
                                                    self._set("crust_state", "", 0)])
            if path == "/api/site/me":
                user = site_app.person(self._cookie(self._site_cookie("crust_site")))
                return self.json(200, {"login": user["login"] if user else None, "sign_in_ready": site_app.sign_in_ready(),
                                       "features": site_agent.features(), "limits": site_app.limits()})
            site_app.READ_LIMIT.check(self._client())
            if path == "/api/site/bounties":
                return self.json(200, site_agent.bounties())
            site_app.need(site_app.person(self._cookie(self._site_cookie("crust_site"))))    # Helius is a paid service
            return self.json(200, site_app.balance((query.get("address") or [""])[0]))
        except Exception as exc:
            if path.startswith("/oauth/"):
                return self._redirect("/terminal?sign-in=" + ("off" if isinstance(exc, site_agent.Unavailable) else "failed"))
            return self._site_error(exc)

    def _site_post(self, path: str):
        if not self.allowed() or not self._same_origin_ok():
            return self.json(403, {"error": "Use this from crust.trade."})
        if (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower() != "application/json" \
                or self.headers.get("Transfer-Encoding"):
            return self.json(415, {"error": "Expected JSON."})
        length = self.headers.get("Content-Length", "")
        if not length.isascii() or not length.isdecimal() or len(length) > 6 or not 1 <= int(length) <= 80_000:
            return self.json(413, {"error": "That is too long."})
        sid = self._cookie(self._site_cookie("crust_site"))
        try:
            body = json.loads(self.rfile.read(int(length)))
            if not isinstance(body, dict):
                raise ValueError("Expected a JSON object.")
            if path == "/api/site/logout":
                site_app.sign_out(sid)
                return self.json(200, {"login": None}, [("Set-Cookie", self._set("crust_site", "", 0))])
            if path == "/api/site/ask":
                if not site_agent.free_model_costs_nothing():
                    site_app.need(site_app.person(sid))
                return self._stream(site_agent.free_reply(body.get("messages"), self._client()))
            who = site_app.need(site_app.person(sid))       # everything below this line needs GitHub
            if path == "/api/site/run":
                return self.json(200, site_app.run(body, who))
            if path == "/api/site/computer":
                return self.json(200, site_app.computer(body, who))
            return self._stream(site_app.clawd(body, who))
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as exc:
            return self._site_error(exc)

    def _stream(self, events):
        """One JSON object per line, sent as they come. Errors before the first one get a normal status."""
        first = next(events)
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            while True:
                self.wfile.write(json.dumps(first).encode() + b"\n")
                self.wfile.flush()
                first = next(events)
        except StopIteration:
            return
        except OSError:                                     # the person closed the page
            return
        except Exception:
            try:
                self.wfile.write(b'{"error": "Clawd stopped early. Ask again."}\n')
            except OSError:
                pass
        finally:
            events.close()

    def _mcp(self, message, token=None, client="local"):
        started = time.monotonic()
        try:
            status, payload = hub.mcp_handle(message, token=token, client=client)
        except Exception:
            status, payload = 500, {"jsonrpc": "2.0", "id": None,
                                    "error": {"code": -32603, "message": "Internal error."}}
        if self._site() == "landing":
            from studio import axiom_mcp
            method = message.get("method") if isinstance(message, dict) else "other"
            failed = status >= 400 or isinstance(payload, dict) and ("error" in payload or
                isinstance(payload.get("result"), dict) and payload["result"].get("isError") is True)
            axiom_mcp.record(method, (time.monotonic() - started) * 1000, failed)
        if payload is None:
            self.send_response(status)
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return
        extra = []
        if status == 429 and isinstance(payload, dict):
            retry = payload.get("error", {}).get("data", {}).get("retry_after")
            if retry:
                extra.append(("Retry-After", str(retry)))
        self.json(status, payload, extra)

    def log_message(self, format, *args):
        # Do not log source text or request bodies.
        return


class StudioServer(ThreadingHTTPServer):
    # Windows lets two programs share a port when address reuse is on, so a second Studio would start
    # instead of being told that the port is taken.
    allow_reuse_address = os.name != "nt"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    default_port = int(os.environ.get("PORT", "8040"))
    public_env = os.environ.get("CRUST_STUDIO_PUBLIC", "").lower() in ("1", "true", "yes")
    default_host = os.environ.get("CRUST_STUDIO_HOST", "0.0.0.0" if public_env else "127.0.0.1")
    parser.add_argument("--host", default=default_host)
    parser.add_argument("--port", type=int, default=default_port)
    parser.add_argument("--public", action="store_true", default=public_env)
    parser.add_argument("--site", choices=gateway.SITES,
                        help="always serve this site, instead of choosing by host name")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    with StudioServer((args.host, args.port), LocalHandler) as server:
        server.public_mode = bool(args.public)
        server.site = args.site
        mode = "public cloud" if server.public_mode else "local loopback"
        print(f"Crust Studio ({mode}): http://{args.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
