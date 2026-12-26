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


# ---------------------------------------------------------------- bounty vNext (M1)
# Additive, read-only discovery. Default crust_bounty_list / crust_bounties /
# crust_bounty_status responses above are unchanged. Nothing here activates,
# reserves, accepts, signs, or pays, and no private claim data is read.

CLAIM = "https://crust.trade/claim"
CUTOVER_THRESHOLD = 100
LIST_STATUSES = ("open", "active", "accepted", "paid", "all")
MAX_LIMIT = 50
_GITHUB_LINK = re.compile(
    r"https://github\.com/Solizardking/[A-Za-z0-9._-]+/(?:issues|pull)/[0-9]+(?:#issuecomment-[0-9]+)?")
_TRACK_TEXT = re.compile(r"[A-Za-z0-9<>._-]{1,40}")
_CURSOR = re.compile(r"[0-9]{1,6}")
_LINK_FIELDS = ("issue_url", "pr_url", "activation_comment_url", "acceptance_comment_url", "submission_url")

NON_BINDING = ("Public board status only. This is not an activation, reservation, eligibility decision, "
               "acceptance, or payment. Eligibility is decided by maintainers from the linked issue's original terms; "
               "it is never inferred from names. Wait for explicit maintainer activation.")

_STAGE_TEXT = {
    "open_for_activation": "Listed as open for an activation request. It is not reserved; request activation on the linked issue and wait for explicit maintainer activation.",
    "activation_requested": "An activation request is recorded and awaits a maintainer decision. Not available to others unless the maintainer says so.",
    "activated_pr_pending": "Activated for a contributor; a submission is pending review. Not available.",
    "accepted_awaiting_address": "Accepted by a maintainer and awaiting payout coordination. Accepted is not paid. Not available.",
}
_STATUS_TEXT = {
    "open": "Status is open: listed for activation requests, subject to the linked issue's terms and explicit maintainer activation.",
    "active": "Status is active: assigned or in progress. Not available.",
    "accepted": "Status is accepted: reviewed and accepted by a maintainer. Accepted is not paid. Not available.",
    "paid": "Status is paid: payout recorded. Not available.",
}


def track_of(slot_id) -> str:
    """Derive the public track family from a slot ID prefix (the ledger has no track field)."""
    sid = str(slot_id)
    if sid.startswith("crust-svm"):
        return "crust-svm"
    if sid.startswith("crust-"):
        return "crust-<issue>"
    match = re.match(r"[A-Za-z]+", sid)
    return match.group(0).upper() if match else sid


def _link(value):
    return value if isinstance(value, str) and _GITHUB_LINK.fullmatch(value) else None


_ISSUE_REPO = re.compile(r"Solizardking/[A-Za-z0-9._-]+")


def _issue_link(row):
    """Published issue_url, or the canonical issue URL derived from the ledger's issue number.

    Returns (url, derived). The committed ledger omits issue_url on some older slots;
    the live board publishes it. Derivation uses only the public repo and issue number.
    """
    published = _link(row.get("issue_url"))
    if published:
        return published, False
    issue = row.get("issue")
    repo = row.get("issue_repo") or "Solizardking/Crust"
    if type(issue) is int and issue > 0 and isinstance(repo, str) and _ISSUE_REPO.fullmatch(repo):
        return f"https://github.com/{repo}/issues/{issue}", True
    return None, False


def _text(value, limit=2000):
    return value[:limit] if isinstance(value, str) else None


def _unfunded(row) -> bool:
    reward = row.get("reward_sol")
    label = str(row.get("reward_label") or "").lower()
    return (isinstance(reward, (int, float)) and not isinstance(reward, bool) and reward == 0) \
        or "unfunded" in label or "proposal" in label


def _reserved():
    wave = research_wave()
    if wave["status"] != "snapshot":
        return None
    return {item["slot_id"] for item in wave["slots"]}


def _counts(rows):
    counts = {k: sum(row["status"] == k for row in rows) for k in sorted(_STATUSES)}
    total = sum(float(row.get("reward_sol") or 0) for row in rows)
    return {**counts, "slots": len(rows), "total_sol": round(total, 9)}


