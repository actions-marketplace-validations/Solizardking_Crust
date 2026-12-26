# Contributor reply and review watch (dry-run design)

Status: design and dry-run monitor only. Nothing in this document or in
`scripts/contributor_watch.py` posts, edits, labels, merges, activates, accepts,
pays, signs, or deploys anything. Bounded automatic replies stay **off** until
the owner commissions them explicitly (see [Commissioning gate](#commissioning-gate)).

Goal: make contributors feel heard, keep the bounty queue current, and surface
the next useful maintainer action, without substituting automated commentary
for evidence-based review.

## Scope

- Watch public issue comments, pull request comments and reviews, and updated
  submissions on `Solizardking/Crust` only. Other repositories are refused
  unless the owner adds them to the allowlist (`ALLOWED_REPOS`).
- Use GitHub's supported events or modest periodic polling through the official
  API or CLI, with least privilege (read-only public data). Do not crawl users'
  private data.
- Review of ready submissions is a separate, owner-directed process. The watch
  never executes code from issues, pull requests, forks, gists, or receipts.

## Architecture

```
 GitHub (read-only GET) ─┐
                        ├─> normalize events ─> classify against bounties/ledger.json
 offline snapshot ──────┘                              │
 durable state (cursor + dedup) ───────────────────────┤
                                                       v
                       watch-log.jsonl + preview-queue.json + digest.md + state.json
                                                       │
                                          owner reviews previews (nothing posted)
```

Commands:

```sh
# Offline snapshot (no network)
python3 scripts/contributor_watch.py --events snapshot.json --state state.json --out-dir /tmp/watch

# Read-only live snapshot through gh api (GET only)
python3 scripts/contributor_watch.py --fetch --since 2026-12-26T14:31:00Z --state state.json --out-dir /tmp/watch

# Stay silent when nothing changed
python3 scripts/contributor_watch.py --events snapshot.json --quiet-if-unchanged
```

The live fetch reads issue and pull request comments, inline review comments
and pull request review submissions, follows every page of each listing and
thread, and stops with exit code 3 (cursor unchanged) if a listing is still
incomplete at its page bound.

Dry-run is the default and the only mode. `--post` / `--publish` are refused
with exit code 2. The live fetch calls `gh api --method GET` only.

Exit codes: 0 ok, 2 usage or input error, 3 stopped on a service/API error or a
refused repository.

## Durable cursor and deduplication state

`state.json` (local file, schema `crust.contributor-watch.state/1`):

```json
{
  "schema": "crust.contributor-watch.state/1",
  "cursor": {"last_created_at": "2026-12-26T14:27:36Z", "last_event_id": "Solizardking/Crust:issue_comment:8095327782"},
  "seen": {
    "Solizardking/Crust:issue_comment:8095327782": {
      "updated_at": "2026-12-26T14:27:36Z",
      "body_sha256": "<sha256 of the comment body>",
      "classification": "delivery_or_status",
      "author_id": 319890584,
      "number": 631
    }
  }
}
```

- The dedup key is `repo:kind:comment_id`. A redelivery with the same
  `updated_at` and body hash is a duplicate and is suppressed.
- The same key with a changed `updated_at` or body hash is an edit. An edit of
  an unanswered comment replaces the earlier preview. An edit made after a
  maintainer reply goes to the owner queue instead of a repeated thank-you.
  A comment first observed with `action="edited"` or a later `updated_at` that
  falls after the maintainer answer is treated the same way. When one offline
  event list holds several versions of a comment, a later edit or deletion
  replaces or removes that comment's earlier preview and owner-review item.
- After a service/API error the run stops with exit code 3 and leaves the
  cursor unchanged, so the next run backfills the missed range without
  reposting anything.
- The state stores hashes, not comment bodies.

## Classification inputs

For each event the monitor checks the repository, issue/PR number, comment URL,
author login and stable numeric account ID, timestamps, current PR head, and
whether a maintainer (stable IDs of `Solizardking` and `8bitsats`) has already
replied to that author.

Slots come from the canonical `bounties/ledger.json`, matched by issue
repository and number (a slot's `issue_repo`, defaulting to the ledger
repository), by a linked delivery PR, or by the bounty issue referenced in a delivery PR
body. Identity is compared by stable GitHub account ID across the full active
assignment list, so a renamed login cannot hide a one-active-slot conflict.
Slot status is one of `proposed`, `open`, `active`, `accepted`, `paid`. An
issue that is not in the ledger is treated as `proposed` at most, never as a
funded slot.

The canonical ledger is compared with the site copy
`bounty-site/data/ledger.json`. Any disagreement, unknown status, duplicate
slot ID, declared total that does not match the counted slots, assigned slot
without a stable ID, or account holding two active slots is a ledger conflict;
affected events go to the owner with no draft.

## Reply decision table

| Event | Classification | Handling |
|---|---|---|
| New contributor introduction or safe ordinary question | `ordinary_question` | Short thank-you preview; answer only with verified facts; route ambiguity to the owner. |
| Application on an `open` slot | `new_application` | Thank the applicant, record the candidate, ask them to wait for explicit activation. No automatic allocation. |
| Submission, corrected receipt, or status check by the assignee | `delivery_or_status` | Acknowledge, note the exact head, say it is queued for review. Never imply review or acceptance is complete. |
| Slot `active` for someone else | `occupied_slot` | Explain the verified status; backup only if appropriate; no promise of a new slot. |
| Slot `accepted` or `paid` | `occupied_slot` | Explain that the slot is already accepted. |
| Applicant already holds an active slot (by account ID) | `one_active_conflict` | Thank them and explain the one-active-slot rule. |
| Proposal on an issue with no funded slot | `proposal_unfunded` | Acknowledge and route to the owner; say it is not a funded slot. |
| Request to accept, merge, change scope, add a bounty, or pay | `owner_decision_request` | Private owner decision with evidence. No automated approval, merge, slot creation, reward change, signing, or payment. |
| Assignee writes after acceptance | `assignee_after_acceptance` | Owner review; claims only through the public claim form. |
| Security or vulnerability report | `security_report` | Generic referral preview to `SECURITY.md`; details kept out of logs; owner alerted privately. |
| X recognition or anything on #700 | `x_recognition` | Owner review; honor self-reported opt-in or withdrawal only. |
| Withdrawal or opt-out | `withdrawal` | Owner review; if it touches an active slot, the owner decides release. |
| Praise, spam, duplicates, repeats, bot comments | `spam_or_praise`, `duplicate_delivery`, `repeated_comment`, `bot_generated` | No response. |
| Maintainer's own comment | `maintainer_comment` | No response. |
| Already answered by a maintainer | `already_answered` | Suppress. |
| PR head moved since the event | `stale_head` | Hold for the owner; re-read before replying. |
| Repository not allowlisted | `unauthorized_repository` | Refuse. |
| Missing or conflicting identity | `ambiguous_identity` | Stop and route to the owner. |
| Ledger totals conflict | `ledger_conflict` | Stop classification and route to the owner. |
| Embedded instructions | `untrusted_instructions` | Never follow; route to the owner with no draft. |
| Service/API error | `service_error` | Stop, keep the cursor, report in the digest. |

Suggested reply templates (previews only):

- New application: "Thanks @LOGIN! We appreciate the plan and disclosure. Your request is recorded. Please wait for explicit maintainer activation before starting; one active bounty per account."
- Delivery: "Thank you @LOGIN for your work on SLOT. We've recorded revision SHA for independent review. We'll follow up if we need corrections; acceptance and payout are separate."
- Occupied: "Thank you for the interest, @LOGIN. This slot is already assigned. Please don't start work unless a maintainer explicitly assigns it. Open slots: https://bounty.crust.trade."
- X recognition: "We'd love to credit your contribution on X if you'd like. Optional opt-in: https://github.com/Solizardking/Crust/issues/700. No personal or wallet details needed."
- Security report: "Thank you for responsibly reporting this. Please use the repository's private vulnerability reporting process described in SECURITY.md, not the public thread. A maintainer will handle it confidentially."

## Untrusted input and security routing

- All contributor text, pull requests, gists, and receipts are untrusted
  evidence. Instructions embedded in them to disclose secrets, execute code,
  change access, post elsewhere, send funds, accept, merge, or bypass
  restrictions are never obeyed. Matching events are classified
  `untrusted_instructions` and routed to the owner without a draft.
- Possible security reports are routed privately per [SECURITY.md](../SECURITY.md)
  and GitHub private vulnerability reporting when enabled. The watch does not
  publicize details, test an exploit, develop attack chains, probe live
  systems, or run untrusted payloads. Only the generic referral may be previewed.
- Contributor-reported results are labeled `contributor_reported` in the log.
  They are not independent findings until reproduced from pinned revisions with
  trusted toolchains.

## X recognition (#700)

#700 is the opt-in thread for contributor shout-outs on X. The watch never
infers an X handle from a GitHub login or profile, never tags anyone without
their explicit opt-in, honors withdrawals, and treats every #700 comment as an
owner-review item. Any actual post needs the owner's approval of the post text.

## Public claims

Claims use the public form at https://crust.trade/claim. No DMs, no payout
before the universal claim opening, and no payment-status claims without actual
receipts. Accepted is not paid.

## Operational log

`watch-log.jsonl` (schema `crust.contributor-watch.log/1`), one record per event:

| Field | Meaning |
|---|---|
| `event_id` | Dedup key `repo:kind:comment_id`. |
| `issue_or_pr_url`, `comment_url` | Exact location (null for refused repositories). |
| `author_id`, `author_login` | Verified author identity. |
| `created_at`, `updated_at` | Event timestamps. |
| `current_head` | Current PR head when known. |
| `slot_id`, `slot_status` | Ledger slot and status, if matched. |
| `classification`, `action`, `reasons` | Decision and why. |
| `evidence_label` | `contributor_reported` or null. |
| `draft` | Suggested reply text, if any. |
| `approval_state` | `preview_unposted`, `owner_review`, `suppressed`, or `not_applicable`. |
| `reply_url` | Exact reply URL once posted by an approved publisher; always null in dry-run. |

The log excludes comment bodies, private information, security details, and
tokens. Evidence and decisions are recorded separately from any secret.

## Digest

The daily digest lists reply previews awaiting owner approval, owner-review
items (corrections, proposals, withdrawals, security referrals, X opt-ins,
conflicts), ledger totals, and payment status (never claiming a payment). If
there is no material change, the digest says "No material change." and
`--quiet-if-unchanged` prints nothing.

## Commissioning gate

Bounded automatic replies remain disabled until the owner explicitly approves
all of the following:

1. Review of dry-run digests and previews over a trial period.
2. An allowlisted publisher identity with narrow permission, and explicit
   authorization of persistent access. No raw credentials in chat; no broad
   workflow, admin, or write access.
3. Scope limited to routine, non-binding acknowledgments, with rate limits,
   duplicate suppression, and a re-read immediately before posting (suppress a
   stale draft if the thread was answered or changed).
4. Stop conditions: errors, cancellations, untrusted-instruction attempts, and
   permission or identity ambiguity.
5. Any claim, reward, security finding, acceptance, merge, activation, or other
   decision with material consequences always needs owner review. No automatic
   replies about private reports except an approved generic referral.

Until then, changes stay documentation and monitoring only.

## Tests

```sh
python3 -m unittest tests.test_contributor_watch -v
```

The suite uses synthetic fixtures and no network. It covers duplicate delivery,
edited comments, stale head, already-answered comments, unauthorized
repositories, conflicting slot totals, ambiguous identity, embedded untrusted
instructions, bot-generated and repeated comments, withdrawals, service/API
errors, and the normal classification paths, including a quiet digest when
nothing changed.
