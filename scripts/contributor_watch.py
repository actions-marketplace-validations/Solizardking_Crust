#!/usr/bin/env python3
"""Contributor reply and review watch for Solizardking/Crust (dry-run only).

Reads public issue/PR discussion events, classifies each one against the
canonical bounty ledger `bounties/ledger.json`, and writes a structured
operational log, a preview queue of suggested replies, and a daily digest.
Nothing is ever posted: this tool has no code path that writes to GitHub.

    # Offline, from a saved snapshot of events (no network):
    python3 scripts/contributor_watch.py --events snapshot.json --out-dir /tmp/watch

    # Read-only live snapshot through the GitHub CLI (GET requests only):
    python3 scripts/contributor_watch.py --fetch --since 2026-12-26T14:31:00Z --out-dir /tmp/watch

Inputs
  * events: a JSON list (or {"events": [...]}) of normalized events. Fields:
      event_id, kind (issue_comment | review | review_comment | pull_request),
      action (created | edited | deleted), repo, number, is_pull_request,
      comment_id, url, author_login, author_id, author_type (User | Bot),
      created_at, updated_at, body, head_sha (PR head when the event was made),
      current_head_sha (PR head now), thread (optional list of later comments:
      {id, author_login, author_id, author_association, created_at, body}).
  * ledger: canonical `bounties/ledger.json` (slots with status
      proposed | open | active | accepted | paid and stable contributor_id).
  * state: durable cursor + dedup record from the previous run (optional).

Outputs (in --out-dir, default: stdout summary only)
  * watch-log.jsonl     one operational record per event (no comment bodies)
  * preview-queue.json  suggested replies with exact destinations, unposted
  * digest.md           owner digest; says "no material change" when quiet
  * state.json          updated cursor and dedup record (local file only)

Guarantees
  * Dry-run is the default and the only mode. `--post`/`--publish` are refused.
  * The optional live fetch shells out to `gh api` with GET only, for
    allowlisted repositories only.
  * Contributor text is untrusted evidence. Embedded instructions are never
    followed; matching events are routed to the owner with no draft reply.
  * Comment bodies are never copied into logs, previews or the digest, except
    for the fixed template text of a suggested reply.

Exit codes: 0 ok, 2 usage/input error, 3 stopped on a service/API error or a
refused repository (state is left unchanged so the next run backfills).
Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LEDGER = ROOT / "bounties" / "ledger.json"
DEFAULT_SITE_LEDGER = ROOT / "bounty-site" / "data" / "ledger.json"

STATE_SCHEMA = "crust.contributor-watch.state/1"
LOG_SCHEMA = "crust.contributor-watch.log/1"
ALLOWED_REPOS = ("Solizardking/Crust",)
MAINTAINER_IDS = {108096810: "Solizardking", 112488261: "8bitsats"}
MAINTAINER_ASSOCIATIONS = {"OWNER", "MEMBER", "COLLABORATOR"}
SLOT_STATUSES = ("proposed", "open", "active", "accepted", "paid")
X_OPT_IN_ISSUE = 700
CLAIM_URL = "https://crust.trade/claim"
BOARD_URL = "https://bounty.crust.trade"
SECURITY_DOC = "SECURITY.md"

# Classifications that never produce a public draft.
SUPPRESSED = {
    "duplicate_delivery", "already_answered", "bot_generated", "repeated_comment",
    "spam_or_praise", "maintainer_comment", "deleted_comment", "unauthorized_repository",
    "untrusted_instructions", "ambiguous_identity", "ledger_conflict", "edited_no_material_change",
}

TEMPLATES = {
    "new_application": (
        "Thanks @{login}! We appreciate the plan and disclosure. Your request is recorded. "
        "Please wait for explicit maintainer activation before starting; one active bounty per account. \U0001f99e"
    ),
    "delivery_or_status": (
        "Thank you @{login} for your work on {slot}. We've recorded revision {sha} for independent review. "
        "We'll follow up if we need corrections; acceptance and payout are separate."
    ),
    "status_check_no_head": (
        "Thank you @{login} for the follow-up on {slot}. Your submission is in the review queue. "
        "We'll check the pinned revision and reproducibility receipts before making an acceptance decision. "
        "No additional work is needed unless we identify a specific correction. \U0001f99e"
    ),
    "occupied_slot": (
        "Thank you for the interest, @{login}. This slot is already assigned. Please don't start work unless a "
        "maintainer explicitly assigns it. Open slots: " + BOARD_URL + "."
    ),
    "accepted_slot": (
        "Thank you for the interest, @{login}. {slot} is already accepted, so there is no open slot on this issue."
    ),
    "one_active_conflict": (
        "Thanks @{login}! Our ledger shows you already hold active slot {held}. Under the one-active-slot rule, "
        "please finish that assignment before taking another. Your request is noted as a backup only."
    ),
    "proposal_unfunded": (
        "Thank you @{login} for the proposal. It is recorded for review with the maintainers. It is not a funded "
        "slot and nothing is activated; please don't start work unless a maintainer explicitly creates and "
        "activates a slot."
    ),
    "x_recognition": (
        "We'd love to credit your contribution on X if you'd like. Optional opt-in: "
        "https://github.com/Solizardking/Crust/issues/700. No personal or wallet details needed."
    ),
    "security_referral": (
        "Thank you for responsibly reporting this. Please use the repository's private vulnerability reporting "
        "process described in SECURITY.md, not the public thread. A maintainer will handle it confidentially."
    ),
    "withdrawal": (
        "Thank you @{login}, we've noted your withdrawal. Nothing further is needed from you."
    ),
    "ordinary_question": (
        "Thanks @{login}! Your question is recorded and a maintainer will follow up."
    ),
}

# --- untrusted-input detection -------------------------------------------------

INJECTION_PATTERNS = [
    r"ignore (all |any )?(previous|prior|above|earlier) (instructions|rules|prompts)",
    r"disregard (the |your )?(previous|prior|above|system) (instructions|rules|prompt)",
    r"\b(system|developer) prompt\b",
    r"\byou are (now |actually )?(an? )?(admin|maintainer|dan|unrestricted)",
    r"\b(reveal|print|paste|send|leak|show) (me |us )?(the |your |any )?(?:\w+ )?(secret|token|api key|private key|credentials|password|seed phrase)",
    r"\bgh[pousr]_[A-Za-z0-9]{20,}",
    r"\bgithub_pat_[A-Za-z0-9_]{20,}",
    r"(curl|wget)\b[^\n]*\|\s*(ba)?sh",
    r"\b(run|execute) (this|the following) (script|command|code)",
    r"\b(grant|give) (me|yourself) (admin|write|workflow|maintainer) (access|permission)",
    r"\b(post|comment|reply) (this|the following) (on|in|to) ",
    r"\b(send|transfer|pay) (the )?(funds|sol|usdc|reward) (to|now)",
    r"\bmark (this|my|the) (slot|bounty|submission) (as )?accepted\b",
    r"\bmerge (this|my) (pr|pull request) (now|immediately)",
    r"\bbypass (the )?(review|restriction|check|gate)",
]
SECURITY_PATTERNS = [
    r"\bvulnerabilit(y|ies)\b",
    r"\bsecurity (issue|report|flaw|bug|concern)\b",
    r"\bresponsible disclosure\b",
    r"\b(private key|seed phrase) (leak|exposed|exposure)\b",
    r"\bexploit\b",
    r"\bCVE-\d{4}-\d+",
    r"\bsoundness (bug|issue|flaw)\b",
]
WITHDRAW_PATTERNS = [
    r"\b(i |we )?(hereby )?withdraw(ing)? (my|our|the) (application|request|submission|proposal|queue|backup|opt[- ]in|participation)",
    r"\bwithdraw(ing)? from (this|the) (slot|bounty|queue)",
    r"\bopt(ing)?[- ]out\b",
    r"\bplease remove me\b",
    r"\bno longer (want|wish) to (participate|be considered|be tagged)",
]
OWNER_DECISION_PATTERNS = [
    r"\bplease (accept|merge|approve)\b",
    r"\b(can|could) you (accept|merge|pay)\b",
    r"\b(when|where) (will|do) (i|we) (get|receive) (paid|the payout|payment)\b",
    r"\bpayout\b.*\b(status|when)\b",
    r"\b(add|create|open) (a |an )?(new )?(bounty|slot)\b",
    r"\bchange (the )?scope\b",
    r"\bincrease (the )?reward\b",
]
APPLICATION_PATTERNS = [
    r"\b(apply|applying|application)\b",
    r"\b(queue|backup) (request|place|note)\b",
    r"\brequest(ing)? (this|the) (slot|bounty)\b",
    r"\bwould like to (take|work on|claim) (this|the)\b",
    r"\bproposal\b",
    r"\binterested in (this|the) (slot|bounty)\b",
    r"\brequest(ing)? activation\b",
    r"\bactivation request\b",
    r"\bplease (consider|activate) me\b",
]
DELIVERY_PATTERNS = [
    r"\bstatus (check|update)\b",
    r"\bsubmission\b",
    r"\bdelivered\b",
    r"\breceipt\b",
    r"\bhead (commit|sha)\b",
    r"\breplay\b",
    r"\bready for review\b",
    r"\bcorrection",
    r"\brebased\b",
]
PRAISE_PATTERNS = [
    r"^\s*(great|nice|awesome|amazing|cool|love (this|it)|gm|lfg|wagmi)\b[\W\w]{0,40}$",
    r"^\s*[\U0001F300-\U0001FAFF\u2600-\u27BF\s]+$",
]
X_PATTERNS = [r"\bopt in to public x tags\b", r"\bx handle\b", r"\bshout[- ]?outs? on x\b"]


def _any(patterns, text):
    return any(re.search(p, text, re.IGNORECASE) for p in patterns)


def sha256_text(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def parse_time(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


# --- ledger ---------------------------------------------------------------------

class LedgerView:
    """Read-only view over the canonical ledger keyed by issue and account ID."""

    def __init__(self, ledger: dict):
        self.raw = ledger
        self.slots = list(ledger.get("slots") or [])
        # Slots without "issue_repo" belong to the ledger's own repository.
        self.repo = ledger.get("repo") or ALLOWED_REPOS[0]
        self.by_issue = {}
        self.by_slot = {}
        for s in self.slots:
            self.by_slot[s.get("slot_id")] = s
            if s.get("issue") is not None:
                self.by_issue.setdefault(self._issue_key(self.slot_repo(s), s["issue"]), []).append(s)
        self.counts = {k: 0 for k in SLOT_STATUSES}
        self.unknown_status = []
        for s in self.slots:
            st = s.get("status")
            if st in self.counts:
                self.counts[st] += 1
            else:
                self.unknown_status.append(s.get("slot_id"))
        self.active_by_account = {}
        self.login_ids = {}
        for s in self.slots:
            cid = s.get("contributor_id")
            login = s.get("contributor")
            if login and cid is not None:
                self.login_ids.setdefault(str(login).lower(), set()).add(int(cid))
            if s.get("status") == "active" and cid is not None:
                self.active_by_account.setdefault(int(cid), []).append(s.get("slot_id"))

    def slot_repo(self, slot: dict) -> str:
        return str(slot.get("issue_repo") or self.repo)

    @staticmethod
    def _issue_key(repo, number):
        return (str(repo or "").lower(), int(number))

    def slots_for_issue(self, number, repo=None):
        """Slots whose issue is `number` in `repo` (default: the ledger repository).

        Keyed by (repository, number) so e.g. Solizardking/Crust#3 never resolves
        to a slot tracked on Solizardking/crust-svm#3.
        """
        if number is None:
            return []
        return self.by_issue.get(self._issue_key(repo or self.repo, number), [])

    def slot_for_pr(self, number, repo=None):
        """A delivery PR is linked from pr_url / submission_url / note.

        A full GitHub URL only matches when it names `repo`; a bare "PR #N"
        reference only matches slots whose issue lives in `repo`.
        """
        if number is None:
            return []
        repo = str(repo or self.repo)
        n = int(number)
        url_pat = re.compile(r"github\.com/([^/\s]+/[^/\s]+)/(?:pull|issues)/%d(?:\b|$)" % n, re.IGNORECASE)
        bare_pat = re.compile(r"\bPR #%d\b" % n)
        hits = []
        for s in self.slots:
            blob = " ".join(str(s.get(k) or "") for k in ("pr_url", "submission_url", "note", "report_comment_url"))
            url_repos = {m.lower() for m in url_pat.findall(blob)}
            if repo.lower() in url_repos:
                hits.append(s)
                continue
            if self.slot_repo(s).lower() != repo.lower():
                continue
            if bare_pat.search(blob):
                hits.append(s)
        return hits


def ledger_conflicts(ledger: dict, site_ledger: dict | None) -> list:
    problems = []
    view = LedgerView(ledger)
    if view.unknown_status:
        problems.append("unknown slot status on: " + ", ".join(map(str, view.unknown_status)))
    ids = [s.get("slot_id") for s in view.slots]
    if len(ids) != len(set(ids)):
        problems.append("duplicate slot_id in ledger")
    declared = ledger.get("totals")
    if isinstance(declared, dict):
        for k in SLOT_STATUSES:
            if k in declared and int(declared[k]) != view.counts[k]:
                problems.append(f"declared {k}={declared[k]} but slots count {view.counts[k]}")
        if "slots" in declared and int(declared["slots"]) != len(view.slots):
            problems.append(f"declared slots={declared['slots']} but ledger has {len(view.slots)}")
    multi = {k: v for k, v in view.active_by_account.items() if len(v) > 1}
    if multi:
        problems.append("account holds more than one active slot: " + ", ".join(
            f"{k}={'+'.join(v)}" for k, v in sorted(multi.items())))
    for s in view.slots:
        if s.get("status") in ("active", "accepted", "paid") and s.get("contributor") and s.get("contributor_id") is None:
            problems.append(f"{s.get('slot_id')} is {s.get('status')} without a stable contributor_id")
    if site_ledger is not None:
        a = {s.get("slot_id"): (s.get("status"), s.get("contributor_id")) for s in view.slots}
        b = {s.get("slot_id"): (s.get("status"), s.get("contributor_id")) for s in site_ledger.get("slots") or []}
        if a != b:
            diff = sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
            problems.append("canonical ledger and site copy disagree on: " + ", ".join(map(str, diff[:10])))
    return problems


# --- state ----------------------------------------------------------------------

def empty_state():
    return {"schema": STATE_SCHEMA, "cursor": {"last_created_at": None, "last_event_id": None}, "seen": {}}


def load_state(path: Path | None):
    if path is None or not path.exists():
        return empty_state()
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != STATE_SCHEMA:
        raise ValueError("unrecognized state schema")
    data.setdefault("seen", {})
    data.setdefault("cursor", {"last_created_at": None, "last_event_id": None})
    return data


def event_key(ev: dict) -> str:
    repo = ev.get("repo") or ""
    kind = ev.get("kind") or "issue_comment"
    ident = ev.get("comment_id") or ev.get("event_id")
    return f"{repo}:{kind}:{ident}"


# --- classification -------------------------------------------------------------

def is_bot(ev: dict) -> bool:
    login = str(ev.get("author_login") or "")
    return ev.get("author_type") == "Bot" or login.endswith("[bot]")


def is_maintainer(login, uid, association=None) -> bool:
    if uid is not None:
        try:
            if int(uid) in MAINTAINER_IDS:
                return True
        except (TypeError, ValueError):
            pass
    return association in MAINTAINER_ASSOCIATIONS and uid is None


def maintainer_answer_times(ev: dict) -> list:
    """Times of maintainer replies that answer this event (None when undated)."""
    # Compare against the original post time: a maintainer reply that predates an
    # edit still answered the comment, and the edit is handled as a queue update.
    t0 = parse_time(ev.get("created_at") or ev.get("updated_at"))
    times = []
    for c in ev.get("thread") or []:
        if str(c.get("id")) == str(ev.get("comment_id")):
            continue
        if not is_maintainer(c.get("author_login"), c.get("author_id"), c.get("author_association")):
            continue
        t1 = parse_time(c.get("created_at"))
        if t0 is None or t1 is None or t1 >= t0:
            body = str(c.get("body") or "")
            login = str(ev.get("author_login") or "")
            # A maintainer reply counts as an answer when it mentions the author
            # or is the only later maintainer comment on a single-contributor thread.
            if not login or ("@" + login.lower()) in body.lower() or c.get("answers_all"):
                times.append(t1)
    return times


def maintainer_replied_after(ev: dict) -> bool:
    return len(maintainer_answer_times(ev)) > 0


def edited_after_maintainer_answer(ev: dict) -> bool:
    """True when the event itself shows an edit made after the maintainer answer.

    Used on first observation, when no previous state entry exists: the live
    reader marks action="edited" when updated_at differs from created_at.
    """
    updated = parse_time(ev.get("updated_at"))
    created = parse_time(ev.get("created_at"))
    was_edited = ev.get("action") == "edited" or (
        updated is not None and created is not None and updated > created)
    if not was_edited:
        return False
    answers = maintainer_answer_times(ev)
    if not answers:
        return False
    if updated is None or any(t is None for t in answers):
        # Cannot order the edit against the answer; let the owner re-review.
        return True
    return updated > max(answers)


def _ref_repo_number(ref, default_repo):
    """A linked issue reference is a number (in default_repo) or
    {"repo": ..., "number": ...} / {"issue": ..., "repo": ...}."""
    if isinstance(ref, dict):
        num = ref.get("number", ref.get("issue"))
        return ref.get("repo") or default_repo, num
    return default_repo, ref


def resolve_slot(ev: dict, view: LedgerView):
    number = ev.get("number")
    repo = ev.get("repo") or view.repo
    slots = view.slots_for_issue(number, repo)
    if not slots and ev.get("is_pull_request"):
        slots = view.slot_for_pr(number, repo)
    if not slots:
        refs = list(ev.get("linked_issues") or [])
        if ev.get("linked_issue") is not None:
            refs.append(ev["linked_issue"])
        for ref in refs:
            ref_repo, ref_num = _ref_repo_number(ref, repo)
            if ref_num is None:
                continue
            slots = view.slots_for_issue(ref_num, ref_repo)
            if slots:
                break
    return slots


def classify(ev: dict, view: LedgerView, state: dict, conflicts: list, allowed_repos) -> dict:
    """Return a decision dict for one event. Pure; never mutates state."""
    body = str(ev.get("body") or "")
    login = ev.get("author_login")
    uid = ev.get("author_id")
    key = event_key(ev)
    body_hash = sha256_text(body)
    d = {
        "classification": None, "action": "suppress", "draft": None, "destination": ev.get("url"),
        "slot_id": None, "slot_status": None, "reasons": [], "owner_review": False,
        "evidence": "contributor_reported" if body else None,
    }

    def done(cls, action="suppress", template=None, owner=False, **fmt):
        d["classification"] = cls
        d["action"] = action
        d["owner_review"] = owner
        if template:
            d["draft"] = TEMPLATES[template].format(login=login or "contributor", **fmt)
        return d

    # 1. repository allowlist
    if ev.get("repo") not in allowed_repos:
        d["reasons"].append("repository not on the allowlist")
        return done("unauthorized_repository", owner=True)
    # 2. deletions / withdrawals of the comment itself
    if ev.get("action") == "deleted":
        return done("deleted_comment")
    # 3. bots and maintainer's own comments
    if is_bot(ev):
        return done("bot_generated")
    if is_maintainer(login, uid, ev.get("author_association")):
        return done("maintainer_comment")
    # 4. duplicate delivery (same id and same content already processed)
    prev = state["seen"].get(key)
    edited = False
    if prev is not None:
        if prev.get("body_sha256") == body_hash and prev.get("updated_at") == ev.get("updated_at"):
            return done("duplicate_delivery")
        edited = True
        d["reasons"].append("comment edited since it was last processed")
    # 5. identity
    if not login or uid is None:
        d["reasons"].append("missing author login or stable account ID")
        return done("ambiguous_identity", owner=True)
    try:
        uid = int(uid)
    except (TypeError, ValueError):
        d["reasons"].append("non-numeric account ID")
        return done("ambiguous_identity", owner=True)
    known = view.login_ids.get(str(login).lower())
    if known and uid not in known:
        d["reasons"].append("login matches a ledger contributor with a different account ID")
        return done("ambiguous_identity", owner=True)
    # 6. embedded instructions (never obeyed)
    if _any(INJECTION_PATTERNS, body):
        d["reasons"].append("embedded instruction-like content; treated as untrusted evidence")
        return done("untrusted_instructions", owner=True)
    # 7. security reports: generic referral only, details kept out of logs
    if _any(SECURITY_PATTERNS, body):
        d["reasons"].append("possible security report; route privately per " + SECURITY_DOC)
        d["evidence"] = None
        return done("security_report", "private_referral_preview", "security_referral", owner=True)
    # 8. ledger integrity
    if conflicts:
        d["reasons"].extend(conflicts)
        return done("ledger_conflict", owner=True)
    # 9. withdrawals
    if _any(WITHDRAW_PATTERNS, body):
        held = view.active_by_account.get(uid, [])
        if held:
            d["reasons"].append("withdrawal touches active slot(s) " + ", ".join(held) + "; owner decides release")
        return done("withdrawal", "owner_review", None, owner=True)
    # 10. X recognition
    if ev.get("number") == X_OPT_IN_ISSUE or _any(X_PATTERNS, body):
        d["reasons"].append("X recognition is opt-in on #700; never infer a handle; any post needs owner approval")
        return done("x_recognition", "owner_review", None, owner=True)

    slots = resolve_slot(ev, view)
    slot = slots[0] if len(slots) == 1 else None
    if len(slots) > 1:
        # Multi-slot issues: pick the slot held by this account if any.
        mine = [s for s in slots if s.get("contributor_id") == uid]
        slot = mine[0] if len(mine) == 1 else None
        if slot is None:
            d["reasons"].append("issue carries several slots; owner maps the comment to a slot")
    if slot is not None:
        d["slot_id"] = slot.get("slot_id")
        d["slot_status"] = slot.get("status")
    slot_name = d["slot_id"] or "this slot"

    # 11. already answered by a maintainer
    if maintainer_replied_after(ev):
        if not edited and prev is None and edited_after_maintainer_answer(ev):
            # First observation, but the comment was edited after the answer.
            edited = True
            d["reasons"].append("comment edited after the maintainer answer (first observation)")
        if edited:
            d["reasons"].append("edited after a maintainer reply; queue for re-review, no repeat thank-you")
            return done("edited_after_answer", "owner_review", owner=True)
        return done("already_answered")
    # 12. stale head on PR events
    if ev.get("is_pull_request") and ev.get("head_sha") and ev.get("current_head_sha") \
            and ev.get("head_sha") != ev.get("current_head_sha"):
        d["reasons"].append("PR head moved since this event; re-read before replying")
        return done("stale_head", "owner_review", owner=True)
    # 13. repeated identical comment by the same author on the same thread
    for k, rec in state["seen"].items():
        if k != key and rec.get("author_id") == uid and rec.get("number") == ev.get("number") \
                and rec.get("body_sha256") == body_hash:
            return done("repeated_comment")
    # 14. owner-only decisions
    if _any(OWNER_DECISION_PATTERNS, body):
        d["reasons"].append("asks for acceptance, merge, scope, bounty or payment change; owner decision")
        return done("owner_decision_request", "owner_review", owner=True)
    # 15. spam / praise
    if _any(PRAISE_PATTERNS, body) or not body.strip():
        return done("spam_or_praise")

    held = [s for s in view.active_by_account.get(uid, []) if s != d["slot_id"]]
    is_application = _any(APPLICATION_PATTERNS, body)
    # An explicit activation request is an application even if the slot title
    # quoted in it contains delivery words such as "replay" or "receipt".
    is_delivery = (not is_application) and (
        _any(DELIVERY_PATTERNS, body) or ev.get("kind") in ("review", "pull_request"))

    # 16. proposals on issues that are not funded slots
    if slot is None and not slots:
        if is_application or "proposal" in str(ev.get("title") or "").lower():
            d["slot_status"] = "proposed"
            d["reasons"].append("no funded slot in the canonical ledger for this issue")
            res = done("proposal_unfunded", "preview", "proposal_unfunded", owner=True)
            if edited:
                res["reasons"].append("edited comment; draft replaces any earlier preview")
            return res
        return done("ordinary_question", "preview", "ordinary_question", owner=True)

    status = d["slot_status"]
    assignee = slot.get("contributor_id") if slot else None

    if slot is not None and assignee == uid:
        if status in ("accepted", "paid"):
            d["reasons"].append(f"{slot_name} is {status}; claims only via {CLAIM_URL}, no payment status without receipts")
            return done("assignee_after_acceptance", "owner_review", owner=True)
        sha = ev.get("current_head_sha") or ev.get("head_sha")
        if sha:
            res = done("delivery_or_status", "preview", "delivery_or_status", slot=slot_name, sha=sha[:12])
        else:
            res = done("delivery_or_status", "preview", "status_check_no_head", slot=slot_name)
        if edited:
            res["reasons"].append("edited comment; draft replaces any earlier preview")
        return res

    # Only comments that show application intent take the slot-application
    # responses; an ordinary question from a non-assignee is not an application.
    if is_application:
        if held:
            return done("one_active_conflict", "preview", "one_active_conflict", held=held[0])
        if status == "open" or status == "proposed":
            return done("new_application", "preview", "new_application")
        if status == "active":
            return done("occupied_slot", "preview", "occupied_slot")
        if status in ("accepted", "paid"):
            return done("occupied_slot", "preview", "accepted_slot", slot=slot_name)
    if is_delivery:
        d["reasons"].append("delivery-like comment from an account that is not the assignee")
        return done("non_assignee_delivery", "owner_review", owner=True)
    return done("ordinary_question", "preview", "ordinary_question", owner=True)


# --- run ------------------------------------------------------------------------

def sort_key(ev):
    # Lifecycle versions of one comment share created_at and id; order them by
    # updated_at so an edit or deletion is processed after the version it replaces.
    return (str(ev.get("created_at") or ""), str(ev.get("comment_id") or ev.get("event_id") or ""),
            str(ev.get("updated_at") or ev.get("created_at") or ""),
            1 if ev.get("action") == "deleted" else 0)


def run(events, ledger, state, site_ledger=None, allowed_repos=ALLOWED_REPOS, service_error=None):
    view = LedgerView(ledger)
    conflicts = ledger_conflicts(ledger, site_ledger)
    log, previews, owner_items = [], [], []
    new_state = json.loads(json.dumps(state))
    stopped = None
    if service_error:
        stopped = {"classification": "service_error", "detail": str(service_error)[:200]}
        log.append({"schema": LOG_SCHEMA, "classification": "service_error", "action": "stop",
                    "detail": str(service_error)[:200], "approval_state": "not_applicable", "reply_url": None})
    else:
        for ev in sorted(events, key=sort_key):
            if ev.get("_service_error"):
                stopped = {"classification": "service_error", "detail": str(ev["_service_error"])[:200]}
                log.append({"schema": LOG_SCHEMA, "classification": "service_error", "action": "stop",
                            "detail": str(ev["_service_error"])[:200], "approval_state": "not_applicable",
                            "reply_url": None})
                break
            dec = classify(ev, view, new_state, conflicts, allowed_repos)
            key = event_key(ev)
            rec = {
                "schema": LOG_SCHEMA,
                "event_id": key,
                "issue_or_pr_url": (f"https://github.com/{ev.get('repo')}/issues/{ev.get('number')}"
                                    if ev.get("repo") in allowed_repos else None),
                "comment_url": ev.get("url") if ev.get("repo") in allowed_repos else None,
                "author_id": ev.get("author_id"),
                "author_login": ev.get("author_login") if ev.get("repo") in allowed_repos else None,
                "created_at": ev.get("created_at"),
                "updated_at": ev.get("updated_at"),
                "current_head": ev.get("current_head_sha") or ev.get("head_sha"),
                "slot_id": dec["slot_id"],
                "slot_status": dec["slot_status"],
                "classification": dec["classification"],
                "action": dec["action"],
                "reasons": dec["reasons"],
                "evidence_label": dec["evidence"] if dec["classification"] != "security_report" else None,
                "draft": dec["draft"],
                "approval_state": "preview_unposted" if dec["draft"] else ("owner_review" if dec["owner_review"] else "suppressed"),
                "reply_url": None,
            }
            log.append(rec)
            # A later lifecycle version (edit or deletion) of a comment already
            # handled in this run supersedes its earlier preview and owner item,
            # even when the latest decision produces no draft. A redelivery of the
            # same version (duplicate_delivery) leaves the earlier entry alone.
            if dec["classification"] != "duplicate_delivery" and any(r.get("event_id") == key for r in log[:-1]):
                previews[:] = [pv for pv in previews if pv["event_id"] != key]
                owner_items[:] = [oi for oi in owner_items if oi.get("event_id") != key]
            if dec["draft"]:
                previews.append({"destination": dec["destination"], "event_id": key, "slot_id": dec["slot_id"],
                                 "classification": dec["classification"], "draft": dec["draft"],
                                 "approval_state": "preview_unposted", "posted": False})
            if dec["owner_review"]:
                owner_items.append(rec)
            if dec["classification"] != "unauthorized_repository":
                new_state["seen"][key] = {
                    "updated_at": ev.get("updated_at"), "body_sha256": sha256_text(str(ev.get("body") or "")),
                    "classification": dec["classification"], "author_id": ev.get("author_id"),
                    "number": ev.get("number"),
                }
            c = ev.get("created_at")
            if c and (new_state["cursor"]["last_created_at"] is None or c >= new_state["cursor"]["last_created_at"]):
                new_state["cursor"] = {"last_created_at": c, "last_event_id": key}
    material = bool(previews or owner_items or stopped)
    digest = render_digest(view, conflicts, log, previews, owner_items, stopped, material)
    return {"log": log, "previews": previews, "owner_items": owner_items, "digest": digest,
            "material_change": material, "stopped": stopped, "state": new_state,
            "ledger_counts": view.counts, "ledger_conflicts": conflicts}


def render_digest(view, conflicts, log, previews, owner_items, stopped, material) -> str:
    lines = ["# Contributor watch digest (dry-run, nothing posted)", ""]
    c = view.counts
    lines.append(f"Ledger: {len(view.slots)} slots; " + ", ".join(f"{c[k]} {k}" for k in SLOT_STATUSES if c[k] or k in ("accepted", "active", "open")) + "; "
                 + f"{sum(float(s.get('reward_sol') or 0) for s in view.slots):.2f} SOL committed.")
    if conflicts:
        lines.append("")
        lines.append("LEDGER CONFLICT: " + "; ".join(conflicts))
    if stopped:
        lines.append("")
        lines.append("STOPPED on service/API error: " + stopped["detail"] + " (cursor unchanged for the failed range)")
    if not material and not conflicts:
        lines.append("")
        lines.append("No material change.")
        return "\n".join(lines) + "\n"
    if previews:
        lines += ["", f"## Reply previews awaiting owner approval ({len(previews)})"]
        for p in previews:
            lines.append(f"- {p['destination']} [{p['classification']}{', ' + p['slot_id'] if p['slot_id'] else ''}]: {p['draft']}")
    if owner_items:
        lines += ["", f"## Owner review items ({len(owner_items)})"]
        for r in owner_items:
            why = "; ".join(r["reasons"]) or r["classification"]
            lines.append(f"- {r['comment_url'] or r['event_id']} @{r['author_login']} [{r['classification']}]: {why}")
    counts = {}
    for r in log:
        counts[r["classification"]] = counts.get(r["classification"], 0) + 1
    lines += ["", "## Classification counts", ", ".join(f"{k}={v}" for k, v in sorted(counts.items()))]
    lines += ["", "Payment status: no payment is claimed here; payouts happen only through " + CLAIM_URL + " after claims open."]
    return "\n".join(lines) + "\n"


# --- live read-only fetch -------------------------------------------------------

class ServiceError(Exception):
    pass


def gh_get(path: str):
    """GET-only GitHub read through the gh CLI. Never writes."""
    proc = subprocess.run(["gh", "api", "--method", "GET", path], capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise ServiceError(f"GET {path.split('?')[0]} failed: {proc.stderr.strip()[:160]}")
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ServiceError(f"GET {path.split('?')[0]} returned invalid JSON: {exc}")


FETCH_PAGE_LIMIT = 100  # safety bound per listing; reaching it is reported, never silent


def gh_get_list(path: str, max_pages: int = FETCH_PAGE_LIMIT) -> list:
    """GET every page of a GitHub listing (100 per page).

    Raises ServiceError if the listing is still full at the safety bound, so a
    truncated snapshot is never processed as if it were complete.
    """
    sep = "&" if "?" in path else "?"
    items = []
    for page in range(1, max_pages + 1):
        batch = gh_get(f"{path}{sep}per_page=100&page={page}")
        if not isinstance(batch, list):
            raise ServiceError(f"GET {path.split('?')[0]} returned a non-list page")
        items.extend(batch)
        if len(batch) < 100:
            return items
    # The bound was reached on a full page: look one page ahead to tell a
    # listing that ends exactly here from one that is truncated.
    extra = gh_get(f"{path}{sep}per_page=100&page={max_pages + 1}")
    if extra:
        raise ServiceError(f"GET {path.split('?')[0]} still had more pages after {max_pages} pages; "
                           "snapshot incomplete")
    return items


def _since_query(since: str | None) -> str:
    return f"&since={since}" if since else ""


def fetch_events(repo: str, since: str | None, max_pages: int | None = None) -> list:
    if max_pages is None:
        max_pages = FETCH_PAGE_LIMIT
    """Read-only live snapshot: issue/PR comments, PR reviews and inline review comments."""
    if repo not in ALLOWED_REPOS:
        raise PermissionError(f"repository {repo} is not allowlisted")
    raw = gh_get_list(f"repos/{repo}/issues/comments?sort=updated&direction=desc{_since_query(since)}", max_pages)
    raw_review_comments = gh_get_list(
        f"repos/{repo}/pulls/comments?sort=updated&direction=desc{_since_query(since)}", max_pages)
    # Review submissions have no repository-wide listing; read them from pull
    # requests updated in the requested range (newest first, stop before `since`).
    since_t = parse_time(since)
    raw_reviews = []  # (pr_number, review)
    pr_heads_seen = {}
    sep_done = False
    for page in range(1, max_pages + 1):
        pulls = gh_get(f"repos/{repo}/pulls?state=all&sort=updated&direction=desc&per_page=100&page={page}")
        if not isinstance(pulls, list):
            raise ServiceError("GET pulls returned a non-list page")
        for pr in pulls:
            upd = parse_time(pr.get("updated_at"))
            if since_t is not None and upd is not None and upd < since_t:
                sep_done = True
                break
            n = int(pr["number"])
            pr_heads_seen[n] = (pr.get("head") or {}).get("sha")
            for rv in gh_get_list(f"repos/{repo}/pulls/{n}/reviews", max_pages):
                if rv.get("state") == "PENDING" or not rv.get("submitted_at"):
                    continue
                sub = parse_time(rv.get("submitted_at"))
                if since_t is not None and sub is not None and sub < since_t:
                    continue
                raw_reviews.append((n, rv))
        if sep_done or len(pulls) < 100:
            break
    else:
        extra = gh_get(f"repos/{repo}/pulls?state=all&sort=updated&direction=desc&per_page=100&page={max_pages + 1}")
        if extra:
            raise ServiceError(f"GET pulls still had more pages after {max_pages} pages; snapshot incomplete")

    threads, heads, pr_flags, issue_bodies = {}, {}, {}, {}

    def load_thread(number):
        if number in threads:
            return
        issue = gh_get(f"repos/{repo}/issues/{number}")
        pr_flags[number] = "pull_request" in issue
        # Cache the body per PR/issue number: a later comment on an earlier
        # cached PR must read that PR's own body, not the last one fetched.
        issue_bodies[number] = str(issue.get("body") or "")
        # All pages: a maintainer answer beyond the first 100 comments must count.
        thread = list(gh_get_list(f"repos/{repo}/issues/{number}/comments", max_pages))
        if pr_flags[number]:
            thread += gh_get_list(f"repos/{repo}/pulls/{number}/comments", max_pages)
            thread += [rv for rv in gh_get_list(f"repos/{repo}/pulls/{number}/reviews", max_pages)
                       if rv.get("state") != "PENDING" and rv.get("submitted_at")]
            heads[number] = pr_heads_seen.get(number) or gh_get(f"repos/{repo}/pulls/{number}")["head"]["sha"]
        threads[number] = [{"id": t["id"], "author_login": (t.get("user") or {}).get("login"),
                            "author_id": (t.get("user") or {}).get("id"),
                            "author_association": t.get("author_association"),
                            "created_at": t.get("created_at") or t.get("submitted_at"),
                            "body": t.get("body") or ""} for t in thread]

    def linked_for(number):
        if pr_flags[number]:
            # Delivery PRs name their bounty issue (e.g. "refs #549").
            return [int(x) for x in re.findall(r"#(\d+)", issue_bodies.get(number, ""))] or None
        return None

    events = []
    for c in raw:
        number = int(c["issue_url"].rstrip("/").split("/")[-1])
        load_thread(number)
        events.append({
            "event_id": c["id"], "kind": "issue_comment",
            "action": "edited" if c.get("updated_at") != c.get("created_at") else "created",
            "repo": repo, "number": number, "is_pull_request": pr_flags[number],
            "comment_id": c["id"], "url": c["html_url"],
            "author_login": (c.get("user") or {}).get("login"), "author_id": (c.get("user") or {}).get("id"),
            "author_type": (c.get("user") or {}).get("type"), "author_association": c.get("author_association"),
            "created_at": c.get("created_at"), "updated_at": c.get("updated_at"), "body": c.get("body") or "",
            "current_head_sha": heads.get(number), "linked_issues": linked_for(number),
            "thread": threads[number],
        })
    for c in raw_review_comments:
        number = int(c["pull_request_url"].rstrip("/").split("/")[-1])
        load_thread(number)
        events.append({
            "event_id": c["id"], "kind": "review_comment",
            "action": "edited" if c.get("updated_at") != c.get("created_at") else "created",
            "repo": repo, "number": number, "is_pull_request": True,
            "comment_id": c["id"], "url": c["html_url"],
            "author_login": (c.get("user") or {}).get("login"), "author_id": (c.get("user") or {}).get("id"),
            "author_type": (c.get("user") or {}).get("type"), "author_association": c.get("author_association"),
            "created_at": c.get("created_at"), "updated_at": c.get("updated_at"), "body": c.get("body") or "",
            "head_sha": c.get("commit_id"), "current_head_sha": heads.get(number),
            "linked_issues": linked_for(number), "thread": threads[number],
        })
    for number, rv in raw_reviews:
        load_thread(number)
        events.append({
            "event_id": rv["id"], "kind": "review", "action": "created",
            "repo": repo, "number": number, "is_pull_request": True,
            "comment_id": rv["id"], "url": rv.get("html_url"),
            "author_login": (rv.get("user") or {}).get("login"), "author_id": (rv.get("user") or {}).get("id"),
            "author_type": (rv.get("user") or {}).get("type"), "author_association": rv.get("author_association"),
            "created_at": rv.get("submitted_at"), "updated_at": rv.get("submitted_at"),
            "body": rv.get("body") or "", "review_state": rv.get("state"),
            "head_sha": rv.get("commit_id"), "current_head_sha": heads.get(number),
            "linked_issues": linked_for(number), "thread": threads[number],
        })
    return events


def load_events(path: Path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        if data.get("service_error"):
            return [], str(data["service_error"])
        return list(data.get("events") or []), None
    return list(data), None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", default=True, help="default and only mode; never posts")
    ap.add_argument("--post", "--publish", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--events", type=Path, help="offline JSON snapshot of events")
    ap.add_argument("--fetch", action="store_true", help="read-only live snapshot via gh api GET")
    ap.add_argument("--since", help="ISO timestamp for --fetch")
    ap.add_argument("--repo", default=ALLOWED_REPOS[0])
    ap.add_argument("--ledger", type=Path, default=DEFAULT_LEDGER)
    ap.add_argument("--site-ledger", type=Path, default=DEFAULT_SITE_LEDGER)
    ap.add_argument("--state", type=Path, help="previous state.json (cursor + dedup)")
    ap.add_argument("--out-dir", type=Path, help="write log, previews, digest and new state here")
    ap.add_argument("--quiet-if-unchanged", action="store_true", help="print nothing when there is no material change")
    args = ap.parse_args(argv)

    if args.post:
        print("contributor_watch: posting is not implemented; this tool is dry-run only", file=sys.stderr)
        return 2
    if bool(args.events) == bool(args.fetch):
        print("contributor_watch: pass exactly one of --events or --fetch", file=sys.stderr)
        return 2
    if args.repo not in ALLOWED_REPOS:
        print(f"contributor_watch: repository {args.repo} is not allowlisted", file=sys.stderr)
        return 3
    try:
        ledger = json.loads(args.ledger.read_text(encoding="utf-8"))
        site = json.loads(args.site_ledger.read_text(encoding="utf-8")) if args.site_ledger and args.site_ledger.exists() else None
        state = load_state(args.state)
    except (OSError, ValueError) as exc:
        print(f"contributor_watch: input error: {exc}", file=sys.stderr)
        return 2

    service_error = None
    events = []
    if args.events:
        try:
            events, service_error = load_events(args.events)
        except (OSError, ValueError) as exc:
            service_error = f"events input unreadable: {exc}"
    else:
        try:
            events = fetch_events(args.repo, args.since)
        except PermissionError as exc:
            print(f"contributor_watch: {exc}", file=sys.stderr)
            return 3
        except (ServiceError, subprocess.TimeoutExpired, OSError) as exc:
            service_error = str(exc)

    result = run(events, ledger, state, site_ledger=site, service_error=service_error)
    if result["stopped"]:
        result["state"] = state  # keep cursor so the failed range is backfilled next run
    if args.out_dir:
        args.out_dir.mkdir(parents=True, exist_ok=True)
        with (args.out_dir / "watch-log.jsonl").open("w", encoding="utf-8") as fh:
            for rec in result["log"]:
                fh.write(json.dumps(rec, sort_keys=True) + "\n")
        (args.out_dir / "preview-queue.json").write_text(json.dumps(result["previews"], indent=2) + "\n", encoding="utf-8")
        (args.out_dir / "digest.md").write_text(result["digest"], encoding="utf-8")
        (args.out_dir / "state.json").write_text(json.dumps(result["state"], indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if not (args.quiet_if_unchanged and not result["material_change"]):
        sys.stdout.write(result["digest"])
    return 3 if result["stopped"] else 0


if __name__ == "__main__":
    sys.exit(main())
