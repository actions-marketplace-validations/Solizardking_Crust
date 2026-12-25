"""What crust.trade can do beyond showing pages: GitHub sign-in, wallet balances, Clawd and the terminal.

Signing in asks GitHub for a public profile and nothing else. The GitHub token is used once to read the
login and is then dropped. Sessions live in memory, so a restart signs people out.

Everything that costs money or runs code for a person needs that sign-in. The helper on the home page is
open to anyone only while its model costs nothing.
"""
from __future__ import annotations

import hmac
import json
import os
import re
import secrets
import threading
import time
from urllib.parse import urlencode, urlparse
import urllib.request

from studio import hub, site_agent

ROUTES_GET = frozenset({"/oauth/login", "/oauth/redirect", "/api/site/me", "/api/site/bounties", "/api/site/balance"})
ROUTES_POST = frozenset({"/api/site/ask", "/api/site/clawd", "/api/site/run", "/api/site/computer", "/api/site/logout"})
SESSION_SECONDS, STATE_SECONDS, MAX_SESSIONS = 12 * 3600, 600, 20_000
COMPUTER_SECONDS, MAX_COMPUTERS, COMPUTERS_A_DAY = 900, 10, 3

RUN_LIMIT = hub.SlidingWindowLimiter(20, 60.0)
READ_LIMIT = hub.SlidingWindowLimiter(60, 60.0)
COMPUTER_LIMIT, COMPUTER_TOTAL = hub.SlidingWindowLimiter(COMPUTERS_A_DAY, 86400.0), hub.SlidingWindowLimiter(40, 86400.0)
EXEC_LIMIT = hub.SlidingWindowLimiter(30, 60.0)

_SESSIONS: dict = {}
_LOCK = threading.Lock()
_STARTING: set = set()


class SignIn(PermissionError):
    """This needs a GitHub sign-in."""


# ------------------------------------------------------------------ GitHub sign-in

def redirect_uri() -> str:
    return os.environ.get("GITHUB_SITE_REDIRECT_URI", "").strip() or "https://crust.trade/oauth/redirect"


def sign_in_ready() -> bool:
    return bool(os.environ.get("GITHUB_CLIENT_ID", "").strip() and os.environ.get("GITHUB_CLIENT_SECRET", "").strip())


def login_url() -> tuple[str, str]:
    if not sign_in_ready():
        raise site_agent.Unavailable("GitHub sign-in is not set up on this site yet.")
    state = secrets.token_urlsafe(24)
    return "https://github.com/login/oauth/authorize?" + urlencode({
        "client_id": os.environ["GITHUB_CLIENT_ID"].strip(), "redirect_uri": redirect_uri(),
        "state": state, "scope": "read:user", "allow_signup": "true"}), state


def _github(url: str, data: dict | None, token: str = "") -> dict:
    headers = {"Accept": "application/json", "User-Agent": "crust-site"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None, headers=headers)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read(200_000))


def finish_login(code: str, state: str, expected: str | None, github=_github) -> str:
    """Returns a new session id."""
    if not code or not state or not expected or not hmac.compare_digest(state, expected):
        raise ValueError("This sign-in link is old or came from somewhere else. Start again from crust.trade.")
    try:
        token = github("https://github.com/login/oauth/access_token", {
            "client_id": os.environ["GITHUB_CLIENT_ID"].strip(), "client_secret": os.environ["GITHUB_CLIENT_SECRET"].strip(),
            "code": code, "redirect_uri": redirect_uri()}).get("access_token")
        user = github("https://api.github.com/user", None, token) if token else {}
    except (OSError, KeyError, ValueError):
        user = {}
    login = user.get("login")
    if not isinstance(login, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}", login) or type(user.get("id")) is not int:
        raise ValueError("GitHub did not confirm the sign-in. Try again.")
    sid, now = secrets.token_urlsafe(32), time.time()
    with _LOCK:
        for old in [k for k, v in _SESSIONS.items() if v["until"] <= now] or (list(_SESSIONS)[:1] if len(_SESSIONS) >= MAX_SESSIONS else []):
            _SESSIONS.pop(old, None)
        _SESSIONS[sid] = {"login": login, "id": user["id"], "until": now + SESSION_SECONDS}
    return sid