def _cutover(data, counts):
    accepted_plus_paid = counts["accepted"] + counts["paid"]
    published = data.get("accepted_for_cutover")
    threshold = data.get("universal_claims_threshold")
    mismatch = isinstance(published, int) and not isinstance(published, bool) and published != accepted_plus_paid
    form = data.get("claim_form_available")
    universal = data.get("universal_claims_open")
    return {
        "threshold": CUTOVER_THRESHOLD,
        "accepted_plus_paid": accepted_plus_paid,
        "remaining_to_100": max(0, CUTOVER_THRESHOLD - accepted_plus_paid),
        "milestone_reached": accepted_plus_paid >= CUTOVER_THRESHOLD,
        "published_threshold": threshold if isinstance(threshold, int) and not isinstance(threshold, bool) else None,
        "published_accepted_for_cutover": published if isinstance(published, int) and not isinstance(published, bool) else None,
        "count_mismatch": bool(mismatch),
        "claim_form_available": form if isinstance(form, bool) else None,
        "universal_claims_open": universal if isinstance(universal, bool) else None,
        "note": ("accepted_plus_paid counts accepted and paid slots toward the 100 milestone. "
                 "claim_form_available only says whether the private claim form is configured; "
                 "universal_claims_open additionally requires the milestone. Reaching the milestone is not a payout, "
                 "and accepted is not paid. Null means the field is not published in this source. "
                 "No private claim data is read or returned."),
    }


def overview(fetch=None) -> dict:
    data, status = _board(fetch)
    base = {**_meta(data, status), "board": BOARD, "claim": CLAIM,
            "claim_redirect": BOARD + "/claim"}
    if status == "unavailable":
        return {**base, "totals": None, "cutover": None}
    rows = _valid_rows(data)
    counts = _counts(rows)
    return {**base, "totals": counts, "cutover": _cutover(data, counts),
            "tracks": len({track_of(row["slot_id"]) for row in rows}),
            "read_only": True}


def _list_view(row, reserved):
    view = _view(row)
    url, derived = _issue_link(row)
    view["issue_url"] = url
    view["issue_url_derived"] = derived
    view.update({
        "track": track_of(row["slot_id"]),
        "stage": _text(row.get("stage"), 80),
        "reward_label": _text(row.get("reward_label"), 120),
        "reward_usdc_equivalent": row.get("reward_usdc_equivalent") if isinstance(row.get("reward_usdc_equivalent"), bool) else None,
        "scope": _text(row.get("scope")),
        "reserved_research_wave": row["slot_id"] in reserved,
        "funded": not _unfunded(row),
    })
    return view


def _opt_str(args, key, limit):
    if key not in args or args[key] is None:
        return None
    value = args[key]
    if type(value) is not str or not 1 <= len(value) <= limit:
        raise ValueError(f"{key} must be a string of 1-{limit} characters.")
    return value


def list_slots(args=None, fetch=None) -> dict:
    """Filtered public slot list. With no arguments this is exactly catalog()."""
    args = dict(args or {})
    if not args:
        return catalog(fetch)
    unknown = set(args) - {"track", "status", "keyword", "limit", "cursor", "offset"}
    if unknown:
        raise ValueError("Unexpected arguments for crust_bounty_list.")
    status_filter = _opt_str(args, "status", 16) or "open"
    if status_filter not in LIST_STATUSES:
        raise ValueError("status must be one of: " + ", ".join(LIST_STATUSES) + ".")
    track = _opt_str(args, "track", 40)
    if track is not None and not _TRACK_TEXT.fullmatch(track):
        raise ValueError("Invalid track.")
    keyword = _opt_str(args, "keyword", 80)
    limit = args.get("limit")
    if limit is not None and (type(limit) is not int or not 1 <= limit <= MAX_LIMIT):
        raise ValueError(f"limit must be an integer from 1 to {MAX_LIMIT}.")
    offset = args.get("offset")
    if offset is not None and (type(offset) is not int or not 0 <= offset <= 100000):
        raise ValueError("offset must be an integer from 0 to 100000.")
    cursor = args.get("cursor")
    if cursor is not None:
        if type(cursor) is not str or not _CURSOR.fullmatch(cursor):
            raise ValueError("cursor must be a decimal offset string returned as next_cursor.")
        if offset is not None and offset != int(cursor):
            raise ValueError("cursor and offset disagree.")
        offset = int(cursor)
    start = offset or 0

    data, status = _board(fetch)
    if status == "unavailable":
        return _meta(data, status)
    reserved = _reserved()
    if reserved is None:
        return _meta({}, "unavailable")
    rows = _valid_rows(data)

    def listed_open(row):
        return row["slot_id"] not in reserved and _ISSUE.fullmatch(str(row.get("issue_url", "")))

    selected = []
    for row in rows:
        if status_filter == "open":
            if row["status"] != "open" or not listed_open(row):
                continue
        elif status_filter != "all" and row["status"] != status_filter:
            continue
        if track is not None and track_of(row["slot_id"]).lower() != track.lower():
            continue
        if keyword is not None:
            hay = " ".join(str(row.get(k) or "") for k in ("slot_id", "title", "scope")).lower()
            if keyword.lower() not in hay:
                continue
        selected.append(row)
    page = selected[start:] if limit is None else selected[start:start + limit]
    end = start + len(page)
    return {**_meta(data, status),
            "filters": {"status": status_filter, "track": track, "keyword": keyword,
                        "limit": limit, "offset": start},
            "slots": [_list_view(row, reserved) for row in page],
            "matched": len(selected),
            "returned": len(page),
            "next_cursor": str(end) if end < len(selected) else None,
            "totals": _counts(rows),
            "list_note": ("status=open keeps the default open-only catalog rules (reserved SVM Notes wave slots and rows "
                          "without a GitHub issue URL are excluded). Other statuses list every matching public slot. "
                          "Listing is not availability or activation.")}


