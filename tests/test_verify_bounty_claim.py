"""Offline unit tests for scripts/verify_bounty_claim.py."""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.parse
from email.message import Message
from pathlib import Path
from unittest import mock

from scripts import verify_bounty_claim as vbc

REPO = "Solizardking/Crust"
USER = "TranDuy-eth"
OTHER_USER = "Luoxiaohai"
ISSUE = 258
PR = 279
SLOT = "crust-258-1"
SIGNOFF_LINE = "Signed-off-by: Tran Duy <tranduy@example.com>"
REAL_258_HOLDOFF = (
    "Thanks @Luoxiaohai — good plan, though this slot was just activated for "
    "@TranDuy-eth (the earliest requester). Please hold off on working on #258."
)


class FakeResponse:
    def __init__(self, payload, status: int = 200, headers: dict[str, str] | None = None) -> None:
        if isinstance(payload, (dict, list)):
            self._body = json.dumps(payload).encode("utf-8")
        elif isinstance(payload, str):
            self._body = payload.encode("utf-8")
        else:
            self._body = payload
        self.status = status
        self.headers = headers or {}

    def read(self) -> bytes:
        return self._body

    def getcode(self) -> int:
        return self.status

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False


def make_http_error(
    url: str,
    code: int,
    reason: str = "Error",
    headers: dict[str, str] | None = None,
) -> urllib.error.HTTPError:
    msg = Message()
    for key, val in (headers or {}).items():
        msg[key] = val
    return urllib.error.HTTPError(url, code, reason, msg, io.BytesIO(b"{}"))


def make_repo_obj(
    full_name: str,
    owner: str,
    *,
    is_fork: bool = True,
    parent_full_name: str | None = REPO,
    html_url: str | None = None,
) -> dict:
    data = {
        "full_name": full_name,
        "owner": {"login": owner},
        "fork": is_fork,
        "html_url": html_url or f"https://github.com/{full_name}",
    }
    if parent_full_name is not None:
        data["parent"] = {"full_name": parent_full_name}
    return data


def make_pr_obj(
    *,
    author: str = USER,
    base_full_name: str = REPO,
    head_repo: dict | None = None,
    use_default_head: bool = True,
) -> dict:
    if use_default_head and head_repo is None:
        # Mirrors GitHub /pulls/{n}, which omits `parent` on head.repo.
        head_repo = {
            "full_name": f"{USER}/Crust",
            "owner": {"login": USER},
            "fork": True,
            "html_url": f"https://github.com/{USER}/Crust",
        }
    return {
        "number": PR,
        "html_url": f"https://github.com/{REPO}/pull/{PR}",
        "user": {"login": author},
        "base": {"repo": {"full_name": base_full_name}},
        "head": {"repo": head_repo},
    }


def make_comment(
    author: str,
    body: str,
    *,
    association: str = "OWNER",
    comment_id: int = 8014262915,
) -> dict:
    return {
        "id": comment_id,
        "user": {"login": author},
        "author_association": association,
        "body": body,
        "html_url": f"https://github.com/{REPO}/issues/{ISSUE}#issuecomment-{comment_id}",
    }


def make_commit(sha: str, message: str) -> dict:
    return {"sha": sha, "commit": {"message": message}}


def make_ledger(
    *,
    slot_id: str = SLOT,
    issue: int = ISSUE,
    contributor: str = USER,
) -> dict:
    return {
        "slots": [
            {
                "slot_id": slot_id,
                "issue": issue,
                "contributor": contributor,
            }
        ]
    }


def build_opener(routes: dict[str, object]):
    calls: list[tuple[str, str]] = []

    def opener(req, timeout=20):
        url = req.full_url
        method = req.get_method()
        calls.append((method, url))
        if url not in routes:
            raise make_http_error(url, 404, "Not Found")
        handler = routes[url]
        if isinstance(handler, Exception):
            raise handler
        if callable(handler):
            return handler(req)
        return handler

    return opener, calls


def base_routes() -> dict[str, object]:
    return {
        f"https://api.github.com/repos/{REPO}/pulls/{PR}": FakeResponse(make_pr_obj()),
        f"https://api.github.com/repos/{USER}/Crust": FakeResponse(
            make_repo_obj(f"{USER}/Crust", USER)
        ),
        f"https://api.github.com/repos/{REPO}/issues/{ISSUE}": FakeResponse(
            {"number": ISSUE, "title": "Claim verification gate"}
        ),
        f"https://api.github.com/repos/{REPO}/issues/{ISSUE}/comments?per_page=100": FakeResponse(
            [make_comment("Solizardking", REAL_258_HOLDOFF, association="OWNER")]
        ),
        f"https://api.github.com/repos/{REPO}/pulls/{PR}/commits?per_page=100": FakeResponse(
            [make_commit("a" * 40, f"feat: claim gate\n\n{SIGNOFF_LINE}")]
        ),
    }


