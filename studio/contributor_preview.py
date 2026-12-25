"""Public, read-only contributor discovery. Never accepts addresses or credentials."""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

LEDGER = Path(__file__).resolve().parents[1] / "bounties" / "ledger.json"
WAVE = Path(__file__).resolve().parents[1] / "svm-notes" / "research-wave.json"
BOARD = "https://bounty.crust.trade"
MCP = "https://crust.trade/mcp"


_CACHE = {"at": 0.0, "data": None}
_LOCK = threading.Lock()
_URL = BOARD + "/api/bounties"
_STATUSES = {"open", "active", "accepted", "paid"}
_ID = re.compile(r"[A-Za-z0-9._-]{1,80}")
_ISSUE = re.compile(r"https://github\.com/Solizardking/[A-Za-z0-9._-]+/issues/[0-9]+", re.I)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _fetch():
    req = urllib.request.Request(_URL, headers={"User-Agent": "crust-mcp", "Accept": "application/json"})
    with urllib.request.build_opener(_NoRedirect()).open(req, timeout=4) as response:
        body = response.read(2_000_001)
    if len(body) > 2_000_000:
        raise ValueError("Board response too large")
    return json.loads(body)


def _valid_rows(data):
    rows = data["slots"]
    if not isinstance(rows, list) or len(rows) > 1000:
        raise ValueError("Invalid slots")
    if any(not isinstance(s, dict) or not _ID.fullmatch(str(s.get("slot_id", "")))
           or s.get("status") not in _STATUSES for s in rows):
        raise ValueError("Invalid slot")
    if len({s["slot_id"] for s in rows}) != len(rows):
        raise ValueError("Duplicate slot")
    return rows


def _recent(value):
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return 0 <= (datetime.now(timezone.utc) - dt).total_seconds() <= 300
    except (AttributeError, TypeError, ValueError):
        return False


def _board(fetch=None):
    # Single bounded public GET per process per minute; do not send arguments or credentials.
    with _LOCK:
        if fetch is None and _CACHE["data"] is not None and time.monotonic() - _CACHE["at"] < 60:
            return _CACHE["data"]
        try:
            d = (fetch or _fetch)()
            _valid_rows(d)
            live = (d.get("source") == "github:Solizardking/Crust@main"
                    and d.get("fresh", True) is True and _recent(d.get("last_remote_sync") or d.get("last_sync")))
            # An upstream cached response must not be relabeled live.
            result = (d, "live" if live else "snapshot")
        except (OSError, ValueError, KeyError, TypeError):
            try:
                d = json.loads(LEDGER.read_text(encoding="utf-8"))
                if d.get("schema") != "crust-bounty-ledger/v1":
                    raise ValueError("Unexpected ledger schema")
                _valid_rows(d)
                result = (d, "snapshot")
            except (OSError, ValueError, KeyError, TypeError):
                result = ({}, "unavailable")
        if fetch is None:
            _CACHE.update(at=time.monotonic(), data=result)
        return result


def _view(row):
    # Small allowlist: do not return comments, wallet data or arbitrary issue text.
    return {key: row.get(key) for key in ("slot_id", "title", "status", "reward_sol", "deadline", "issue_url")}


def _meta(data, status):
    return {"status": status, "live_status": status == "live", "board": BOARD,
            "updated_at": data.get("ledger_updated_at") or data.get("updated_at"),
            "synced_at": data.get("last_remote_sync") or data.get("last_sync") or data.get("synced_at"),
            "note": "Check the linked issue and obtain maintainer activation before work. Cached results are not availability. No activation or payment."}


def catalog(fetch=None) -> dict:
    data, status = _board(fetch)
    if status == "unavailable":
        return _meta(data, status)
    wave = research_wave()
    if wave["status"] != "snapshot":
        return _meta({}, "unavailable")
    reserved = {item["slot_id"] for item in wave["slots"]}
    rows = [row for row in _valid_rows(data) if row["status"] == "open" and row["slot_id"] not in reserved
            and _ISSUE.fullmatch(str(row.get("issue_url", "")))]
    counts = {k: sum(row["status"] == k for row in data["slots"]) for k in sorted(_STATUSES)}
    total = sum(float(row.get("reward_sol") or 0) for row in data["slots"])
    return {**_meta(data, status), "open_slots": [_view(row) for row in rows],
            "totals": {**counts, "slots": len(data["slots"]), "total_sol": round(total, 9)}}


def slot_status(slot_id, fetch=None):
    if not isinstance(slot_id, str) or not _ID.fullmatch(slot_id):
        raise ValueError("Invalid slot ID")
    data, status = _board(fetch)
    if status == "unavailable":
        return _meta(data, status)
    row = next((r for r in _valid_rows(data) if r["slot_id"] == slot_id), None)
    if row is None or not _ISSUE.fullmatch(str(row.get("issue_url", ""))):
        return {**_meta(data, status), "found": False}
    return {**_meta(data, status), "found": True, "slot": _view(row)}


def onboarding() -> dict:
    return {
        "mcp": MCP,
        "skill": "https://crust.trade/SKILL.md",
        "bounty_guide": "https://crust.trade/bounty.md",
        "source": "https://github.com/Solizardking/Crust",
        "board": BOARD,
        "wallet_standard": "https://openwallet.sh/",
        "wallet_documentation": "https://docs.openwallet.sh/",
        "wallet_setup": "Optional, performed by the human contributor in their own trusted local wallet environment. A public Solana receiving address is enough for payout coordination after acceptance.",
        "claim": BOARD + "/claim",
        "review_required": True,
        "note": "Never send seed phrases, private keys, wallet credentials or payout addresses to this MCP. No wallets are created or accessed here; no actions, signing, or payments are performed. Use the official private claim flow after maintainer acceptance."
    }


def research_wave() -> dict:
    """Return dated public assignment references, not proof or payment verdicts."""
    try:
        data = json.loads(WAVE.read_text(encoding="utf-8"))
        if data["schema"] != "crust-svm-research-wave/v1":
            raise ValueError("Unexpected research wave schema")
        if not isinstance(data["slots"], list) or len(data["slots"]) != 5:
            raise ValueError("Unexpected slots")
        slots = []
        fields = ("slot_id", "title", "issue", "issue_url", "contributor",
                  "activation_url", "activation_status", "review_status",
                  "reward_sol", "receipt_status")
        for row in data["slots"]:
            item = {key: row[key] for key in fields}
            if "acceptance_url" in row:
                item["acceptance_url"] = row["acceptance_url"]
            slots.append(item)
        if len({row["slot_id"] for row in slots}) != 5:
            raise ValueError("Duplicate slot")
    except (OSError, ValueError, KeyError, TypeError):
        return {"status": "unavailable", "board": BOARD}
    return { "status": "snapshot", "wave": data["wave"],
             "deadline": data["deadline"], "slots": slots,
             "research_index": data["source"], "board": BOARD,
             "note": data["note"], "verified_proofs": False,
             "live_status": False, "next_step": "Check the linked issue for updated status; independently review submitted evidence before acceptance." }