def detail(slot_id, fetch=None) -> dict:
    if not isinstance(slot_id, str) or not _ID.fullmatch(slot_id):
        raise ValueError("Invalid slot ID")
    data, status = _board(fetch)
    base = {**_meta(data, status), "slot_id": slot_id, "board": BOARD, "claim": CLAIM,
            "non_binding": NON_BINDING, "eligibility": "unknown_needs_human_confirmation"}
    if status == "unavailable":
        return {**base, "found": False}
    reserved = _reserved()
    if reserved is None:
        return {**{**base, **_meta({}, "unavailable")}, "found": False}
    row = next((r for r in _valid_rows(data) if r["slot_id"] == slot_id), None)
    if row is None:
        return {**base, "found": False, "availability": "No public slot with this ID is on the board."}
    links = {key: _link(row.get(key)) for key in _LINK_FIELDS}
    is_reserved = slot_id in reserved
    listed = bool(row["status"] == "open" and not is_reserved and _ISSUE.fullmatch(str(row.get("issue_url", ""))))
    stage = row.get("stage") if isinstance(row.get("stage"), str) else None
    explanation = _STAGE_TEXT.get(stage) or _STATUS_TEXT.get(row["status"], "Unknown published status.")
    if is_reserved:
        explanation = "Reserved conditional SVM Notes research-wave assignment; not part of the open catalog. " + explanation
    elif row["status"] == "open" and not listed:
        explanation = "Status is open but no canonical GitHub issue URL is published, so it is not listed as available."
    if status != "live":
        explanation += " This board data is a cached snapshot; cached results are not availability."
    return {**base, "found": True,
            "slot": {**_list_view(row, reserved), "links": links},
            "lifecycle_stage": stage,
            "listed_in_open_catalog": listed,
            "availability": explanation,
            "original_terms": {"claim_require_star_and_fork": row.get("claim_require_star_and_fork")
                               if isinstance(row.get("claim_require_star_and_fork"), bool) else None,
                               "note": "Original slot terms and deadlines on the linked issue govern; confirm there."}}


def tracks(fetch=None) -> dict:
    data, status = _board(fetch)
    if status == "unavailable":
        return {**_meta(data, status), "tracks": []}
    reserved = _reserved() or set()
    families = {}
    for row in _valid_rows(data):
        name = track_of(row["slot_id"])
        fam = families.setdefault(name, {"track": name, "slots": 0, "open": 0, "active": 0, "accepted": 0,
                                         "paid": 0, "listed_open": 0, "unfunded_proposals": 0,
                                         "reward_sol": 0.0, "slot_ids": []})
        fam["slots"] += 1
        fam[row["status"]] += 1
        if row["status"] == "open" and row["slot_id"] not in reserved \
                and _ISSUE.fullmatch(str(row.get("issue_url", ""))):
            fam["listed_open"] += 1
        if _unfunded(row):
            fam["unfunded_proposals"] += 1
        fam["reward_sol"] += float(row.get("reward_sol") or 0)
        fam["slot_ids"].append(row["slot_id"])
    out = []
    for name in sorted(families, key=str.lower):
        fam = families[name]
        fam["reward_sol"] = round(fam["reward_sol"], 9)
        fam["funding"] = "unfunded_proposal" if fam["unfunded_proposals"] == fam["slots"] else (
            "partly_unfunded" if fam["unfunded_proposals"] else "committed")
        out.append(fam)
    return {**_meta(data, status), "track_count": len(out), "tracks": out,
            "derivation": "Tracks are derived from slot ID prefixes because the ledger has no track field. "
                          "Unfunded proposals are labeled; a listed reward is a commitment, not escrow or payment."}