class VerifyBountyClaimTests(unittest.TestCase):
    def test_01_all_four_gates_pass_and_outputs_are_clean(self) -> None:
        opener, _ = build_opener(base_routes())
        client = vbc.GitHubClient(token="ghp_test", opener=opener)
        report = vbc.verify_claim(
            client=client,
            repo=REPO,
            pr=PR,
            issue=ISSUE,
            user=USER,
            slot_id=SLOT,
            ledger=make_ledger(),
        )
        self.assertIs(report["eligible"], True)
        self.assertEqual(report["schema"], "crust/bounty-claim-verification/v1")
        self.assertEqual(report["fork_url"], f"https://github.com/{USER}/Crust")
        self.assertEqual(report["pr_url"], f"https://github.com/{REPO}/pull/{PR}")
        self.assertEqual(
            report["activation_comment_url"],
            f"https://github.com/{REPO}/issues/{ISSUE}#issuecomment-8014262915",
        )
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["commit_count"], 1)
        self.assertEqual(report["unsigned_commits"], [])
        self.assertTrue(all(report["checks"].values()))

        json_text = json.dumps(report)
        md_text = vbc.render_markdown(report)
        svg_text = vbc.render_badge_svg(report)
        self.assertIn(vbc.COMMENT_MARKER, md_text)
        self.assertIn("eligible (4/4)", svg_text)
        forbidden = "st" + "ar"
        for text in (json_text, md_text, svg_text):
            self.assertNotIn(forbidden, text.lower())
            self.assertNotIn(forbidden + "red", text.lower())

    def test_02_gate_1_fail_non_fork_and_wrong_parent(self) -> None:
        # Non-fork same-name repo; /forks fallback has no matching claimant fork.
        routes = base_routes()
        routes[f"https://api.github.com/repos/{USER}/Crust"] = FakeResponse(
            make_repo_obj(f"{USER}/Crust", USER, is_fork=False, parent_full_name=None)
        )
        routes[f"https://api.github.com/repos/{REPO}/forks?per_page=100"] = FakeResponse([])
        opener, _ = build_opener(routes)
        report = vbc.verify_claim(
            client=vbc.GitHubClient(opener=opener),
            repo=REPO,
            pr=PR,
            issue=ISSUE,
            user=USER,
            slot_id=SLOT,
            ledger=make_ledger(),
        )
        self.assertIs(report["checks"]["fork"], False)
        self.assertIs(report["checks"]["pr_from_fork"], False)
        self.assertIs(report["checks"]["activated"], True)
        self.assertIs(report["checks"]["signoff"], True)
        self.assertIs(report["eligible"], False)

        # Wrong parent fork.
        routes_wrong_parent = base_routes()
        routes_wrong_parent[f"https://api.github.com/repos/{USER}/Crust"] = FakeResponse(
            make_repo_obj(f"{USER}/Crust", USER, is_fork=True, parent_full_name="OtherOrg/Crust")
        )
        routes_wrong_parent[f"https://api.github.com/repos/{REPO}/forks?per_page=100"] = FakeResponse([])
        opener2, _ = build_opener(routes_wrong_parent)
        report2 = vbc.verify_claim(
            client=vbc.GitHubClient(opener=opener2),
            repo=REPO,
            pr=PR,
            issue=ISSUE,
            user=USER,
            slot_id=SLOT,
            ledger=make_ledger(),
        )
        self.assertIs(report2["checks"]["fork"], False)
        self.assertIs(report2["eligible"], False)

    def test_03_gate_1_renamed_fork_via_paginated_forks_page_2(self) -> None:
        renamed = f"{USER}/crust-renamed"
        page1_url = f"https://api.github.com/repos/{REPO}/forks?per_page=100"
        page2_url = f"https://api.github.com/repos/{REPO}/forks?per_page=100&page=2"
        routes = base_routes()
        # PR head is from a different repo so Gate 2 fails while Gate 1 discovers renamed fork via page 2.
        routes[f"https://api.github.com/repos/{REPO}/pulls/{PR}"] = FakeResponse(
            make_pr_obj(
                head_repo={
                    "full_name": f"{USER}/not-the-fork",
                    "owner": {"login": USER},
                    "fork": False,
                }
            )
        )
        routes[f"https://api.github.com/repos/{USER}/not-the-fork"] = FakeResponse(
            make_repo_obj(f"{USER}/not-the-fork", USER, is_fork=False, parent_full_name=None)
        )
        del routes[f"https://api.github.com/repos/{USER}/Crust"]
        routes[page1_url] = FakeResponse(
            [make_repo_obj("someone/Crust", "someone", parent_full_name=REPO)],
            headers={"Link": f'<{page2_url}>; rel="next"'},
        )
        # Omit parent on /forks entry to prove hydration via /repos/{full_name}.
        routes[page2_url] = FakeResponse(
            [make_repo_obj(renamed, USER, is_fork=True, parent_full_name=None)]
        )
        routes[f"https://api.github.com/repos/{renamed}"] = FakeResponse(
            make_repo_obj(renamed, USER, is_fork=True, parent_full_name=REPO)
        )
        opener, _ = build_opener(routes)
        report = vbc.verify_claim(
            client=vbc.GitHubClient(opener=opener),
            repo=REPO,
            pr=PR,
            issue=ISSUE,
            user=USER,
            slot_id=SLOT,
            ledger=make_ledger(),
        )
        self.assertIs(report["checks"]["fork"], True)
        self.assertEqual(report["fork_url"], f"https://github.com/{renamed}")
        self.assertIs(report["checks"]["pr_from_fork"], False)
        self.assertIs(report["eligible"], False)

    def test_04_gate_2_failures(self) -> None:
        # 1. Deleted fork (head.repo is None).
        routes_deleted = base_routes()
        routes_deleted[f"https://api.github.com/repos/{REPO}/pulls/{PR}"] = FakeResponse(
            make_pr_obj(head_repo=None, use_default_head=False)
        )
        opener, _ = build_opener(routes_deleted)
        r_deleted = vbc.verify_claim(
            client=vbc.GitHubClient(opener=opener),
            repo=REPO,
            pr=PR,
            issue=ISSUE,
            user=USER,
            slot_id=SLOT,
            ledger=make_ledger(),
        )
        self.assertIs(r_deleted["checks"]["fork"], True)
        self.assertIs(r_deleted["checks"]["pr_from_fork"], False)
        self.assertIs(r_deleted["checks"]["activated"], True)
        self.assertIs(r_deleted["checks"]["signoff"], True)
        self.assertIs(r_deleted["eligible"], False)

        # 2. PR from another user's fork.
        routes_other_fork = base_routes()
        routes_other_fork[f"https://api.github.com/repos/{REPO}/pulls/{PR}"] = FakeResponse(
            make_pr_obj(
                head_repo={
                    "full_name": f"{OTHER_USER}/Crust",
                    "owner": {"login": OTHER_USER},
                    "fork": True,
                }
            )
        )
        opener2, _ = build_opener(routes_other_fork)
        r_other = vbc.verify_claim(
            client=vbc.GitHubClient(opener=opener2),
            repo=REPO,
            pr=PR,
            issue=ISSUE,
            user=USER,
            slot_id=SLOT,
            ledger=make_ledger(),
        )
        self.assertIs(r_other["checks"]["fork"], True)
        self.assertIs(r_other["checks"]["pr_from_fork"], False)
        self.assertIs(r_other["eligible"], False)

        # 3. PR author != --user.
        routes_wrong_author = base_routes()
        routes_wrong_author[f"https://api.github.com/repos/{REPO}/pulls/{PR}"] = FakeResponse(
            make_pr_obj(author=OTHER_USER)
        )
        opener3, _ = build_opener(routes_wrong_author)
        r_author = vbc.verify_claim(
            client=vbc.GitHubClient(opener=opener3),
            repo=REPO,
            pr=PR,
            issue=ISSUE,
            user=USER,
            slot_id=SLOT,
            ledger=make_ledger(),
        )
        self.assertIs(r_author["checks"]["fork"], True)
        self.assertIs(r_author["checks"]["pr_from_fork"], False)
        self.assertIs(r_author["eligible"], False)

        # 4. Non-fork head repository (e.g. branch on upstream).
        routes_nonfork_head = base_routes()
        routes_nonfork_head[f"https://api.github.com/repos/{REPO}/pulls/{PR}"] = FakeResponse(
            make_pr_obj(
                head_repo={
                    "full_name": REPO,
                    "owner": {"login": "Solizardking"},
                    "fork": False,
                }
            )
        )
        opener4, _ = build_opener(routes_nonfork_head)
        r_nonfork = vbc.verify_claim(
            client=vbc.GitHubClient(opener=opener4),
            repo=REPO,
            pr=PR,
            issue=ISSUE,
            user=USER,
            slot_id=SLOT,
            ledger=make_ledger(),
        )
        self.assertIs(r_nonfork["checks"]["fork"], True)
        self.assertIs(r_nonfork["checks"]["pr_from_fork"], False)
        self.assertIs(r_nonfork["eligible"], False)

    def test_05_gate_3_activation_guards(self) -> None:
        # Real #258 comment: False for Luoxiaohai, True for TranDuy-eth.
        self.assertIs(vbc.comment_activates_user(REAL_258_HOLDOFF, OTHER_USER, SLOT), False)
        self.assertIs(vbc.comment_activates_user(REAL_258_HOLDOFF, USER, SLOT), True)

        # Real #252/#253/#254/#258 bold + comma activation format.
        bold_comma = f"**Activated, @{USER}** \u2014 you have the **0.25 SOL (or USDC equivalent)** slot on #{ISSUE}."
        self.assertIs(vbc.comment_activates_user(bold_comma, USER, SLOT), True)
        self.assertIs(vbc.comment_activates_user(bold_comma, OTHER_USER, SLOT), False)
        self.assertIs(
            vbc.comment_activates_user(
                f"Thanks @{OTHER_USER} \u2014 **Activated, @{USER}** for {SLOT}.",
                OTHER_USER,
                SLOT,
            ),
            False,
        )

        # Blockquoted spoof.
        self.assertIs(
            vbc.comment_activates_user(f"> Activated @{USER} for {SLOT}\nNot yet.", USER, SLOT),
            False,
        )

        # Fenced code block spoof.
        self.assertIs(
            vbc.comment_activates_user(
                f"Example:\n```\nActivated @{USER} for {SLOT}\n```\nPlease wait.",
                USER,
                SLOT,
            ),
            False,
        )

        # Different slot ID mentioned without target slot.
        self.assertIs(
            vbc.comment_activates_user(
                f"Activated @{USER} for crust-258-2.",
                USER,
                SLOT,
            ),
            False,
        )

        # Refusal directed at user.
        self.assertIs(
            vbc.comment_activates_user(
                f"@{USER} please hold off, not activated yet.",
                USER,
                SLOT,
            ),
            False,
        )

        # Non-maintainer / self-activation rejected.
        routes_self = base_routes()
        routes_self[f"https://api.github.com/repos/{REPO}/issues/{ISSUE}/comments?per_page=100"] = (
            FakeResponse(
                [make_comment(USER, f"Activated @{USER} for {SLOT}", association="NONE", comment_id=99)]
            )
        )
        opener, _ = build_opener(routes_self)
        report_self = vbc.verify_claim(
            client=vbc.GitHubClient(opener=opener),
            repo=REPO,
            pr=PR,
            issue=ISSUE,
            user=USER,
            slot_id=SLOT,
            ledger=make_ledger(),
        )
        self.assertIs(report_self["checks"]["fork"], True)
        self.assertIs(report_self["checks"]["pr_from_fork"], True)
        self.assertIs(report_self["checks"]["activated"], False)
        self.assertIs(report_self["checks"]["signoff"], True)
        self.assertIs(report_self["eligible"], False)

        # Ledger slot mismatch (contributor mismatch).
        opener2, _ = build_opener(base_routes())
        report_ledger = vbc.verify_claim(
            client=vbc.GitHubClient(opener=opener2),
            repo=REPO,
            pr=PR,
            issue=ISSUE,
            user=USER,
            slot_id=SLOT,
            ledger=make_ledger(contributor=OTHER_USER),
        )
        self.assertIs(report_ledger["checks"]["activated"], False)
        self.assertIn(OTHER_USER, report_ledger["details"]["activated"])
        self.assertIs(report_ledger["eligible"], False)

        # Ledger slot issue mismatch.
        opener3, _ = build_opener(base_routes())
        report_issue_mismatch = vbc.verify_claim(
            client=vbc.GitHubClient(opener=opener3),
            repo=REPO,
            pr=PR,
            issue=ISSUE,
            user=USER,
            slot_id=SLOT,
            ledger=make_ledger(issue=253),
        )
        self.assertIs(report_issue_mismatch["checks"]["activated"], False)
        self.assertIs(report_issue_mismatch["eligible"], False)

    def test_06_gate_4_paginated_unsigned_commit_and_zero_commits(self) -> None:
        sha1, sha2, sha3 = "1" * 40, "2" * 40, "3" * 40
        p1 = f"https://api.github.com/repos/{REPO}/pulls/{PR}/commits?per_page=100"
        p2 = f"https://api.github.com/repos/{REPO}/pulls/{PR}/commits?per_page=100&page=2"
        routes = base_routes()
        routes[p1] = FakeResponse(
            [
                make_commit(sha1, f"feat: part 1\n\n{SIGNOFF_LINE}"),
                make_commit(sha2, f"feat: part 2\r\n\r\n{SIGNOFF_LINE}\r\n"),
            ],
            headers={"Link": f'<{p2}>; rel="next"'},
        )
        routes[p2] = FakeResponse([make_commit(sha3, "chore: forgot trailer")])
        opener, _ = build_opener(routes)
        report = vbc.verify_claim(
            client=vbc.GitHubClient(opener=opener),
            repo=REPO,
            pr=PR,
            issue=ISSUE,
            user=USER,
            slot_id=SLOT,
            ledger=make_ledger(),
        )
        self.assertIs(report["checks"]["fork"], True)
        self.assertIs(report["checks"]["pr_from_fork"], True)
        self.assertIs(report["checks"]["activated"], True)
        self.assertIs(report["checks"]["signoff"], False)
        self.assertEqual(report["commit_count"], 3)
        self.assertEqual(report["unsigned_commits"], [sha3])
        self.assertIs(report["eligible"], False)

        # 0-commit PR fails closed.
        routes_zero = base_routes()
        routes_zero[p1] = FakeResponse([])
        opener2, _ = build_opener(routes_zero)
        report_zero = vbc.verify_claim(
            client=vbc.GitHubClient(opener=opener2),
            repo=REPO,
            pr=PR,
            issue=ISSUE,
            user=USER,
            slot_id=SLOT,
            ledger=make_ledger(),
        )
        self.assertIs(report_zero["checks"]["signoff"], False)
        self.assertEqual(report_zero["commit_count"], 0)
        self.assertIs(report_zero["eligible"], False)

    def test_07_fail_closed_errors_and_cli_strict_exit_1(self) -> None:
        scenarios = [
            (
                "403_ratelimit",
                make_http_error(
                    "https://api.github.com/x",
                    403,
                    "Forbidden",
                    {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1799999999"},
                ),
                "rate limit",
            ),
            (
                "429_retry_after",
                make_http_error(
                    "https://api.github.com/x",
                    429,
                    "Too Many Requests",
                    {"Retry-After": "60"},
                ),
                "retry-after=60s",
            ),
            (
                "502_bad_gateway",
                make_http_error("https://api.github.com/x", 502, "Bad Gateway"),
                "HTTP 502",
            ),
            (
                "url_error",
                urllib.error.URLError("connection reset"),
                "Network error",
            ),
            (
                "bad_json",
                FakeResponse("{not-valid-json"),
                "Invalid JSON",
            ),
        ]
        commits_url = f"https://api.github.com/repos/{REPO}/pulls/{PR}/commits?per_page=100"
        for name, failure, needle in scenarios:
            with self.subTest(scenario=name):
                routes = base_routes()
                routes[commits_url] = failure
                opener, _ = build_opener(routes)
                report = vbc.verify_claim(
                    client=vbc.GitHubClient(opener=opener),
                    repo=REPO,
                    pr=PR,
                    issue=ISSUE,
                    user=USER,
                    slot_id=SLOT,
                    ledger=make_ledger(),
                )
                self.assertIs(report["eligible"], False)
                self.assertIs(report["checks"]["signoff"], False)
                self.assertTrue(any(needle in err for err in report["errors"]), report["errors"])

        # max_pages overflow fails closed.
        loop_url = f"https://api.github.com/repos/{REPO}/issues/{ISSUE}/comments?per_page=100"
        routes_loop = base_routes()
        routes_loop[loop_url] = lambda req: FakeResponse(
            [make_comment("Solizardking", REAL_258_HOLDOFF, association="OWNER")],
            headers={"Link": f'<{loop_url}&page=2>; rel="next"'},
        )
        routes_loop[f"{loop_url}&page=2"] = lambda req: FakeResponse(
            [],
            headers={"Link": f'<{loop_url}&page=2>; rel="next"'},
        )
        opener_loop, _ = build_opener(routes_loop)
        report_loop = vbc.verify_claim(
            client=vbc.GitHubClient(opener=opener_loop, max_pages=2),
            repo=REPO,
            pr=PR,
            issue=ISSUE,
            user=USER,
            slot_id=SLOT,
            ledger=make_ledger(),
        )
        self.assertIs(report_loop["eligible"], False)
        self.assertIs(report_loop["checks"]["activated"], False)
        self.assertTrue(any("max_pages=2" in err for err in report_loop["errors"]))

        # CLI --strict exits 1 when ineligible.
        with tempfile.TemporaryDirectory() as tmp:
            out_json = Path(tmp) / "out.json"
            routes_fail = base_routes()
            routes_fail[commits_url] = FakeResponse([])
            opener_fail, _ = build_opener(routes_fail)
            with mock.patch.object(vbc.urllib.request, "urlopen", side_effect=opener_fail):
                rc = vbc.main(
                    [
                        "--repo", REPO,
                        "--issue", str(ISSUE),
                        "--pr", str(PR),
                        "--user", USER,
                        "--slot", SLOT,
                        "--no-ledger",
                        "--out", str(out_json),
                        "--strict",
                    ]
                )
            self.assertEqual(rc, 1)
            saved = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertIs(saved["eligible"], False)

        # CLI invalid args exits 2.
        proc = subprocess.run(
            [sys.executable, str(Path(vbc.__file__)), "--repo", "bad repo!", "--pr", "1"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 2)

    def test_08_untrusted_comment_command_parsing(self) -> None:
        valid = vbc.parse_verify_claim_comment(
            "/verify-claim --issue 258 --pr 279 --slot crust-258-1"
        )
        self.assertEqual(
            valid,
            {"issue": "258", "pr": "279", "slot": "crust-258-1"},
        )

        # Reject shell metacharacters and disallowed flags.
        bad_bodies = [
            "/verify-claim --pr 279 --user $(id)",
            "/verify-claim --pr 279 --slot `whoami`",
            "/verify-claim --pr 279; rm -rf /",
            "/verify-claim --pr 279 | cat /etc/passwd",
            "/verify-claim --pr 279 --out /tmp/pwn",
            "/verify-claim --pr abc",
            "just chatting without command",
        ]
        for body in bad_bodies:
            with self.subTest(body=body):
                with self.assertRaises(ValueError):
                    vbc.parse_verify_claim_comment(body)

        # Env resolver works with valid issue_comment payload.
        resolved = vbc.resolve_inputs_from_comment_env(
            {
                "CLAIM_EVENT_NAME": "issue_comment",
                "CLAIM_REPO": REPO,
                "CLAIM_ISSUE": "258",
                "CLAIM_IS_PR": "false",
                "CLAIM_COMMENT_BODY": "/verify-claim --issue 258 --pr 279 --slot crust-258-1",
            }
        )
        self.assertEqual(resolved["repo"], REPO)
        self.assertEqual(resolved["issue"], 258)
        self.assertEqual(resolved["pr"], 279)
        self.assertEqual(resolved["slot_id"], "crust-258-1")
        self.assertIsNone(resolved["user"])

    def test_09_allowlisted_maintainer_login_activates_regardless_of_association(self) -> None:
        # An activation posted by the allowlisted maintainer login 8bitsats
        # counts even when its author_association carries no privilege.
        routes = base_routes()
        routes[f"https://api.github.com/repos/{REPO}/issues/{ISSUE}/comments?per_page=100"] = (
            FakeResponse(
                [
                    make_comment(
                        "8bitsats",
                        f"@{USER} \u2014 you're activated for **{SLOT}**.",
                        association="NONE",
                        comment_id=100,
                    )
                ]
            )
        )
        opener, _ = build_opener(routes)
        report = vbc.verify_claim(
            client=vbc.GitHubClient(opener=opener),
            repo=REPO,
            pr=PR,
            issue=ISSUE,
            user=USER,
            slot_id=SLOT,
            ledger=make_ledger(),
        )
        self.assertIs(report["checks"]["fork"], True)
        self.assertIs(report["checks"]["pr_from_fork"], True)
        self.assertIs(report["checks"]["activated"], True)
        self.assertIs(report["checks"]["signoff"], True)
        self.assertIs(report["eligible"], True)
        self.assertIn("8bitsats", report["details"]["activated"])


if __name__ == "__main__":
    unittest.main()
