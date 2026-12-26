"""Bounded, sanitized Crust Bot Hub for Crust Studio (stdlib only).

Opt-in bot directory, sanitized CTC1 preview receipt board, a fixed read-only
GitHub feed for Solizardking/Crust, receipt-to-Markdown mirror formatting, and a
small Streamable HTTP JSON-RPC 2.0 MCP endpoint. Nothing here executes uploaded
code, runs shells, or fetches caller-supplied URLs. A stored receipt or a
matching ELF hash is evidence of a reported run, not a proof.
"""
from __future__ import annotations

from collections import OrderedDict, deque
import copy
import hashlib
import hmac
import math
import secrets
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request

from studio import toolchain

REPO = "Solizardking/Crust"
RECEIPT_SCHEMA = "crust/ctc1-developer-preview/v1"
BASELINE_SHA = "41ac10eaec24449a03c206cd5fa4c7205aeb2c7b"
BASELINE_ELF_SHA256 = "3dcd429c04de41885be6747ee3b79aa0c55a5a2dd14e0aae2d3753dea1f20793"
BASELINE_ELF_SIZE = 880
EVIDENCE_NOTE = "matching hash is not a proof"
LANES = ("python-replay", "litesvm", "lean-4.36.0", "agave-localnet", "rootbit-bridge")
LEAN_STATUSES = ("kernel_checked", "not_run", "failed")
MAX_BOTS = 200
MAX_RECEIPTS = 500
GITHUB_CACHE_SECONDS = 60
GITHUB_TIMEOUT = 8
GITHUB_MAX_BYTES = 1_000_000
GITHUB_MAX_ITEMS = 30
MCP_PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
MCP_SERVER_INFO = {"name": "crust-bot-hub", "version": "0.2.0", "title": "Crust"}
STATE_SCHEMA = "crust/bot-hub-state/v1"

HANDLE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,31}$")
MUSEBOOK_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,31}$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
RECEIPT_ID_RE = re.compile(r"^rcpt-[0-9]{6,12}$")
SECRET_MARKERS = ("ghp_", "github_pat_", "gho_", "ghu_", "ghs_", "ghr_", "sk-", "bearer ",
                  "-----begin", "xoxb-", "xoxp-")
PATH_MARKERS = ("/users/", "/home/", "/tmp/", "/private/", "/var/folders/", "c:\\", "file://")

GET_ROUTES = ("/api/hub/bots", "/api/hub/receipts", "/api/hub/github")
POST_ROUTES = ("/api/hub/bots", "/api/hub/register", "/api/hub/receipts",
               "/api/hub/github-mirror", "/mcp")

BOT_REQUIRED = ("handle", "name", "git_sha", "lanes")
BOT_OPTIONAL = ("musebook_handle", "description")
RECEIPT_REQUIRED = (
    "handle", "schema", "git_sha", "dirty", "elf_size_bytes", "elf_sha256",
    "litesvm_passed", "cases_total", "cases_rejected", "rejections_balances_unchanged",
    "lean_status", "deployed",
)
RECEIPT_OPTIONAL = ("note",)


class HubError(ValueError):
    """Rejected hub request; message is safe to return to the caller."""
    status = 422


