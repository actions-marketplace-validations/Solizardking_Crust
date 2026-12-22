"""Run Crust Studio locally (127.0.0.1:8040) or in hosted cloud mode (CRUST_STUDIO_PUBLIC=1)."""
from __future__ import annotations

import argparse
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from compiler.errors import CompileError
from crustcli.codegen import list_templates
from crustcli.github_app import (
    build_oauth_authorize_url,
    delete_oauth_session,
    exchange_oauth_code,
    get_app_info,
    get_oauth_session,
    handle_webhook,
    list_installed_repositories,
    oauth_config,
)
import secrets
from studio.playground import crust_reference, studio_health
from studio.service import dispatch, examples
from studio.workbench import load_benchmarks
from studio import hub

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent
CRUST_MD = ROOT / "CRUST.md"
CRUST_MD_ROUTES = {"/CRUST.md", "/crust.md"}
MARKDOWN_TYPE = "text/markdown; charset=utf-8"
MAX_BODY = 24576
LARGE_BODY_ROUTES = {
    "/api/solana/deploy", "/api/github/push", "/api/github/scaffold",
    "/api/github/webhook", "/api/compile-native", "/api/e2b/run",
    "/api/e2b/computer/push", "/api/e2b/interpreter", "/api/pipeline",
    "/api/sbpf/disassemble", "/api/clawd/prove", "/api/solana/multisig-proposal",
    "/api/pq/attest",
}
MAX_LARGE_BODY = 524288
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/studio.css": ("studio.css", "text/css; charset=utf-8"),
    "/studio.js": ("studio.js", "text/javascript; charset=utf-8"),
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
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
    "/api/solana/keygen",
    "/api/solana/balance",
    "/api/solana/airdrop",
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
            "connect-src 'self'; img-src 'self' data: https://avatars.githubusercontent.com; "
            "frame-src https://*.e2b.app https://*.e2b.dev; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        )
        for k, v in (extra_headers or []):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(payload)

    def json(self, status, payload, extra_headers=None):
        self.reply(status, json.dumps(payload, ensure_ascii=True).encode(), "application/json", extra_headers)

    def do_GET(self):
        if not self.allowed():
            return self.json(403, {"error": "Localhost host required."})
        parsed_req = urlparse(self.path)
        path = parsed_req.path
        if path in hub.GET_ROUTES:
            try:
                return self.json(200, hub.hub_get(path, parse_qs(parsed_req.query, keep_blank_values=True)))
            except ValueError as exc:
                return self.json(422, {"error": str(exc)})
        if path == "/api/health":
            return self.json(200, studio_health())
        if path == "/api/examples":
            return self.json(200, examples())
        if path == "/api/templates":
            return self.json(200, {"templates": list_templates()})
        if path == "/api/reference":
            return self.json(200, crust_reference())
        if path == "/api/benchmarks":
            return self.json(200, load_benchmarks())
        if path == "/api/github/app":
            try:
                info = get_app_info()
                info["oauth"] = oauth_config()
                return self.json(200, info)
            except Exception as exc:
                return self.json(502, {"error": str(exc)})
        if path == "/api/github/installations":
            try:
                return self.json(200, list_installed_repositories())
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
                url, state = build_oauth_authorize_url()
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
        if path not in STATIC:
            return self.json(404, {"error": "Unknown route."})
        file, media = STATIC[path]
        extra = []
        if path == "/":
            _, extra = self._user_id()
        self.reply(200, (BASE / file).read_bytes(), media, extra)

    def do_POST(self):
        path = self.path.split("?", 1)[0]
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
            hub_token = hub.token_from_headers(self.headers) if is_hub else None
            hub_client = self.client_address[0] if self.client_address else "local"
            if path == "/mcp":
                return self._mcp(body, hub_token, hub_client)
            if is_hub:
                return self.json(200, hub.hub_post(path, body, hub_token, hub_client), uid_headers)
            if path == "/api/github/logout":
                delete_oauth_session(self._cookie("crust_gh_session"))
                return self.json(200, {"status": "logged_out"}, [
                    ("Set-Cookie", "crust_gh_session=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0")
                ])
            if is_webhook:
                event = self.headers.get("X-GitHub-Event", "ping")
                sig = self.headers.get("X-Hub-Signature-256")
                result = handle_webhook(event, body, raw_bytes, sig)
            else:
                if path == "/api/github/push" and isinstance(body, dict) and not body.get("github_token"):
                    sess = get_oauth_session(self._cookie("crust_gh_session"))
                    if sess and sess.get("access_token"):
                        body = dict(body, github_token=sess["access_token"])
                if path.startswith("/api/e2b/computer/") and isinstance(body, dict):
                    body = dict(body, _owner_id=uid)
                result = dispatch(path, body)
        except hub.HubRateLimitError as exc:
            return self.json(429, {"error": str(exc), "retry_after": exc.retry_after},
                             list(uid_headers) + [("Retry-After", str(exc.retry_after))])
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

    def _mcp(self, message, token=None, client="local"):
        try:
            status, payload = hub.mcp_handle(message, token=token, client=client)
        except Exception:
            status, payload = 500, {"jsonrpc": "2.0", "id": None,
                                    "error": {"code": -32603, "message": "Internal error."}}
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    default_port = int(os.environ.get("PORT", "8040"))
    public_env = os.environ.get("CRUST_STUDIO_PUBLIC", "").lower() in ("1", "true", "yes")
    default_host = os.environ.get("CRUST_STUDIO_HOST", "0.0.0.0" if public_env else "127.0.0.1")
    parser.add_argument("--host", default=default_host)
    parser.add_argument("--port", type=int, default=default_port)
    parser.add_argument("--public", action="store_true", default=public_env)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    with ThreadingHTTPServer((args.host, args.port), LocalHandler) as server:
        server.public_mode = bool(args.public)
        mode = "public cloud" if server.public_mode else "local loopback"
        print(f"Crust Studio ({mode}): http://{args.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
