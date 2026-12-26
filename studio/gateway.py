"""Host routing for the public Crust sites. One process serves all of them.

  crust.trade, www.crust.trade   the website, /SKILL.md, /install.sh and /mcp
  benchmarks.crust.trade         the live benchmark page
  install.crust.trade            the installer script, as plain text
  studio.crust.trade             Crust Studio
  any other host                 Crust Studio, as before

The other hosts expose no Studio API. Only POST /mcp and
GET /api/health pass through, and crust.trade has its own few
routes for sign-in, Clawd and the terminal (site_app.py).
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

SITE_ROOT = Path(__file__).resolve().parents[1] / "site"
RESEARCH_HOSTS = frozenset({"research.crust.trade"})
MCP_HOSTS = frozenset({"mcp.crust.trade"})
LANDING_HOSTS = frozenset({"crust.trade", "www.crust.trade"})
BENCHMARK_HOSTS = frozenset({"benchmarks.crust.trade"})
INSTALL_HOSTS = frozenset({"install.crust.trade"})
SITES = ("studio", "landing", "benchmarks", "install", "mcp", "research")
STUDIO_URL = "https://studio.crust.trade/"

TYPES = {
    ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
    ".webp": "image/webp", ".woff2": "font/woff2", ".md": "text/markdown; charset=utf-8",
    ".txt": "text/plain; charset=utf-8", ".sh": "text/plain; charset=utf-8",
    ".xml": "application/xml; charset=utf-8", ".json": "application/json",
    ".mp4": "video/mp4",
}
SHORT_CACHE = "public, max-age=300, must-revalidate"
ALIASES = {"/": "/index.html", "/skill.md": "/SKILL.md", "/install": "/install.sh",
           "/favicon.ico": "/brand/favicon.svg"}
REDIRECTS = {"/studio": STUDIO_URL, "/studio/": STUDIO_URL}
# The benchmark page reads public GitHub data from the visitor's browser.
GITHUB_DATA_PAGES = frozenset({"/benchmarks.html"})
# These older pages keep their scripts inline.
INLINE_SCRIPT_PAGES = frozenset({"/compiler.html", "/evidence.html", "/institutional.html", "/brand.html"})


def _load() -> dict:
    """Fixed table of public files, so a request path never reaches the disk."""
    files = {}
    for path in sorted(SITE_ROOT.rglob("*")):
        media = TYPES.get(path.suffix)
        if path.is_file() and media:
            body = path.read_bytes()
            files["/" + path.relative_to(SITE_ROOT).as_posix()] = (
                body, media, '"' + hashlib.sha256(body).hexdigest()[:20] + '"')
    return files


_FILES: dict | None = None


def files() -> dict:
    global _FILES
    if _FILES is None:
        _FILES = _load()
    return _FILES


def site_for(host: str | None) -> str:
    name = (host or "").rsplit(":", 1)[0].strip().rstrip(".").lower()
    if name in RESEARCH_HOSTS:
        return "research"
    if name in MCP_HOSTS:
        return "mcp"
    if name in LANDING_HOSTS:
        return "landing"
    if name in BENCHMARK_HOSTS:
        return "benchmarks"
    if name in INSTALL_HOSTS:
        return "install"
    return "studio"


def client_key(headers, peer: str) -> str:
    """Caller address for rate limits.

    Behind a hosting proxy every request arrives from the proxy, so all callers
    would share one limit. Read the header that the platform itself sets, and
    only on that platform, because anyone can send these headers elsewhere.
    """
    header = "CF-Connecting-IP" if os.environ.get("RENDER") else \
        "X-Real-IP" if os.environ.get("RAILWAY_ENVIRONMENT_ID") else None
    value = (headers.get(header) or "").strip() if header else ""
    return value[:64] or peer


def _csp(path: str) -> str:
    script = "'self' 'unsafe-inline'" if path in INLINE_SCRIPT_PAGES else "'self'"
    connect = "'self'"
    if path in GITHUB_DATA_PAGES:
        connect += " https://api.github.com https://raw.githubusercontent.com"
    frame = "frame-src https://*.e2b.app https://*.e2b.dev; " if path == "/terminal.html" else ""
    return (f"default-src 'none'; {frame}script-src {script}; style-src 'self' 'unsafe-inline'; "
            f"connect-src {connect}; img-src 'self' data:; media-src 'self'; font-src 'self'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'none'")


def _byte_range(header: str, size: int):
    """Parse one Range request. None means send the whole file; False means 416."""
    header = header.strip()
    if not header.startswith("bytes=") or "," in header:
        return None
    start_s, dash, end_s = header[6:].strip().partition("-")
    if not dash or (not start_s and not end_s):
        return None
    try:
        if not start_s:
            suffix = int(end_s)
            if suffix <= 0:
                return False
            start, end = max(size - suffix, 0), size - 1
        else:
            start = int(start_s)
            end = int(end_s) if end_s else size - 1
    except ValueError:
        return None
    if start < 0 or start >= size or end < start:
        return False
    return start, min(end, size - 1)


def respond(site: str, path: str, etag: str | None = None, range_header: str | None = None):
    """Return (status, body, headers) for a GET on the website or installer host."""
    if site == "research" and path == "/":
        path = "/research.html"
    if site == "mcp" and path == "/":
        path = "/mcp-portal.html"
    if site == "install":
        path = "/install.sh" if path in ("/", "/install", "/install.sh") else path
        if path not in ("/install.sh", "/robots.txt"):
            return 404, b"Not found. The installer is at https://install.crust.trade\n", [
                ("Content-Type", TYPES[".txt"])]
    if site == "benchmarks" and path == "/":
        path = "/benchmarks.html"
    if site == "landing" and path in ("/claim", "/claim/"):
        return 302, b"", [("Location", "https://bounty.crust.trade/claim"), ("Cache-Control", "no-store")]
    if path in REDIRECTS:
        return 302, b"", [("Location", REDIRECTS[path])]
    path = ALIASES.get(path, path)
    if path not in files() and path + ".html" in files():
        path += ".html"
    if path not in files():
        body = files().get("/404.html", (b"Not found.\n",))[0]
        return 404, body, [("Content-Type", TYPES[".html"]), ("Content-Security-Policy", _csp(path)),
                           ("Cache-Control", "no-store")]
    body, media, tag = files()[path]
    headers = [("Content-Type", media), ("ETag", tag), ("Cache-Control", SHORT_CACHE),
               ("Content-Security-Policy", _csp(path))]
    video = media == "video/mp4"
    if video:
        headers.append(("Accept-Ranges", "bytes"))
    if etag == tag or etag == "W/" + tag:
        return 304, b"", headers
    # Safari asks for byte ranges before it plays a video.
    if video and range_header:
        span = _byte_range(range_header, len(body))
        if span is False:
            headers.append(("Content-Range", f"bytes */{len(body)}"))
            return 416, b"", headers
        if span is not None:
            start, end = span
            headers.append(("Content-Range", f"bytes {start}-{end}/{len(body)}"))
            return 206, body[start:end + 1], headers
    return 200, body, headers