class HubAuthError(HubError):
    """Missing (401) or wrong (403) per-bot registration token."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class HubRateLimitError(HubError):
    """Write rate limit exceeded (429)."""
    status = 429

    def __init__(self, retry_after: int):
        super().__init__("Rate limit exceeded; retry later.")
        self.retry_after = retry_after


# ---------------------------------------------------------------- sanitization

def _reject_leaks(value: str, field: str) -> None:
    lowered = value.lower()
    for marker in SECRET_MARKERS:
        if marker in lowered:
            raise HubError(f"{field} looks like it contains a secret or token.")
    for marker in PATH_MARKERS:
        if marker in lowered:
            raise HubError(f"{field} looks like it contains an absolute local path.")


def _text(value, field, minimum, maximum, multiline=False):
    if type(value) is not str:
        raise HubError(f"{field} must be a string.")
    text = value.strip()
    if not minimum <= len(text) <= maximum:
        raise HubError(f"{field} must contain {minimum}-{maximum} characters.")
    for ch in text:
        code = ord(ch)
        if code == 0x7F or (code < 0x20 and not (multiline and ch in "\n\t")):
            raise HubError(f"{field} contains control characters.")
    _reject_leaks(text, field)
    return text


def _pattern(value, field, regex, message):
    if type(value) is not str or not regex.fullmatch(value):
        raise HubError(f"{field} {message}")
    _reject_leaks(value, field)
    return value


def _bool(value, field):
    if type(value) is not bool:
        raise HubError(f"{field} must be a boolean.")
    return value


def _int(value, field, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise HubError(f"{field} must be an integer between {minimum} and {maximum}.")
    return value


def _fields(body, required, optional=()):
    if type(body) is not dict:
        raise HubError("JSON object body expected.")
    keys = set(body)
    if not set(required) <= keys or not keys <= set(required) | set(optional):
        raise HubError("Unexpected or missing request fields.")


MAX_HUB_SCAN_VALUES = 8192


def _scan_strings(value, field="request", depth=0, walked=None):
    if walked is None:
        walked = [0]
    walked[0] += 1
    if walked[0] > MAX_HUB_SCAN_VALUES:
        raise HubError("Request has too many values.")
    if depth > 8:
        raise HubError("Request is nested too deeply.")
    if type(value) is str:
        _reject_leaks(value, field)
    elif type(value) is dict:
        for k, v in value.items():
            _scan_strings(k, field, depth + 1, walked)
            _scan_strings(v, field, depth + 1, walked)
    elif type(value) is list:
        for v in value:
            _scan_strings(v, field, depth + 1, walked)


def validate_bot(body) -> dict:
    _fields(body, BOT_REQUIRED, BOT_OPTIONAL)
    card = {
        "handle": _pattern(body["handle"], "handle", HANDLE_RE,
                           "must match ^[a-z0-9][a-z0-9_-]{1,31}$."),
        "name": _text(body["name"], "name", 1, 80),
        "git_sha": _pattern(body["git_sha"], "git_sha", SHA_RE,
                            "must be a 40-character lowercase hex commit SHA."),
    }
    lanes = body["lanes"]
    if type(lanes) is not list or len(lanes) > len(LANES):
        raise HubError("lanes must be a list.")
    if any(type(l) is not str for l in lanes) or any(l not in LANES for l in lanes) \
            or len(set(lanes)) != len(lanes):
        raise HubError("lanes must be distinct values from " + ", ".join(LANES) + ".")
    card["lanes"] = [l for l in LANES if l in lanes]
    if "musebook_handle" in body and body["musebook_handle"] is not None:
        card["musebook_handle"] = _pattern(
            body["musebook_handle"], "musebook_handle", MUSEBOOK_RE,
            "must match ^[a-z0-9][a-z0-9_.-]{0,31}$.")
    if "description" in body and body["description"] is not None:
        card["description"] = _text(body["description"], "description", 0, 300, multiline=True)
    return card


def validate_receipt(body) -> dict:
    _fields(body, RECEIPT_REQUIRED, RECEIPT_OPTIONAL)
    if body["schema"] != RECEIPT_SCHEMA:
        raise HubError(f"schema must be {RECEIPT_SCHEMA}.")
    if _bool(body["deployed"], "deployed") is not False:
        raise HubError("deployed must be false; the hub only records local runs.")
    total = _int(body["cases_total"], "cases_total", 0, 1_000_000)
    rejected = _int(body["cases_rejected"], "cases_rejected", 0, 1_000_000)
    if rejected > total:
        raise HubError("cases_rejected cannot exceed cases_total.")
    if type(body["lean_status"]) is not str or body["lean_status"] not in LEAN_STATUSES:
        raise HubError("lean_status must be kernel_checked, not_run, or failed.")
    summary = {
        "handle": _pattern(body["handle"], "handle", HANDLE_RE,
                           "must match ^[a-z0-9][a-z0-9_-]{1,31}$."),
        "schema": RECEIPT_SCHEMA,
        "git_sha": _pattern(body["git_sha"], "git_sha", SHA_RE,
                            "must be a 40-character lowercase hex commit SHA."),
        "dirty": _bool(body["dirty"], "dirty"),
        "elf_size_bytes": _int(body["elf_size_bytes"], "elf_size_bytes", 1, 10_485_760),
        "elf_sha256": _pattern(body["elf_sha256"], "elf_sha256", SHA256_RE,
                               "must be a 64-character lowercase hex SHA-256."),
        "litesvm_passed": _bool(body["litesvm_passed"], "litesvm_passed"),
        "cases_total": total,
        "cases_rejected": rejected,
        "rejections_balances_unchanged": _bool(
            body["rejections_balances_unchanged"], "rejections_balances_unchanged"),
        "lean_status": body["lean_status"],
        "deployed": False,
    }
    if "note" in body and body["note"] is not None:
        summary["note"] = _text(body["note"], "note", 0, 280, multiline=True)
    summary["matches_baseline_41ac10e"] = (
        summary["git_sha"] == BASELINE_SHA
        and summary["dirty"] is False
        and summary["elf_size_bytes"] == BASELINE_ELF_SIZE
        and summary["elf_sha256"] == BASELINE_ELF_SHA256
    )
    summary["evidence_note"] = EVIDENCE_NOTE
    return summary


# ----------------------------------------------------------------------- store

class HubStore:
    def __init__(self, state_path: str | None = None):
        self.lock = threading.RLock()
        self.state_path = state_path or None
        self.bots: "OrderedDict[str, dict]" = OrderedDict()
        self.receipts: "OrderedDict[str, dict]" = OrderedDict()
        self.receipt_seq = 0
        self._load()

    def _load(self):
        if not self.state_path or not os.path.exists(self.state_path):
            return
        try:
            with open(self.state_path, encoding="utf-8") as fh:
                data = json.load(fh)
            if type(data) is not dict or data.get("schema") != STATE_SCHEMA:
                return
            for card in data.get("bots", [])[-MAX_BOTS:]:
                if type(card) is not dict:
                    raise HubError("Invalid stored bot card.")
                digest = card.get("token_sha256")
                clean = validate_bot({k: v for k, v in card.items() if k != "token_sha256"})
                # A card without a valid digest can never be updated or spoofed-checked;
                # it stays listed but is locked (no token can match).
                clean["token_sha256"] = digest if type(digest) is str and SHA256_RE.fullmatch(digest) else ""
                self.bots[clean["handle"]] = clean
            for item in data.get("receipts", [])[-MAX_RECEIPTS:]:
                rid = item.get("id")
                if type(rid) is not str or not RECEIPT_ID_RE.fullmatch(rid):
                    continue
                body = {k: item[k] for k in RECEIPT_REQUIRED + RECEIPT_OPTIONAL if k in item}
                clean = validate_receipt(body)
                clean["id"] = rid
                self.receipts[rid] = clean
                self.receipt_seq = max(self.receipt_seq, int(rid[5:]))
        except (OSError, ValueError, TypeError, AttributeError):
            # A corrupt or tampered state file is ignored rather than served.
            self.bots.clear()
            self.receipts.clear()
            self.receipt_seq = 0

    def _save(self):
        if not self.state_path:
            return
        tmp = self.state_path + ".tmp"
        data = {"schema": STATE_SCHEMA, "bots": list(self.bots.values()),
                "receipts": list(self.receipts.values())}
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=True, sort_keys=True)
        os.replace(tmp, self.state_path)

    def register(self, body, token=None) -> dict:
        body, token = _split_token(body, token)
        card = validate_bot(body)
        with self.lock:
            existing = self.bots.get(card["handle"])
            if existing is not None:
                _require_token(existing.get("token_sha256", ""), token, card["handle"])
                stored = dict(card, token_sha256=existing.get("token_sha256", ""))
                self.bots[card["handle"]] = stored
                self._save()
                return {"status": "updated", "bot": _public_bot(stored), "count": len(self.bots)}
            raw = secrets.token_urlsafe(32)
            stored = dict(card, token_sha256=_digest(raw))
            self.bots[card["handle"]] = stored
            while len(self.bots) > MAX_BOTS:
                self.bots.popitem(last=False)
            self._save()
            # bot_token is returned exactly once; only its SHA-256 digest is kept.
            return {"status": "registered", "bot": _public_bot(stored), "count": len(self.bots),
                    "bot_token": raw,
                    "bot_token_note": "Store this token now; it is shown only once and is required to update this handle or publish receipts under it."}

    def list_bots(self, q: str | None = None) -> dict:
        with self.lock:
            bots = [_public_bot(b) for b in self.bots.values()]
        if q:
            needle = q.lower()
            bots = [b for b in bots if needle in b["handle"].lower()
                    or needle in b["name"].lower()
                    or needle in b.get("description", "").lower()]
        return {"repo": REPO, "count": len(bots), "bots": bots,
                "capacity": MAX_BOTS, "lanes": list(LANES)}

    def publish(self, body, token=None) -> dict:
        body, token = _split_token(body, token)
        summary = validate_receipt(body)
        with self.lock:
            owner = self.bots.get(summary["handle"])
            if owner is not None:
                _require_token(owner.get("token_sha256", ""), token, summary["handle"])
            self.receipt_seq += 1
            summary["id"] = f"rcpt-{self.receipt_seq:06d}"
            self.receipts[summary["id"]] = summary
            while len(self.receipts) > MAX_RECEIPTS:
                self.receipts.popitem(last=False)
            self._save()
            return {"status": "stored", "receipt": copy.deepcopy(summary),
                    "count": len(self.receipts)}

    def list_receipts(self, git_sha: str | None = None, handle: str | None = None) -> dict:
        with self.lock:
            items = [copy.deepcopy(r) for r in self.receipts.values()]
        if git_sha:
            items = [r for r in items if r["git_sha"] == git_sha]
        if handle:
            items = [r for r in items if r["handle"] == handle]
        return {"repo": REPO, "count": len(items), "receipts": items,
                "capacity": MAX_RECEIPTS, "evidence_note": EVIDENCE_NOTE}

    def get_receipt(self, rid: str) -> dict:
        with self.lock:
            if rid not in self.receipts:
                raise HubError("Unknown receipt id.")
            return copy.deepcopy(self.receipts[rid])


_STORE: HubStore | None = None
_STORE_LOCK = threading.Lock()


def get_store() -> HubStore:
    global _STORE
    with _STORE_LOCK:
        path = os.environ.get("CRUST_HUB_STATE_PATH") or None
        if _STORE is None or _STORE.state_path != path:
            _STORE = HubStore(path)
        return _STORE


def reset_store(state_path: str | None = None) -> HubStore:
    """Replace the process store (tests)."""
    global _STORE
    with _STORE_LOCK:
        _STORE = HubStore(state_path)
        return _STORE


# ------------------------------------------------------------------ bot tokens

TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{16,128}$")
PRIVATE_BOT_FIELDS = ("token_sha256", "bot_token")


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _public_bot(card: dict) -> dict:
    return {k: copy.deepcopy(v) for k, v in card.items() if k not in PRIVATE_BOT_FIELDS}


def _split_token(body, header_token):
    """Remove an optional body bot_token before public-field validation."""
    if type(body) is dict and "bot_token" in body:
        body_token = body["bot_token"]
        body = {k: v for k, v in body.items() if k != "bot_token"}
        if header_token is None:
            header_token = body_token
        elif body_token != header_token:
            raise HubAuthError(403, "Conflicting bot tokens supplied.")
    return body, header_token


def token_from_headers(headers) -> str | None:
    """Extract a bot token from Authorization: Bearer or X-Crust-Bot-Token."""
    if headers is None:
        return None
    found = []
    auth = headers.get("Authorization")
    if auth:
        parts = auth.strip().split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
            found.append(parts[1].strip())
        else:
            raise HubAuthError(401, "Authorization header must be 'Bearer <bot token>'.")
    xtok = headers.get("X-Crust-Bot-Token")
    if xtok and xtok.strip():
        found.append(xtok.strip())
    if len(set(found)) > 1:
        raise HubAuthError(403, "Conflicting bot tokens supplied.")
    return found[0] if found else None


def _require_token(stored_digest: str, token, handle: str) -> None:
    if token is None or token == "":
        raise HubAuthError(401, f"Handle '{handle}' is registered; its bot token is required.")
    ok = (type(token) is str and bool(TOKEN_RE.fullmatch(token))
          and type(stored_digest) is str and bool(SHA256_RE.fullmatch(stored_digest))
          and hmac.compare_digest(_digest(token), stored_digest))
    if not ok:
        raise HubAuthError(403, f"Bot token does not match handle '{handle}'.")


def require_registered_bot(token) -> str:
    """Return the handle for a registered bot token, or raise HubAuthError."""
    if token is None or token == "":
        raise HubAuthError(401, "A registered bot token is required.")
    if type(token) is not str or not TOKEN_RE.fullmatch(token):
        raise HubAuthError(403, "Bot token is not valid.")
    digest = _digest(token)
    store = get_store()
    with store.lock:
        for handle, card in store.bots.items():
            stored = card.get("token_sha256", "")
            if type(stored) is str and SHA256_RE.fullmatch(stored) and hmac.compare_digest(digest, stored):
                return handle
    raise HubAuthError(403, "Bot token does not match a registered bot.")


# --------------------------------------------------------------- rate limiting

def _env_number(name, default, cast, minimum):
    raw = os.environ.get(name, "")
    try:
        value = cast(raw) if raw else default
    except ValueError:
        return default
    return value if value >= minimum else default


class SlidingWindowLimiter:
    """Thread-safe sliding-window limiter keyed by client."""

    def __init__(self, limit=None, window=None, clock=None):
        self.limit = limit
        self.window = window
        self.clock = clock or time.monotonic
        self.events: dict = {}
        self.lock = threading.Lock()

    def _limits(self):
        limit = self.limit if self.limit is not None else _env_number("CRUST_HUB_WRITE_LIMIT", 30, int, 1)
        window = self.window if self.window is not None else _env_number("CRUST_HUB_WRITE_WINDOW_S", 60.0, float, 0.001)
        return limit, window

    def _window(self, key: str, now: float, window: float):
        q = self.events.setdefault(key, deque())
        while q and now - q[0] >= window:
            q.popleft()
        return q

    def peek(self, key: str) -> None:
        """Raise if the next hit would exceed the limit, without recording it."""
        limit, window = self._limits()
        now = self.clock()
        with self.lock:
            q = self._window(key, now, window)
            if len(q) >= limit:
                raise HubRateLimitError(max(1, math.ceil(window - (now - q[0]))))

    def check(self, key: str) -> None:
        limit, window = self._limits()
        now = self.clock()
        with self.lock:
            q = self._window(key, now, window)
            if len(q) >= limit:
                raise HubRateLimitError(max(1, math.ceil(window - (now - q[0]))))
            q.append(now)
            if len(self.events) > 10_000:
                for k in [k for k, v in self.events.items() if not v or now - v[-1] >= window]:
                    self.events.pop(k, None)


_LIMITER = SlidingWindowLimiter()
_TOOL_LIMITER = SlidingWindowLimiter(60, 60.0)
# New handles are cheap to mint, so registration is tighter than ordinary hub writes.
NEW_HANDLE_CLIENT_LIMITER = SlidingWindowLimiter(3, 600.0)
NEW_HANDLE_GLOBAL_LIMITER = SlidingWindowLimiter(20, 60.0)


def configure_limiter(limit=None, window=None, clock=None) -> SlidingWindowLimiter:
    """Reset the write limiter, optionally injecting limits or a clock (tests)."""
    global _LIMITER
    _LIMITER = SlidingWindowLimiter(limit, window, clock)
    reset_new_handle_limiters(clock=clock)
    return _LIMITER


def reset_new_handle_limiters(client_limit=3, client_window=600.0, global_limit=20, global_window=60.0, clock=None):
    """Reset the new-handle registration limiters (tests)."""
    global NEW_HANDLE_CLIENT_LIMITER, NEW_HANDLE_GLOBAL_LIMITER
    NEW_HANDLE_CLIENT_LIMITER = SlidingWindowLimiter(client_limit, client_window, clock)
    NEW_HANDLE_GLOBAL_LIMITER = SlidingWindowLimiter(global_limit, global_window, clock)


# ---------------------------------------------------------------------- GitHub

_GH_CACHE = {"at": 0.0, "value": None}
_GH_LOCK = threading.Lock()
_ISSUES_URL = f"https://api.github.com/repos/{REPO}/issues?state=all&per_page={GITHUB_MAX_ITEMS}"


def _default_fetcher(url: str):
    if url != _ISSUES_URL:
        raise HubError("Only the fixed Solizardking/Crust feed URL is allowed.")
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "crust-bot-hub",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    with urllib.request.urlopen(req, timeout=GITHUB_TIMEOUT) as resp:
        raw = resp.read(GITHUB_MAX_BYTES + 1)
    if len(raw) > GITHUB_MAX_BYTES:
        raise ValueError("GitHub response too large.")
    return json.loads(raw)


def _safe_text(value, maximum):
    if type(value) is not str:
        return ""
    cleaned = "".join(ch for ch in value if ord(ch) >= 0x20 and ord(ch) != 0x7F)
    return cleaned[:maximum]


def _feed_item(item):
    if type(item) is not dict or type(item.get("number")) is not int:
        return None
    user = item.get("user") if type(item.get("user")) is dict else {}
    kind = "pull_request" if type(item.get("pull_request")) is dict else "issue"
    route = "pull" if kind == "pull_request" else "issues"
    return {
        "kind": kind,
        "number": item["number"],
        "title": _safe_text(item.get("title"), 200),
        "state": _safe_text(item.get("state"), 16),
        "author": _safe_text(user.get("login"), 64),
        "html_url": f"https://github.com/{REPO}/{route}/{item['number']}",
        "updated_at": _safe_text(item.get("updated_at"), 32),
    }


def github_feed(fetcher=None, use_cache: bool = True) -> dict:
    now = time.monotonic()
    with _GH_LOCK:
        if use_cache and _GH_CACHE["value"] is not None and now - _GH_CACHE["at"] < GITHUB_CACHE_SECONDS:
            return copy.deepcopy(_GH_CACHE["value"])
    fetch = fetcher or _default_fetcher
    try:
        raw = fetch(_ISSUES_URL)
        if type(raw) is not list:
            raise ValueError("unexpected GitHub payload")
        items = [x for x in (_feed_item(i) for i in raw[:GITHUB_MAX_ITEMS]) if x]
        value = {"status": "ok", "repo": REPO, "items": items,
                 "source": "github-rest-issues", "cached_seconds": GITHUB_CACHE_SECONDS}
    except Exception as exc:  # offline, rate limited, malformed: degrade gracefully
        reason = type(exc).__name__
        if isinstance(exc, urllib.error.HTTPError):
            reason = f"HTTP {exc.code}"
        return {"status": "unavailable", "repo": REPO, "items": [],
                "reason": f"GitHub feed unavailable ({reason})."}
    if use_cache:
        with _GH_LOCK:
            _GH_CACHE["at"] = time.monotonic()
            _GH_CACHE["value"] = copy.deepcopy(value)
    return value


def clear_github_cache():
    with _GH_LOCK:
        _GH_CACHE["at"] = 0.0
        _GH_CACHE["value"] = None


def _md(text: str) -> str:
    out = text.replace("\\", "\\\\").replace("|", "\\|")
    return out.replace("<", "&lt;").replace(">", "&gt;").replace("\n", " ")


def receipt_markdown(receipt: dict) -> str:
    tick = chr(96)
    def c(v):
        return f"{tick}{v}{tick}"
    lines = [
        f"### Crust Bot Hub receipt {c(receipt['id'])} from {c(receipt['handle'])}",
        "",
        "| Field | Value |",
        "|---|---|",
        f"| schema | {c(receipt['schema'])} |",
        f"| git_sha | {c(receipt['git_sha'])} |",
        f"| dirty | {c(str(receipt['dirty']).lower())} |",
        f"| elf_size_bytes | {receipt['elf_size_bytes']} |",
        f"| elf_sha256 | {c(receipt['elf_sha256'])} |",
        f"| litesvm_passed | {c(str(receipt['litesvm_passed']).lower())} |",
        f"| cases_total | {receipt['cases_total']} |",
        f"| cases_rejected | {receipt['cases_rejected']} |",
        f"| rejections_balances_unchanged | {c(str(receipt['rejections_balances_unchanged']).lower())} |",
        f"| lean_status | {c(receipt['lean_status'])} |",
        f"| deployed | {c('false')} |",
        f"| matches_baseline_41ac10e | {c(str(receipt['matches_baseline_41ac10e']).lower())} |",
    ]
    if receipt.get("note"):
        lines += ["", f"Note: {_md(receipt['note'])}"]
    lines += ["", f"_{EVIDENCE_NOTE}. Self-reported by the bot; runtime replay and scoped "
              "Lean kernel checking are separate evidence._"]
    return "\n".join(lines) + "\n"


def _default_mirror_poster(token: str, issue: int, markdown: str) -> dict:
    url = f"https://api.github.com/repos/{REPO}/issues/{issue}/comments"
    req = urllib.request.Request(url, data=json.dumps({"body": markdown}).encode(), method="POST", headers={
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "User-Agent": "crust-bot-hub",
    })
    with urllib.request.urlopen(req, timeout=GITHUB_TIMEOUT) as resp:
        data = json.loads(resp.read(GITHUB_MAX_BYTES))
    return {"comment_url": _safe_text(data.get("html_url"), 200) if type(data) is dict else ""}


def github_mirror(body, store: HubStore | None = None, poster=None) -> dict:
    _fields(body, (), ("receipt_id", "receipt"))
    if ("receipt_id" in body) == ("receipt" in body):
        raise HubError("Provide exactly one of receipt_id or receipt.")
    store = store or get_store()
    if "receipt_id" in body:
        rid = _pattern(body["receipt_id"], "receipt_id", RECEIPT_ID_RE, "is not a valid receipt id.")
        receipt = store.get_receipt(rid)
    else:
        receipt = validate_receipt(body["receipt"])
        receipt["id"] = "rcpt-000000"
    markdown = receipt_markdown(receipt)
    result = {"mirrored": False, "repo": REPO, "markdown": markdown,
              "receipt_id": receipt["id"] if "receipt_id" in body else None}
    token = os.environ.get("CRUST_GITHUB_HUB_TOKEN", "")
    issue = os.environ.get("CRUST_GITHUB_HUB_ISSUE", "")
    if not token or not issue:
        result["reason"] = "Mirroring disabled: CRUST_GITHUB_HUB_TOKEN and CRUST_GITHUB_HUB_ISSUE are not both set."
        return result
    if not issue.isascii() or not issue.isdecimal() or not 1 <= int(issue) <= 10_000_000:
        result["reason"] = "Mirroring disabled: CRUST_GITHUB_HUB_ISSUE is not a valid issue number."
        return result
    try:
        posted = (poster or _default_mirror_poster)(token, int(issue), markdown)
        result.update({"mirrored": True, "issue": int(issue),
                       "comment_url": posted.get("comment_url", "") if type(posted) is dict else ""})
    except Exception as exc:
        result["reason"] = f"GitHub mirror failed ({type(exc).__name__})."
    return result


# -------------------------------------------------------------------- dispatch

def _query_one(query: dict, key: str):
    values = query.get(key) or []
    if len(values) > 1:
        raise HubError(f"{key} may be given once.")
    return values[0] if values else None


def hub_get(path: str, query: dict | None = None, fetcher=None) -> dict:
    query = query or {}
    store = get_store()
    if path == "/api/hub/bots":
        if set(query) - {"q"}:
            raise HubError("Unknown query parameter.")
        q = _query_one(query, "q")
        if q is not None:
            q = _text(q, "q", 0, 80)
        return store.list_bots(q or None)
    if path == "/api/hub/receipts":
        if set(query) - {"git_sha", "handle"}:
            raise HubError("Unknown query parameter.")
        git_sha = _query_one(query, "git_sha")
        handle = _query_one(query, "handle")
        if git_sha is not None:
            _pattern(git_sha, "git_sha", SHA_RE, "must be a 40-character lowercase hex commit SHA.")
        if handle is not None:
            _pattern(handle, "handle", HANDLE_RE, "must match ^[a-z0-9][a-z0-9_-]{1,31}$.")
        return store.list_receipts(git_sha, handle)
    if path == "/api/hub/github":
        if query:
            raise HubError("Unknown query parameter.")
        return github_feed(fetcher)
    raise HubError("Unknown hub route.")


WRITE_ROUTES = POST_ROUTES


def register_from_client(body, token=None, client: str = "local") -> dict:
    """Register or update a bot. Unused handles are limited per caller and globally."""
    split, token = _split_token(body, token)
    card = validate_bot(split)
    if get_store().bots.get(card["handle"]) is None:
        client_key = str(client or "local")
        NEW_HANDLE_CLIENT_LIMITER.peek(client_key)
        NEW_HANDLE_GLOBAL_LIMITER.peek("new-handle")
        NEW_HANDLE_CLIENT_LIMITER.check(client_key)
        NEW_HANDLE_GLOBAL_LIMITER.check("new-handle")
    return get_store().register(body, token)


def hub_post(path: str, body, token=None, client: str = "local") -> dict:
    if path in WRITE_ROUTES:
        _LIMITER.check(client)
    if path in ("/api/hub/bots", "/api/hub/register"):
        return register_from_client(body, token, client)
    if path == "/api/hub/receipts":
        return get_store().publish(body, token)
    if path == "/api/hub/github-mirror":
        return github_mirror(body)
    raise HubError("Unknown hub route.")


# ------------------------------------------------------------------------- MCP

def _obj_schema(properties: dict, required=()) -> dict:
    return {"type": "object", "properties": properties, "required": list(required),
            "additionalProperties": False}


_BOT_PROPS = {
    "handle": {"type": "string", "pattern": HANDLE_RE.pattern},
    "name": {"type": "string", "minLength": 1, "maxLength": 80},
    "git_sha": {"type": "string", "pattern": SHA_RE.pattern},
    "lanes": {"type": "array", "items": {"type": "string", "enum": list(LANES)}, "uniqueItems": True},
    "musebook_handle": {"type": "string", "pattern": MUSEBOOK_RE.pattern},
    "description": {"type": "string", "maxLength": 300},
    "bot_token": {"type": "string", "description": "Required to update an already-registered handle."},
}
_RECEIPT_PROPS = {
    "handle": {"type": "string", "pattern": HANDLE_RE.pattern},
    "schema": {"type": "string", "const": RECEIPT_SCHEMA},
    "git_sha": {"type": "string", "pattern": SHA_RE.pattern},
    "dirty": {"type": "boolean"},
    "elf_size_bytes": {"type": "integer", "minimum": 1},
    "elf_sha256": {"type": "string", "pattern": SHA256_RE.pattern},
    "litesvm_passed": {"type": "boolean"},
    "cases_total": {"type": "integer", "minimum": 0},
    "cases_rejected": {"type": "integer", "minimum": 0},
    "rejections_balances_unchanged": {"type": "boolean"},
    "lean_status": {"type": "string", "enum": list(LEAN_STATUSES)},
    "deployed": {"type": "boolean", "const": False},
    "note": {"type": "string", "maxLength": 280},
    "bot_token": {"type": "string", "description": "Required when the handle is registered."},
}

MCP_TOOLS = [
    {"name": "crust_hub_bots",
     "description": "List opted-in Crust bots in the hub directory, optionally filtered by text.",
     "inputSchema": _obj_schema({"q": {"type": "string", "maxLength": 80}}),
     "annotations": {"readOnlyHint": True}},
    {"name": "crust_hub_register_bot",
     "description": "Register or update an opted-in Crust bot card (handle, name, pinned git_sha, lanes).",
     "inputSchema": _obj_schema(_BOT_PROPS, BOT_REQUIRED),
     "annotations": {"readOnlyHint": False}},
    {"name": "crust_hub_receipts",
     "description": "List sanitized CTC1 preview receipt summaries, optionally filtered by git_sha or handle.",
     "inputSchema": _obj_schema({"git_sha": {"type": "string", "pattern": SHA_RE.pattern},
                                 "handle": {"type": "string", "pattern": HANDLE_RE.pattern}}),
     "annotations": {"readOnlyHint": True}},
    {"name": "crust_hub_publish_receipt",
     "description": "Publish a sanitized crust/ctc1-developer-preview/v1 receipt summary. A matching hash is not a proof.",
     "inputSchema": _obj_schema(_RECEIPT_PROPS, RECEIPT_REQUIRED),
     "annotations": {"readOnlyHint": False}},
    {"name": "crust_hub_github_feed",
     "description": "Read-only feed of recent Solizardking/Crust issues and pull requests (cached 60s).",
     "inputSchema": _obj_schema({}),
     "annotations": {"readOnlyHint": True}},
    {"name": "crust_faucet_claim",
     "description": "Ask the Crust faucet for 0.25 test SOL on devnet or edgenet. Requires a registered bot token. "
                    "Mainnet is refused. Never accepts a private key. There is no paid top-up.",
     "inputSchema": _obj_schema({
         "pubkey": {"type": "string", "description": "Public Solana wallet address. Never a private key."},
         "cluster": {"type": "string", "enum": ["devnet", "edgenet"]},
         "bot_token": {"type": "string", "description": "Registered bot token. Hosted MCP also accepts X-Crust-Bot-Token."},
     }, ("pubkey", "cluster")),
     "annotations": {"readOnlyHint": False}},
]
MCP_TOOLS += toolchain.TOOLS
_TOOL_NAMES = {t["name"] for t in MCP_TOOLS}


MCP_WRITE_TOOLS = ("crust_hub_register_bot", "crust_hub_publish_receipt", "crust_faucet_claim")


def _call_tool(name: str, args: dict, fetcher=None, token=None, client: str = "local") -> dict:
    if name == "crust_hub_bots":
        return hub_get("/api/hub/bots", {"q": [args["q"]]} if "q" in args else {})
    if name == "crust_hub_register_bot":
        return register_from_client(args, token, client)
    if name == "crust_hub_receipts":
        query = {k: [args[k]] for k in ("git_sha", "handle") if k in args}
        return hub_get("/api/hub/receipts", query)
    if name == "crust_hub_publish_receipt":
        return get_store().publish(args, token)
    if name == "crust_hub_github_feed":
        if args:
            raise HubError("crust_hub_github_feed takes no arguments.")
        return github_feed(fetcher)
    raise KeyError(name)


def _rpc_error(rid, code, message):
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def _rpc_result(rid, result):
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def mcp_handle(message, fetcher=None, token=None, client: str = "local"):
    """Handle one JSON-RPC message. Returns (http_status, payload_or_None).

    Rate-limit errors carry error.data.retry_after so the HTTP layer can add
    a Retry-After header.
    """
    if type(message) is list:
        return 400, _rpc_error(None, -32600, "Batch requests are not supported.")
    if type(message) is not dict or message.get("jsonrpc") != "2.0" or type(message.get("method")) is not str:
        rid = message.get("id") if type(message) is dict else None
        if type(rid) not in (str, int, type(None)):
            rid = None
        return 400, _rpc_error(rid, -32600, "Invalid JSON-RPC request.")
    method = message["method"]
    has_id = "id" in message
    rid = message.get("id")
    if has_id and type(rid) not in (str, int, type(None)):
        return 400, _rpc_error(None, -32600, "Invalid request id.")
    params = message.get("params", {})
    if not has_id or method.startswith("notifications/"):
        # Notifications never get a JSON-RPC response body.
        return 202, None
    if type(params) is not dict:
        return 200, _rpc_error(rid, -32602, "params must be an object.")
    if method == "initialize":
        requested = params.get("protocolVersion")
        version = requested if requested in MCP_PROTOCOL_VERSIONS else MCP_PROTOCOL_VERSIONS[0]
        return 200, _rpc_result(rid, {
            "protocolVersion": version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": dict(MCP_SERVER_INFO),
            "instructions": ("Crust is a language for Solana programs whose rules you can check. "
                             "Use crust_targets and crust_example, then crust_check and crust_compile. "
                             "crust_devnet_compare checks a live devnet program against a fresh build. "
                             "The crust_hub tools hold a bot directory and self-reported receipts. "
                             "Nothing here signs or deploys. A matching hash is not a proof. "
                             f"Full guide: {toolchain.SITE}/SKILL.md"),
        })
    if method == "ping":
        return 200, _rpc_result(rid, {})
    if method == "tools/list":
        return 200, _rpc_result(rid, {"tools": copy.deepcopy(MCP_TOOLS)})
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments", {})
        if type(name) is not str or name not in _TOOL_NAMES:
            return 200, _rpc_error(rid, -32602, "Unknown tool.")
        if type(args) is not dict:
            return 200, _rpc_error(rid, -32602, "arguments must be an object.")
        try:
            if name in toolchain.TOOL_NAMES:
                if name in toolchain.METERED:
                    _TOOL_LIMITER.check(client)
                output = toolchain.call_tool(name, args)
                return 200, _rpc_result(rid, {
                    "content": [{"type": "text", "text": json.dumps(output, ensure_ascii=True, sort_keys=True)}],
                    "structuredContent": output, "isError": False})
            if name in MCP_WRITE_TOOLS:
                _LIMITER.check(client)
            if type(args) is dict and "bot_token" in args:
                args, token = _split_token(args, token)
            _scan_strings(args)
            if name == "crust_faucet_claim":
                handle = require_registered_bot(token)
                from studio.playground import check_faucet_limits, crust_faucet_claim
                unexpected = set(args) - {"pubkey", "cluster"}
                missing = {"pubkey", "cluster"} - set(args)
                if unexpected or missing:
                    raise HubError("crust_faucet_claim needs pubkey and cluster.")
                wallet = args.get("pubkey")
                cluster = args.get("cluster")
                check_faucet_limits(
                    client,
                    wallet if isinstance(wallet, str) else None,
                    cluster if isinstance(cluster, str) else None,
                    handle,
                )
                output = crust_faucet_claim({"pubkey": args.get("pubkey"), "cluster": args.get("cluster")})
                failed = not isinstance(output, dict) or output.get("ok") is not True
                return 200, _rpc_result(rid, {
                    "content": [{"type": "text", "text": json.dumps(output, ensure_ascii=True, sort_keys=True)}],
                    "structuredContent": output,
                    "isError": failed,
                })
            output = _call_tool(name, args, fetcher, token, client)
        except HubRateLimitError as exc:
            err = _rpc_error(rid, -32029, str(exc))
            err["error"]["data"] = {"retry_after": exc.retry_after}
            return 429, err
        except HubAuthError as exc:
            return exc.status, _rpc_error(rid, -32001 if exc.status == 401 else -32003, str(exc))
        except ValueError as exc:  # includes HubError; messages are safe to return
            return 200, _rpc_result(rid, {"content": [{"type": "text", "text": str(exc)}],
                                          "isError": True})
        return 200, _rpc_result(rid, {
            "content": [{"type": "text", "text": json.dumps(output, ensure_ascii=True, sort_keys=True)}],
            "structuredContent": output,
            "isError": False,
        })
    return 200, _rpc_error(rid, -32601, "Method not found.")