def person(sid: str | None) -> dict | None:
    with _LOCK:
        row = _SESSIONS.get(sid or "")
    return dict(row) if row and row["until"] > time.time() else None


def sign_out(sid: str | None) -> None:
    with _LOCK:
        _SESSIONS.pop(sid or "", None)


def need(user: dict | None) -> str:
    """A stable name for limits and machines: the account number, because a login can be renamed and reused."""
    if not user:
        raise SignIn("Sign in with GitHub to use this.")
    return f"github:{user['id']}"


# ------------------------------------------------------------------ wallet balance, read only

def helius_url(network: str) -> str | None:
    """HELIUS_RPC_URL for the network it names, or the same service for the other one. Never leaves the server."""
    given, key = os.environ.get("HELIUS_RPC_URL", "").strip(), os.environ.get("HELIUS_API_KEY", "").strip()
    url = urlparse(given)
    if url.scheme == "https" and url.hostname and (".helius-rpc.com" in "." + url.hostname or ".helius.xyz" in "." + url.hostname):
        if ("devnet" if "devnet" in url.hostname else "mainnet") == network:
            return given if "api-key=" in (url.query or "") or not key else f"{given}{'&' if url.query else '?'}{urlencode({'api-key': key})}"
    return f"https://{network}.helius-rpc.com/?{urlencode({'api-key': key})}" if key else None


def balance(address: str, call=None) -> dict:
    if not re.fullmatch(r"[1-9A-HJ-NP-Za-km-z]{32,44}", address or ""):
        raise ValueError("That is not a Solana address.")
    out = {"address": address}
    for network in ("mainnet", "devnet"):
        try:
            url = helius_url(network)
            if not url:
                raise OSError
            lamports = (call or _balance)(url, address)
            out[network] = f"{lamports // 10**9}.{lamports % 10**9:09d}".rstrip("0").rstrip(".")
        except Exception:                       # the message could hold the address with its key
            out[network] = None
    return out


def _balance(url: str, address: str) -> int:
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "getBalance", "params": [address]}).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", "User-Agent": "crust-site"})
    with urllib.request.urlopen(req, timeout=8) as resp:
        value = json.loads(resp.read(10_000))["result"]["value"]
    if type(value) is not int or value < 0:
        raise ValueError("bad balance")
    return value


# ------------------------------------------------------------------ the terminal

