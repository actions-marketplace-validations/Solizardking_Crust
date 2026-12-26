#!/usr/bin/env python3
"""Verify a Crust bounty claim against the four eligibility gates.

Checks (fail-closed):
  1. fork         - Claimant owns a real GitHub fork of the target repo.
  2. pr_from_fork - The PR is authored by the claimant from their own fork.
  3. activated    - An authorized maintainer activated the claimant for the issue/slot.
  4. signoff      - Every commit on the PR carries a valid DCO Signed-off-by trailer.

Usage:
  python3 scripts/verify_bounty_claim.py --issue 258 --pr 279 --slot crust-258-1 --strict
  python3 scripts/verify_bounty_claim.py --from-comment-env --out report.json --markdown-out report.md
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

SCHEMA_VERSION = "crust/bounty-claim-verification/v1"
DEFAULT_REPO = "Solizardking/Crust"
API_BASE = "https://api.github.com"
API_VERSION = "2022-11-28"
USER_AGENT = "crust-bounty-claim-gate"
DEFAULT_TIMEOUT = 20
DEFAULT_PER_PAGE = 100
DEFAULT_MAX_PAGES = 20
COMMENT_MARKER = "<!-- crust-bounty-claim-gate -->"
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LEDGER = ROOT / "bounties" / "ledger.json"

AUTHORIZED_ASSOCIATIONS = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})
# Maintainer logins authorized to activate bounty slots by login alone,
# regardless of author_association (e.g. activations posted from the
# maintainer's second account). Seeded defaults; --maintainers adds more.
MAINTAINER_LOGINS = frozenset({"solizardking", "8bitsats"})

REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
USER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}(?:\[bot\])?$")
SLOT_RE = re.compile(r"^[A-Za-z0-9._-]{1,80}$")
SLOT_MENTION_RE = re.compile(r"\bcrust-\d+-[A-Za-z0-9_-]+\b", re.IGNORECASE)
SIGNOFF_RE = re.compile(
    r"^Signed-off-by:\s+\S.*<[^<>\s@]+@[^<>\s@]+>\s*$",
    re.MULTILINE,
)
LINK_NEXT_RE = re.compile(r'<([^>]+)>\s*;\s*rel="next"', re.IGNORECASE)
SHELL_META_RE = re.compile(r"[;|&`$()<>\\'\"\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
COMMAND_LINE_RE = re.compile(r"^\s*/verify-claim(?:[ \t]+(.*))?$")
FENCED_CODE_RE = re.compile(r"(```|~~~).*?\1", re.DOTALL)
BLOCKQUOTE_RE = re.compile(r"^\s*>.*$", re.MULTILINE)
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+|;\s+")
ALLOWED_COMMENT_FLAGS = frozenset({"--repo", "--issue", "--pr", "--user", "--slot"})

GENERAL_REFUSAL_RE = re.compile(
    r"(?:"
    r"\bhold\s+off\b"
    r"|\bnot\s+(?:yet\s+)?activated\b"
    r"|\bnever\s+activated\b"
    r"|\bplease\s+wait\b"
    r"|\bwait\s+(?:until|for)\b"
    r"|\bdo\s+not\s+(?:begin|proceed|work|claim)\b"
    r"|\bdon['\u2019]t\s+(?:begin|proceed|work|claim)\b"
    r"|\bdeclin(?:e|ed)\b"
    r"|\breject(?:ed)?\b"
    r"|\bcancel(?:led|ed)?\b"
    r")",
    re.IGNORECASE,
)


def now_iso() -> str:
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def get_token() -> str | None:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        cleaned = token.strip()
        return cleaned if cleaned else None
    return None


def validate_repo(value: str) -> str:
    if not isinstance(value, str) or not REPO_RE.fullmatch(value):
        raise ValueError(f"Invalid repository name: {value!r}")
    return value


def validate_user(value: str) -> str:
    if not isinstance(value, str) or not USER_RE.fullmatch(value):
        raise ValueError(f"Invalid GitHub username: {value!r}")
    return value


def validate_slot(value: str) -> str:
    if not isinstance(value, str) or not SLOT_RE.fullmatch(value):
        raise ValueError(f"Invalid slot identifier: {value!r}")
    return value


def validate_positive_int(value: Any, label: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"Invalid {label}: {value!r}")
    if isinstance(value, int):
        num = value
    elif isinstance(value, str) and re.fullmatch(r"[0-9]+", value.strip()):
        num = int(value.strip())
    else:
        raise ValueError(f"Invalid {label}: {value!r}")
    if num <= 0:
        raise ValueError(f"{label} must be a positive integer, got {num}")
    return num


def _is_safe_api_url(url: str) -> bool:
    if not isinstance(url, str):
        return False
    parsed = urllib.parse.urlparse(url)
    return parsed.scheme == "https" and parsed.netloc.lower() == "api.github.com"


def _parse_next_link(link_header: str | None) -> str | None:
    if not link_header:
        return None
    match = LINK_NEXT_RE.search(link_header)
    if not match:
        return None
    return match.group(1).strip()


def _header_value(headers: Any, name: str) -> str | None:
    if headers is None:
        return None
    if hasattr(headers, "get"):
        val = headers.get(name)
        if val is not None:
            return str(val)
        lower_name = name.lower()
        for key in getattr(headers, "keys", lambda: [])():
            if str(key).lower() == lower_name:
                return str(headers.get(key))
    return None


class GitHubAPIError(Exception):
    """Structured error from the GitHub API client."""

    def __init__(
        self,
        message: str,
        status: int | None = None,
        rate_limited: bool = False,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        self.rate_limited = rate_limited


class GitHubClient:
    """Minimal stdlib GitHub REST client with pagination and rate-limit detection."""

    def __init__(
        self,
        token: str | None = None,
        opener: Callable[..., Any] | None = None,
        timeout: int = DEFAULT_TIMEOUT,
        per_page: int = DEFAULT_PER_PAGE,
        max_pages: int = DEFAULT_MAX_PAGES,
    ) -> None:
        self._token = token
        self._opener = opener if opener is not None else urllib.request.urlopen
        self.timeout = timeout
        self.per_page = per_page
        self.max_pages = max_pages

    def _build_headers(self, has_body: bool = False) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": API_VERSION,
            "User-Agent": USER_AGENT,
        }
        if has_body:
            headers["Content-Type"] = "application/json"
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    def _request_json(
        self,
        method: str,
        url: str,
        payload: dict[str, Any] | None = None,
    ) -> tuple[Any, Any, int]:
        if not _is_safe_api_url(url):
            raise GitHubAPIError(f"Refusing non-GitHub API URL: {url}")

        data = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")

        req = urllib.request.Request(
            url,
            data=data,
            headers=self._build_headers(has_body=data is not None),
            method=method,
        )
        try:
            resp = self._opener(req, timeout=self.timeout)
            with resp as handle:
                raw = handle.read()
                resp_headers = getattr(handle, "headers", {})
                status = getattr(handle, "status", None)
                if status is None and hasattr(handle, "getcode"):
                    status = handle.getcode()
                status_int = int(status) if status is not None else 200
        except urllib.error.HTTPError as exc:
            code = int(exc.code)
            resp_headers = exc.headers
            remaining = _header_value(resp_headers, "X-RateLimit-Remaining")
            retry_after = _header_value(resp_headers, "Retry-After")
            reset_at = _header_value(resp_headers, "X-RateLimit-Reset")
            is_rate_limit = code in (403, 429) and (
                remaining == "0" or retry_after is not None or code == 429
            )
            if is_rate_limit:
                parts = [f"GitHub API rate limit exceeded (HTTP {code})"]
                if retry_after:
                    parts.append(f"retry-after={retry_after}s")
                if reset_at:
                    parts.append(f"reset={reset_at}")
                raise GitHubAPIError("; ".join(parts), status=code, rate_limited=True) from None
            reason = str(exc.reason or "HTTP error")
            raise GitHubAPIError(f"GitHub API HTTP {code} for {url}: {reason}", status=code) from None
        except urllib.error.URLError as exc:
            raise GitHubAPIError(f"Network error contacting GitHub API for {url}: {exc.reason}") from None
        except TimeoutError:
            raise GitHubAPIError(f"Timeout contacting GitHub API for {url}") from None
        except OSError as exc:
            raise GitHubAPIError(f"I/O error contacting GitHub API for {url}: {exc}") from None

        if isinstance(raw, bytes):
            text = raw.decode("utf-8", errors="replace")
        else:
            text = str(raw)

        if not text.strip():
            return None, resp_headers, status_int

        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise GitHubAPIError(f"Invalid JSON from GitHub API for {url}: {exc.msg}") from None
        return parsed, resp_headers, status_int

    def get_json(self, path_or_url: str) -> Any:
        url = path_or_url if path_or_url.startswith("https://") else f"{API_BASE}{path_or_url}"
        data, _, _ = self._request_json("GET", url)
        return data

    def get_paginated(self, path: str) -> list[Any]:
        sep = "&" if "?" in path else "?"
        url: str | None = f"{API_BASE}{path}{sep}per_page={self.per_page}"
        items: list[Any] = []
        pages = 0

        while url is not None:
            if not _is_safe_api_url(url):
                raise GitHubAPIError(f"Refusing unsafe pagination URL: {url}")
            pages += 1
            data, resp_headers, _ = self._request_json("GET", url)
            if not isinstance(data, list):
                raise GitHubAPIError(f"Expected JSON array from paginated endpoint {url}")
            items.extend(data)
            next_url = _parse_next_link(_header_value(resp_headers, "Link"))
            if next_url is not None and pages >= self.max_pages:
                raise GitHubAPIError(
                    f"Pagination exceeded max_pages={self.max_pages} for {path}; results truncated"
                )
            url = next_url

        return items

    def post_json(self, path: str, payload: dict[str, Any]) -> Any:
        data, _, _ = self._request_json("POST", f"{API_BASE}{path}", payload=payload)
        return data

    def patch_json(self, path: str, payload: dict[str, Any]) -> Any:
        data, _, _ = self._request_json("PATCH", f"{API_BASE}{path}", payload=payload)
        return data


def load_ledger(ledger_path: Path | None) -> dict[str, Any] | None:
    if ledger_path is None or not ledger_path.is_file():
        return None
    with open(ledger_path, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"Ledger must be a JSON object: {ledger_path}")
    return data


def find_ledger_slot(ledger: dict[str, Any] | None, slot_id: str | None) -> dict[str, Any] | None:
    if not ledger or not slot_id:
        return None
    slots = ledger.get("slots")
    if not isinstance(slots, list):
        return None
    for slot in slots:
        if isinstance(slot, dict) and slot.get("slot_id") == slot_id:
            return slot
    return None


def strip_markdown_non_prose(body: str) -> str:
    text = body.replace("\r\n", "\n").replace("\r", "\n")
    text = FENCED_CODE_RE.sub("", text)
    text = BLOCKQUOTE_RE.sub("", text)
    return text


def _mentions_other_activated_user(sentence: str, user: str) -> bool:
    pattern = re.compile(
        r"\b(?:(?:already|just|previously|instead)\s+)?activated(?:\s*[,:\u2014-]?\s*(?:(?:this|the)\s+)?(?:slot\s+)?(?:for\s+)?|\s+to\s+)@([A-Za-z0-9][A-Za-z0-9-]{0,38}(?:\[bot\])?)",
        re.IGNORECASE,
    )
    user_lower = user.lower()
    for match in pattern.finditer(sentence):
        if match.group(1).lower() != user_lower:
            return True
    assigned_pat = re.compile(
        r"\bassigned\s+(?:(?:this|the)\s+)?(?:slot\s+)?to\s+@([A-Za-z0-9][A-Za-z0-9-]{0,38}(?:\[bot\])?)",
        re.IGNORECASE,
    )
    for match in assigned_pat.finditer(sentence):
        if match.group(1).lower() != user_lower:
            return True
    return False


def comment_activates_user(
    body: str,
    user: str,
    slot_id: str | None = None,
) -> bool:
    cleaned = strip_markdown_non_prose(body)
    if not cleaned.strip():
        return False

    if slot_id:
        mentioned_slots = {m.lower() for m in SLOT_MENTION_RE.findall(cleaned)}
        if mentioned_slots and slot_id.lower() not in mentioned_slots:
            return False

    u_pat = rf"@{re.escape(user)}(?![A-Za-z0-9_-])"
    user_re = re.compile(u_pat, re.IGNORECASE)
    positive_patterns = (
        re.compile(
            rf"\b(?:activated|activating|activate)[*_]*\s*[,:\u2014-]?\s*(?:(?:this|the)\s+)?(?:slot\s+)?(?:for\s+)?{u_pat}",
            re.IGNORECASE,
        ),
        re.compile(
            rf"\b(?:activated|activating|activate)\s+[^.!?\n]{{0,40}}\bfor\s+{u_pat}",
            re.IGNORECASE,
        ),
        re.compile(
            rf"{u_pat}\s+(?:is|has\s+been|was)\s+(?:just\s+|now\s+|officially\s+)?activated\b",
            re.IGNORECASE,
        ),
        re.compile(
            rf"{u_pat}\s*[,:\u2014-]\s*(?:you(?:'re|\s+are)\s+)?(?:now\s+)?activated\b",
            re.IGNORECASE,
        ),
        re.compile(
            rf"\bassigned\s+(?:(?:this|the)\s+)?(?:slot\s+)?to\s+{u_pat}",
            re.IGNORECASE,
        ),
        re.compile(
            rf"\bapproved\s+(?:and\s+activated\s+)?for\s+{u_pat}",
            re.IGNORECASE,
        ),
        re.compile(
            rf"{u_pat}\s+activated\b",
            re.IGNORECASE,
        ),
    )
    direct_you_re = re.compile(r"\byou(?:'re|\s+are)\s+(?:now\s+|officially\s+)?activated\b", re.IGNORECASE)

    for raw_sentence in SENTENCE_SPLIT_RE.split(cleaned):
        sentence = raw_sentence.strip()
        if not sentence or not user_re.search(sentence):
            continue
        if _mentions_other_activated_user(sentence, user):
            continue
        if GENERAL_REFUSAL_RE.search(sentence):
            continue
        if any(pat.search(sentence) for pat in positive_patterns):
            return True
        if direct_you_re.search(sentence):
            return True
    return False


def has_valid_signoff(message: str) -> bool:
    normalized = message.replace("\r\n", "\n").replace("\r", "\n")
    return bool(SIGNOFF_RE.search(normalized))


def _repo_matches_claimant_fork(
    repo_obj: Any,
    user: str,
    target_repo: str,
) -> bool:
    if not isinstance(repo_obj, dict):
        return False
    if repo_obj.get("fork") is not True:
        return False
    owner = repo_obj.get("owner")
    owner_login = owner.get("login") if isinstance(owner, dict) else None
    if not isinstance(owner_login, str) or owner_login.lower() != user.lower():
        return False
    parent = repo_obj.get("parent")
    parent_full = parent.get("full_name") if isinstance(parent, dict) else None
    if not isinstance(parent_full, str) or parent_full.lower() != target_repo.lower():
        return False
    return True


def verify_claim(
    *,
    client: GitHubClient,
    repo: str,
    pr: int,
    issue: int | None = None,
    user: str | None = None,
    slot_id: str | None = None,
    ledger: dict[str, Any] | None = None,
    maintainers: set[str] | None = None,
) -> dict[str, Any]:
    repo = validate_repo(repo)
    pr = validate_positive_int(pr, "pr")
    if issue is not None:
        issue = validate_positive_int(issue, "issue")
    if user is not None:
        user = validate_user(user)
    if slot_id is not None:
        slot_id = validate_slot(slot_id)

    explicit_maintainers = {m.strip().lower() for m in (maintainers or set()) if m.strip()} | MAINTAINER_LOGINS
    base_repo_name = repo.split("/", 1)[1]

    checks: dict[str, bool] = {
        "fork": False,
        "pr_from_fork": False,
        "activated": False,
        "signoff": False,
    }
    details: dict[str, str] = {
        "fork": "not checked",
        "pr_from_fork": "not checked",
        "activated": "not checked",
        "signoff": "not checked",
    }
    errors: list[str] = []
    fork_url: str | None = None
    pr_url: str | None = None
    activation_comment_url: str | None = None
    commit_count = 0
    unsigned_commits: list[str] = []
    repo_cache: dict[str, tuple[dict[str, Any] | None, GitHubAPIError | None]] = {}

    def fetch_repo_cached(full_name: str) -> tuple[dict[str, Any] | None, GitHubAPIError | None]:
        key = full_name.lower()
        if key in repo_cache:
            return repo_cache[key]
        try:
            data = client.get_json(f"/repos/{full_name}")
            if not isinstance(data, dict):
                err = GitHubAPIError(f"Expected JSON object for /repos/{full_name}")
                repo_cache[key] = (None, err)
                return None, err
            repo_cache[key] = (data, None)
            return data, None
        except GitHubAPIError as exc:
            repo_cache[key] = (None, exc)
            return None, exc

    # Resolve ledger slot first so --slot can supply issue when omitted.
    slot_entry = find_ledger_slot(ledger, slot_id)
    if slot_entry is not None and issue is None and slot_entry.get("issue") is not None:
        try:
            issue = validate_positive_int(slot_entry["issue"], "ledger slot issue")
        except ValueError as exc:
            errors.append(str(exc))

    # Fetch pull request metadata (used for Gate 1 hint, user default, and Gate 2).
    pr_data: dict[str, Any] | None = None
    pr_fetch_error: str | None = None
    try:
        fetched_pr = client.get_json(f"/repos/{repo}/pulls/{pr}")
        if not isinstance(fetched_pr, dict):
            pr_fetch_error = f"Expected JSON object for /repos/{repo}/pulls/{pr}"
            errors.append(pr_fetch_error)
        else:
            pr_data = fetched_pr
            if isinstance(fetched_pr.get("html_url"), str):
                pr_url = fetched_pr["html_url"]
    except GitHubAPIError as exc:
        pr_fetch_error = exc.message
        errors.append(exc.message)

    if user is None and pr_data is not None:
        pr_user = pr_data.get("user")
        pr_login = pr_user.get("login") if isinstance(pr_user, dict) else None
        if isinstance(pr_login, str):
            try:
                user = validate_user(pr_login)
            except ValueError as exc:
                errors.append(str(exc))

    if user is None:
        if pr_fetch_error is None:
            errors.append("Could not determine claimant GitHub username from --user or PR metadata")
        details["fork"] = "Cannot verify fork without claimant username."
        details["pr_from_fork"] = pr_fetch_error or "Cannot verify PR without claimant username."
        details["activated"] = "Cannot verify activation without claimant username."
        details["signoff"] = "Cannot verify commit sign-offs without claimant PR metadata."
        return {
            "schema": SCHEMA_VERSION,
            "repo": repo,
            "user": None,
            "issue": issue,
            "slot_id": slot_id,
            "pr": pr,
            "fork_url": None,
            "pr_url": pr_url,
            "activation_comment_url": None,
            "checks": checks,
            "details": details,
            "commit_count": 0,
            "unsigned_commits": [],
            "eligible": False,
            "errors": errors,
            "checked_at": now_iso(),
        }

    # Gate 1: fork
    fork_candidates: list[str] = []
    if pr_data is not None:
        head = pr_data.get("head")
        head_repo = head.get("repo") if isinstance(head, dict) else None
        if isinstance(head_repo, dict):
            head_owner = head_repo.get("owner")
            head_owner_login = head_owner.get("login") if isinstance(head_owner, dict) else None
            head_full = head_repo.get("full_name")
            if (
                isinstance(head_full, str)
                and REPO_RE.fullmatch(head_full)
                and isinstance(head_owner_login, str)
                and head_owner_login.lower() == user.lower()
            ):
                fork_candidates.append(head_full)

    direct_full = f"{user}/{base_repo_name}"
    if all(c.lower() != direct_full.lower() for c in fork_candidates):
        fork_candidates.append(direct_full)

    found_fork: dict[str, Any] | None = None
    fork_probe_error: str | None = None
    for candidate in fork_candidates:
        cand_obj, cand_err = fetch_repo_cached(candidate)
        if cand_err is not None:
            if cand_err.status == 404:
                continue
            fork_probe_error = cand_err.message
            errors.append(cand_err.message)
            break
        if _repo_matches_claimant_fork(cand_obj, user, repo):
            found_fork = cand_obj
            break

    if found_fork is None and fork_probe_error is None:
        try:
            forks = client.get_paginated(f"/repos/{repo}/forks")
            for item in forks:
                if not isinstance(item, dict):
                    continue
                owner = item.get("owner")
                owner_login = owner.get("login") if isinstance(owner, dict) else None
                if not isinstance(owner_login, str) or owner_login.lower() != user.lower():
                    continue
                candidate_obj = item
                if not isinstance(candidate_obj.get("parent"), dict):
                    full_name = candidate_obj.get("full_name")
                    if isinstance(full_name, str) and REPO_RE.fullmatch(full_name):
                        hydrated, hyd_err = fetch_repo_cached(full_name)
                        if hyd_err is not None:
                            errors.append(hyd_err.message)
                            fork_probe_error = hyd_err.message
                            break
                        if hydrated is not None:
                            candidate_obj = hydrated
                if _repo_matches_claimant_fork(candidate_obj, user, repo):
                    found_fork = candidate_obj
                    break
        except GitHubAPIError as exc:
            fork_probe_error = exc.message
            errors.append(exc.message)

    if found_fork is not None:
        checks["fork"] = True
        fork_url = found_fork.get("html_url") if isinstance(found_fork.get("html_url"), str) else None
        full_name = found_fork.get("full_name", f"{user}/{base_repo_name}")
        details["fork"] = f"Verified fork {full_name} with parent {repo}."
    elif fork_probe_error is not None:
        checks["fork"] = False
        details["fork"] = f"Fork verification failed due to API error: {fork_probe_error}"
    else:
        checks["fork"] = False
        details["fork"] = f"No verified fork of {repo} owned by @{user} was found."

    # Gate 2: pr_from_fork
    if pr_data is None:
        checks["pr_from_fork"] = False
        details["pr_from_fork"] = f"PR #{pr} could not be fetched: {pr_fetch_error}"
    else:
        pr_user_obj = pr_data.get("user")
        pr_author = pr_user_obj.get("login") if isinstance(pr_user_obj, dict) else None
        base_obj = pr_data.get("base")
        base_repo_obj = base_obj.get("repo") if isinstance(base_obj, dict) else None
        base_full = base_repo_obj.get("full_name") if isinstance(base_repo_obj, dict) else None
        head_obj = pr_data.get("head")
        head_repo_obj = head_obj.get("repo") if isinstance(head_obj, dict) else None

        if not isinstance(pr_author, str) or pr_author.lower() != user.lower():
            checks["pr_from_fork"] = False
            details["pr_from_fork"] = (
                f"PR #{pr} author is @{pr_author or 'unknown'}, expected @{user}."
            )
        elif not isinstance(base_full, str) or base_full.lower() != repo.lower():
            checks["pr_from_fork"] = False
            details["pr_from_fork"] = (
                f"PR #{pr} targets {base_full or 'unknown'}, expected {repo}."
            )
        elif not isinstance(head_repo_obj, dict):
            checks["pr_from_fork"] = False
            details["pr_from_fork"] = (
                f"PR #{pr} head repository is missing or deleted."
            )
        else:
            head_owner_obj = head_repo_obj.get("owner")
            head_owner = head_owner_obj.get("login") if isinstance(head_owner_obj, dict) else None
            head_full = head_repo_obj.get("full_name")
            if head_repo_obj.get("fork") is not True:
                checks["pr_from_fork"] = False
                details["pr_from_fork"] = (
                    f"PR #{pr} head repository {head_full or 'unknown'} is not a fork."
                )
            elif not isinstance(head_owner, str) or head_owner.lower() != user.lower():
                checks["pr_from_fork"] = False
                details["pr_from_fork"] = (
                    f"PR #{pr} head repository is owned by @{head_owner or 'unknown'}, expected @{user}."
                )
            elif not isinstance(head_full, str) or not REPO_RE.fullmatch(head_full):
                checks["pr_from_fork"] = False
                details["pr_from_fork"] = f"PR #{pr} head repository name is invalid."
            else:
                hydrated_head, head_err = fetch_repo_cached(head_full)
                if head_err is not None:
                    checks["pr_from_fork"] = False
                    if head_err.status != 404:
                        details["pr_from_fork"] = (
                            f"Could not verify PR #{pr} head repository parent: {head_err.message}"
                        )
                    else:
                        details["pr_from_fork"] = (
                            f"PR #{pr} head repository {head_full} could not be fetched (HTTP 404)."
                        )
                        errors.append(head_err.message)
                elif not _repo_matches_claimant_fork(hydrated_head, user, repo):
                    checks["pr_from_fork"] = False
                    parent_obj = (hydrated_head or {}).get("parent")
                    parent_name = parent_obj.get("full_name") if isinstance(parent_obj, dict) else None
                    details["pr_from_fork"] = (
                        f"PR #{pr} head repository {head_full} parent is "
                        f"{parent_name or 'none'}, expected {repo}."
                    )
                else:
                    checks["pr_from_fork"] = True
                    if fork_url is None and isinstance((hydrated_head or {}).get("html_url"), str):
                        fork_url = hydrated_head["html_url"]
                    details["pr_from_fork"] = (
                        f"PR #{pr} is authored by @{user} from verified fork {head_full}."
                    )

    # Gate 3: activated
    ledger_blocked = False
    if slot_entry is not None:
        slot_issue = slot_entry.get("issue")
        slot_contributor = slot_entry.get("contributor")
        if issue is not None and slot_issue != issue:
            ledger_blocked = True
            checks["activated"] = False
            details["activated"] = (
                f"Ledger slot {slot_id} belongs to issue #{slot_issue}, not #{issue}."
            )
        elif (
            isinstance(slot_contributor, str)
            and slot_contributor.strip()
            and slot_contributor.strip().lower() != user.lower()
        ):
            ledger_blocked = True
            checks["activated"] = False
            details["activated"] = (
                f"Ledger slot {slot_id} is assigned to @{slot_contributor.strip()}, not @{user}."
            )

    if not ledger_blocked:
        if issue is None:
            checks["activated"] = False
            details["activated"] = "No issue number provided or resolved from ledger slot."
        else:
            try:
                issue_data = client.get_json(f"/repos/{repo}/issues/{issue}")
                if not isinstance(issue_data, dict):
                    errors.append(f"Expected JSON object for /repos/{repo}/issues/{issue}")
                    checks["activated"] = False
                    details["activated"] = f"Issue #{issue} response was not a JSON object."
                elif "pull_request" in issue_data:
                    checks["activated"] = False
                    details["activated"] = f"Target #{issue} is a pull request, not an issue."
                else:
                    comments = client.get_paginated(f"/repos/{repo}/issues/{issue}/comments")
                    matched_url: str | None = None
                    matched_author: str | None = None
                    for comment in comments:
                        if not isinstance(comment, dict):
                            continue
                        comment_user = comment.get("user")
                        comment_author = (
                            comment_user.get("login") if isinstance(comment_user, dict) else ""
                        )
                        if not isinstance(comment_author, str) or not comment_author:
                            continue
                        association = str(comment.get("author_association") or "").upper()
                        is_authorized = (
                            association in AUTHORIZED_ASSOCIATIONS
                            or comment_author.lower() in explicit_maintainers
                        )
                        if not is_authorized:
                            continue
                        body = comment.get("body")
                        if not isinstance(body, str):
                            continue
                        if comment_activates_user(body, user, slot_id=slot_id):
                            matched_url = (
                                comment.get("html_url")
                                if isinstance(comment.get("html_url"), str)
                                else None
                            )
                            matched_author = comment_author
                            break
                    if matched_author is not None:
                        checks["activated"] = True
                        activation_comment_url = matched_url
                        slot_note = f" for slot {slot_id}" if slot_id else ""
                        details["activated"] = (
                            f"Maintainer @{matched_author} activated @{user} on issue #{issue}{slot_note}."
                        )
                    else:
                        checks["activated"] = False
                        slot_note = f" (slot {slot_id})" if slot_id else ""
                        details["activated"] = (
                            f"No authorized maintainer activation comment for @{user} "
                            f"was found on issue #{issue}{slot_note}."
                        )
            except GitHubAPIError as exc:
                errors.append(exc.message)
                checks["activated"] = False
                details["activated"] = f"Activation verification failed due to API error: {exc.message}"

    # Gate 4: signoff
    try:
        commits = client.get_paginated(f"/repos/{repo}/pulls/{pr}/commits")
        commit_count = len(commits)
        if commit_count == 0:
            checks["signoff"] = False
            details["signoff"] = f"PR #{pr} contains 0 commits."
        else:
            for item in commits:
                if not isinstance(item, dict):
                    unsigned_commits.append("unknown")
                    continue
                sha = str(item.get("sha") or "unknown")
                commit_meta = item.get("commit")
                message = commit_meta.get("message") if isinstance(commit_meta, dict) else ""
                if not isinstance(message, str) or not has_valid_signoff(message):
                    unsigned_commits.append(sha)
            if unsigned_commits:
                checks["signoff"] = False
                details["signoff"] = (
                    f"{len(unsigned_commits)} of {commit_count} commit(s) lack a valid "
                    "Signed-off-by trailer."
                )
            else:
                checks["signoff"] = True
                details["signoff"] = (
                    f"All {commit_count} commit(s) include a valid Signed-off-by trailer."
                )
    except GitHubAPIError as exc:
        errors.append(exc.message)
        checks["signoff"] = False
        details["signoff"] = f"Commit sign-off verification failed due to API error: {exc.message}"

    eligible = all(checks.values()) and len(errors) == 0

    return {
        "schema": SCHEMA_VERSION,
        "repo": repo,
        "user": user,
        "issue": issue,
        "slot_id": slot_id,
        "pr": pr,
        "fork_url": fork_url,
        "pr_url": pr_url,
        "activation_comment_url": activation_comment_url,
        "checks": checks,
        "details": details,
        "commit_count": commit_count,
        "unsigned_commits": unsigned_commits,
        "eligible": eligible,
        "errors": errors,
        "checked_at": now_iso(),
    }


def _escape_md_cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def render_markdown(report: dict[str, Any]) -> str:
    checks = report.get("checks") or {}
    details = report.get("details") or {}
    passed = sum(1 for key in ("fork", "pr_from_fork", "activated", "signoff") if checks.get(key) is True)
    verdict = "ELIGIBLE" if report.get("eligible") is True else "INELIGIBLE"
    if report.get("errors"):
        verdict = "ERROR / INELIGIBLE"

    user_label = f"`@{report['user']}`" if report.get("user") else "unknown"
    slot_label = f"`{report['slot_id']}`" if report.get("slot_id") else "none"
    issue_label = f"#{report['issue']}" if report.get("issue") is not None else "none"
    pr_label = f"#{report['pr']}" if report.get("pr") is not None else "none"

    rows = [
        ("fork", "Claimant owns fork"),
        ("pr_from_fork", "PR opened from claimant fork"),
        ("activated", "Maintainer activation verified"),
        ("signoff", "All PR commits signed off"),
    ]
    lines = [
        COMMENT_MARKER,
        f"### Crust Bounty Claim Gate — {verdict} ({passed}/4)",
        "",
        f"- **Repository:** `{report.get('repo', '')}`",
        f"- **Claimant:** {user_label} | **Issue:** {issue_label} | **Slot:** {slot_label} | **PR:** {pr_label}",
        "",
        "| Gate | Status | Details |",
        "| --- | --- | --- |",
    ]
    for key, label in rows:
        status = "PASS" if checks.get(key) is True else "FAIL"
        detail_text = _escape_md_cell(str(details.get(key, "")))
        lines.append(f"| {label} | {status} | {detail_text} |")

    unsigned = report.get("unsigned_commits") or []
    if unsigned:
        short_shas = ", ".join(f"`{sha[:12]}`" for sha in unsigned)
        lines.append("")
        lines.append(f"**Unsigned commits:** {short_shas}")

    errors = report.get("errors") or []
    if errors:
        lines.append("")
        lines.append("**Errors:**")
        for err in errors:
            lines.append(f"- {_escape_md_cell(str(err))}")

    lines.append("")
    lines.append(f"_Checked at {report.get('checked_at', '')} · schema `{report.get('schema', SCHEMA_VERSION)}`_")
    return "\n".join(lines) + "\n"


def render_badge_svg(report: dict[str, Any]) -> str:
    checks = report.get("checks") or {}
    passed = sum(1 for key in ("fork", "pr_from_fork", "activated", "signoff") if checks.get(key) is True)
    errors = report.get("errors") or []
    if errors:
        right_text = "error"
        right_color = "#b45309"
    elif report.get("eligible") is True:
        right_text = f"eligible ({passed}/4)"
        right_color = "#15803d"
    else:
        right_text = f"ineligible ({passed}/4)"
        right_color = "#b91c1c"

    left_text = "crust claim"
    left_width = max(76, len(left_text) * 7 + 16)
    right_width = max(62, len(right_text) * 7 + 18)
    total_width = left_width + right_width
    left_x = left_width // 2
    right_x = left_width + right_width // 2
    aria_label = html.escape(f"{left_text}: {right_text}", quote=True)
    left_escaped = html.escape(left_text)
    right_escaped = html.escape(right_text)

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total_width}" height="20" '
        f'role="img" aria-label="{aria_label}">'
        f'<title>{aria_label}</title>'
        f'<rect width="{left_width}" height="20" rx="3" fill="#1f2937"/>'
        f'<rect x="{left_width}" width="{right_width}" height="20" rx="3" fill="{right_color}"/>'
        f'<rect x="{left_width}" width="4" height="20" fill="{right_color}"/>'
        f'<g fill="#ffffff" text-anchor="middle" '
        f'font-family="Verdana,Geneva,DejaVu Sans,sans-serif" font-size="11">'
        f'<text x="{left_x}" y="14">{left_escaped}</text>'
        f'<text x="{right_x}" y="14">{right_escaped}</text>'
        f'</g></svg>\n'
    )


def parse_verify_claim_comment(comment_body: str) -> dict[str, str]:
    """Strictly parse a /verify-claim command from untrusted issue comment text."""
    command_args: str | None = None
    for line in comment_body.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        match = COMMAND_LINE_RE.match(line)
        if match:
            command_args = match.group(1) or ""
            break
    if command_args is None:
        raise ValueError("No /verify-claim command found in comment body.")

    if SHELL_META_RE.search(command_args):
        raise ValueError("Rejected /verify-claim command containing forbidden characters.")

    raw_tokens = [tok for tok in command_args.strip().split() if tok]
    parsed: dict[str, str] = {}
    idx = 0
    while idx < len(raw_tokens):
        token = raw_tokens[idx]
        if "=" in token:
            flag, value = token.split("=", 1)
            idx += 1
        else:
            flag = token
            if flag not in ALLOWED_COMMENT_FLAGS:
                raise ValueError(f"Unsupported /verify-claim flag: {flag}")
            if idx + 1 >= len(raw_tokens):
                raise ValueError(f"Missing value for /verify-claim flag: {flag}")
            value = raw_tokens[idx + 1]
            idx += 2

        if flag not in ALLOWED_COMMENT_FLAGS:
            raise ValueError(f"Unsupported /verify-claim flag: {flag}")
        if not value or value.startswith("-"):
            raise ValueError(f"Invalid value for /verify-claim flag {flag}")
        key = flag.removeprefix("--")
        if key == "repo":
            parsed[key] = validate_repo(value)
        elif key == "issue":
            parsed[key] = str(validate_positive_int(value, "issue"))
        elif key == "pr":
            parsed[key] = str(validate_positive_int(value, "pr"))
        elif key == "user":
            parsed[key] = validate_user(value)
        elif key == "slot":
            parsed[key] = validate_slot(value)
    return parsed


def resolve_inputs_from_comment_env(env: dict[str, str]) -> dict[str, Any]:
    event_name = (env.get("CLAIM_EVENT_NAME") or "").strip()
    comment_body = env.get("CLAIM_COMMENT_BODY") or ""
    repo_raw = (env.get("CLAIM_REPO") or DEFAULT_REPO).strip()
    is_pr = (env.get("CLAIM_IS_PR") or "").strip().lower() == "true"

    parsed_cmd: dict[str, str] = {}
    if event_name == "issue_comment" or comment_body.strip():
        parsed_cmd = parse_verify_claim_comment(comment_body)

    repo = validate_repo(parsed_cmd.get("repo") or repo_raw)

    pr_raw = parsed_cmd.get("pr") or (env.get("CLAIM_PR") or "").strip()
    issue_raw = parsed_cmd.get("issue") or (env.get("CLAIM_ISSUE") or "").strip()
    slot_raw = parsed_cmd.get("slot") or (env.get("CLAIM_SLOT") or "").strip()
    user_raw = parsed_cmd.get("user") or (env.get("CLAIM_USER") or "").strip()

    if not pr_raw and is_pr and issue_raw:
        pr_raw = issue_raw
        issue_raw = ""

    pr_num = validate_positive_int(pr_raw, "pr") if pr_raw else None
    issue_num = validate_positive_int(issue_raw, "issue") if issue_raw else None
    slot_id = validate_slot(slot_raw) if slot_raw else None
    user_login = validate_user(user_raw) if user_raw else None

    return {
        "repo": repo,
        "pr": pr_num,
        "issue": issue_num,
        "slot_id": slot_id,
        "user": user_login,
    }


def upsert_status_comment(
    client: GitHubClient,
    repo: str,
    target_number: int,
    markdown_body: str,
) -> dict[str, Any]:
    repo = validate_repo(repo)
    target_number = validate_positive_int(target_number, "comment target")
    if COMMENT_MARKER not in markdown_body:
        markdown_body = f"{COMMENT_MARKER}\n{markdown_body}"

    existing_id: int | None = None
    comments = client.get_paginated(f"/repos/{repo}/issues/{target_number}/comments")
    for comment in comments:
        if isinstance(comment, dict) and COMMENT_MARKER in str(comment.get("body") or ""):
            cid = comment.get("id")
            if isinstance(cid, int) and cid > 0:
                existing_id = cid
                break

    if existing_id is not None:
        return client.patch_json(
            f"/repos/{repo}/issues/comments/{existing_id}",
            {"body": markdown_body},
        )
    return client.post_json(
        f"/repos/{repo}/issues/{target_number}/comments",
        {"body": markdown_body},
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Verify a Crust bounty claim (4 gates).")
    parser.add_argument("--repo", default=DEFAULT_REPO, help="Target repo owner/name.")
    parser.add_argument("--user", default=None, help="Claimant GitHub login (defaults to PR author).")
    parser.add_argument("--issue", default=None, help="Bounty issue number.")
    parser.add_argument("--slot", default=None, help="Ledger slot_id (e.g. crust-258-1).")
    parser.add_argument("--pr", default=None, help="Pull request number.")
    parser.add_argument("--ledger", default=None, help="Path to bounties/ledger.json.")
    parser.add_argument("--no-ledger", action="store_true", help="Disable ledger lookup.")
    parser.add_argument(
        "--maintainers",
        default="",
        help="Comma-separated extra authorized maintainer logins.",
    )
    parser.add_argument(
        "--from-comment-env",
        action="store_true",
        help="Read untrusted claim inputs strictly from CLAIM_* environment variables.",
    )
    parser.add_argument("--out", default=None, help="Write JSON verification report to path.")
    parser.add_argument("--markdown-out", default=None, help="Write Markdown report to path.")
    parser.add_argument("--badge-out", default=None, help="Write SVG badge to path.")
    parser.add_argument(
        "--post-comment",
        action="store_true",
        help="Post or update the marker comment on the target issue/PR.",
    )
    parser.add_argument(
        "--comment-target",
        default=None,
        help="Issue/PR number for --post-comment (defaults to CLAIM_COMMENT_TARGET, PR, or issue).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 1 if the claim is not eligible.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.from_comment_env:
            resolved = resolve_inputs_from_comment_env(dict(os.environ))
            repo = resolved["repo"]
            user = resolved["user"]
            issue = resolved["issue"]
            slot_id = resolved["slot_id"]
            pr = resolved["pr"]
        else:
            repo = validate_repo(args.repo)
            user = validate_user(args.user) if args.user else None
            issue = validate_positive_int(args.issue, "issue") if args.issue is not None else None
            slot_id = validate_slot(args.slot) if args.slot else None
            pr = validate_positive_int(args.pr, "pr") if args.pr is not None else None

        if pr is None:
            raise ValueError("--pr is required (or must be supplied via CLAIM_PR / /verify-claim).")

        ledger: dict[str, Any] | None = None
        if not args.no_ledger:
            ledger_path = Path(args.ledger) if args.ledger else DEFAULT_LEDGER
            if args.ledger and not ledger_path.is_file():
                raise ValueError(f"Ledger file not found: {ledger_path}")
            ledger = load_ledger(ledger_path)

        maintainers = {
            validate_user(part.strip())
            for part in args.maintainers.split(",")
            if part.strip()
        }
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"error: could not read ledger: {exc}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print(f"error: malformed ledger JSON: {exc.msg}", file=sys.stderr)
        return 2

    client = GitHubClient(token=get_token())
    report = verify_claim(
        client=client,
        repo=repo,
        pr=pr,
        issue=issue,
        user=user,
        slot_id=slot_id,
        ledger=ledger,
        maintainers=maintainers,
    )

    json_text = json.dumps(report, indent=2) + "\n"
    md_text = render_markdown(report)

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json_text, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(json_text)

    if args.markdown_out:
        md_path = Path(args.markdown_out)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(md_text, encoding="utf-8", newline="\n")

    if args.badge_out:
        badge_path = Path(args.badge_out)
        badge_path.parent.mkdir(parents=True, exist_ok=True)
        badge_path.write_text(render_badge_svg(report), encoding="utf-8", newline="\n")

    if args.post_comment:
        raw_target = (
            args.comment_target
            or os.environ.get("CLAIM_COMMENT_TARGET")
            or (str(report["pr"]) if report.get("pr") is not None else "")
            or (str(report["issue"]) if report.get("issue") is not None else "")
        )
        try:
            target_num = validate_positive_int(raw_target, "comment target")
            upsert_status_comment(client, repo, target_num, md_text)
        except (ValueError, GitHubAPIError) as exc:
            print(f"error: failed to post verification comment: {exc}", file=sys.stderr)
            return 1

    if args.strict and not report["eligible"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