def limits() -> dict:
    """What one signed-in person can use, for the page to show."""
    return {"questions_a_day": site_agent.TERMINAL_A_DAY, "x_searches_a_day": site_agent.X_PERSON_A_DAY,
            "computers_a_day": COMPUTERS_A_DAY, "computer_minutes": COMPUTER_SECONDS // 60, "web_visits_a_day": site_agent.BROWSER_A_DAY}


def run(body: dict, who: str) -> dict:
    op = body.get("op")
    if op == "example":
        return {"output": site_agent.example(str(body.get("name")))}
    if op == "x":
        RUN_LIMIT.check(who)
        return {"output": site_agent.x_search(body.get("query"), who, body.get("handles"))}
    if op not in ("check", "program"):
        raise ValueError("Unknown command.")
    RUN_LIMIT.check(who)
    source = site_agent.source_of(body.get("source"))
    if op == "program":
        return {"output": site_agent.prove_text(source)}
    from studio import sandbox
    row = sandbox.run("tool", "crust_check", {"source": source})
    return {"output": "OK. It parses and the types fit. No proof was run." if row["ok"] else row["error"]}


def _machines(who: str) -> tuple[dict | None, int]:
    """This person's running computer, and how many are running. Forgets machines that E2B has already ended."""
    from e2b_runtime import controller as c
    now = time.time()
    with c._LOCK:
        for key in [k for k, s in c._SESSIONS.items() if s.created_at + s.timeout_s <= now]:
            c._SESSIONS.pop(key)
        mine = [s for (owner, _), s in c._SESSIONS.items() if owner == who]
        return (mine[-1].to_dict() if mine else None), len(c._SESSIONS)


def _view(machine: dict | None) -> dict:
    if not machine:
        return {"on": False}
    left = int(machine["created_at"] + machine["timeout_s"] - time.time())
    return {"on": True, "id": machine["sandbox_id"], "stream_url": machine["stream_url"], "seconds_left": max(0, left)}


def computer(body: dict, who: str) -> dict:
    from e2b_runtime import controller as c
    action = body.get("action")
    if not os.environ.get("E2B_API_KEY", "").strip():
        raise site_agent.Unavailable("Crust Computers are not switched on yet.")
    mine, total = _machines(who)
    if action == "status":
        return _view(mine)
    if action == "start":
        if mine:
            return _view(mine)
        with _LOCK:
            if who in _STARTING:
                raise ValueError("Your computer is already starting.")
            if total + len(_STARTING) >= MAX_COMPUTERS:
                raise site_agent.Unavailable("Every Crust Computer is in use. Try again in a few minutes.")
            _STARTING.add(who)
        try:
            COMPUTER_LIMIT.check(who)
            COMPUTER_TOTAL.check("site")
            try:
                made = c.start_computer(timeout=COMPUTER_SECONDS, initial_url="https://crust.trade", owner_id=who)
            except Exception as exc:            # an SDK error could name the account
                raise site_agent.Unavailable("The computer did not start. Try again in a minute.") from exc
            return _view(made)
        finally:
            with _LOCK:
                _STARTING.discard(who)
    if not mine:
        raise ValueError("Your computer is off. Type `computer` to start one.")
    if action == "stop":
        c.stop_computer(mine["sandbox_id"], owner_id=who)
        return {"on": False}
    EXEC_LIMIT.check(who)
    if action == "push":
        name = str(body.get("name") or "program.crust")
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,40}\.crust", name):
            raise ValueError("Use a simple name such as my_program.crust.")
        c.push_source_to_computer(mine["sandbox_id"], name, site_agent.source_of(body.get("source")), owner_id=who)
        return {"output": f"Saved ~/crust-workspace/{name} on your computer."}
    if action == "exec":
        return {"output": execute(mine["sandbox_id"], who, str(body.get("command") or ""))}
    raise ValueError("Unknown computer action.")


def _exec(sandbox_id: str, who: str, command: str) -> dict:
    from e2b_runtime import controller as c
    if not 1 <= len(command) <= 2048:
        raise ValueError("A command must be 1 to 2,048 characters.")
    try:
        return c.exec_in_computer(sandbox_id, f"cd ~/crust-workspace && {command}", owner_id=who)
    except ValueError:
        raise
    except Exception as exc:                    # the SDK raises when a command exits with an error
        if hasattr(exc, "exit_code"):
            return {"exit_code": exc.exit_code, "stdout": getattr(exc, "stdout", ""), "stderr": getattr(exc, "stderr", "")}
        raise site_agent.Unavailable("The computer did not answer. It may have ended.") from exc


def execute(sandbox_id: str, who: str, command: str) -> str:
    out = _exec(sandbox_id, who, command)
    text = ((out["stdout"] or "") + (out["stderr"] or ""))[-12000:]
    return text + ("" if out["exit_code"] == 0 else f"\n[exit {out['exit_code']}]")


def clawd(body: dict, who: str):
    machine = _machines(who)[0] if os.environ.get("E2B_API_KEY", "").strip() else None
    use = (lambda command: _exec(machine["sandbox_id"], who, command)) if machine else None
    source = body.get("source") or ""
    if type(source) is not str:
        raise ValueError("source must be text.")
    return site_agent.terminal_reply(body.get("messages"), who, use, source)
