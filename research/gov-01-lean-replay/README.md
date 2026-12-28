# GOV-01 — Independent Lean replay of the Percolator governance advisory model

Evidence report for [Crust issue #822](https://github.com/Solizardking/Crust/issues/822)
(GOV-01, activated for @GalleylaCryptoCurrancy on 2026-12-27, 0.25 SOL slot,
deadline 2027-01-06). Research only: fictional ballots, local offline replay,
documentation review. No live protocol inspection, no real accounts, no keys,
signatures, transactions, or authority changes.

## Problem

The isolated fictional advisory model in
[percolator-crust PR #41](https://github.com/Solizardking/percolator-crust/pull/41)
claims six named theorem statements and 162 fictional fixture outcomes, but
until now those claims rested on the maintainer's own run. A second, fresh,
offline replay from the exact pin — plus a boundary review of whether the
README separates community recommendations from human-managed Squads multisig
approvals — is the missing independent evidence.

## Solution

`replay.py` in this directory re-runs everything from a clean copy of the
pinned sources, twice, and records machine-readable verdicts in
`results.json` with complete logs in `logs/`:

```sh
git clone https://github.com/Solizardking/percolator-crust
git -C percolator-crust checkout b52ebca693586ebba8f1c7ddb6f96cde0b59176f
python3 replay.py --source-dir ./percolator-crust   # exit 0 iff all checks pass
```

## Pins

| Item | Value |
|---|---|
| Source repo / PR | `Solizardking/percolator-crust` PR #41 |
| Pinned commit | `b52ebca693586ebba8f1c7ddb6f96cde0b59176f` |
| `Governance.lean` SHA-256 | `35a0458538a1c00762b6b141ce6e737b3bf3de92da8f49ac9487da9ccd50c764` |
| `Review.lean` SHA-256 | `5d6650ee97a2a3e54375901dd6d15fe7fd4d38e0ffa8257715c2c10548628f6a` |
| Lean | 4.36.0, commit `611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9` (x86_64-unknown-linux-gnu, Release) |

Both source hashes match the values recorded in the pinned README/REPLAY.md
exactly, and the Lean commit matches the one the README names. No differences
found in pins, hashes, or tool version.

## Results (measured, two clean runs, byte-identical logs)

All 16 checks in `results.json` pass; `replay.py` exits 0.

- `lean -o Governance.olean Governance.lean` — exit 0 (both runs).
- `LEAN_PATH=. lean -o Review.olean Review.lean` — exit 0 (both runs);
  `#eval` output `162`, `14`, `true` (162 fictional cases, 14
  ready-for-human-review, all agree with the pairwise-vote reference).
- `LEAN_PATH=. leanchecker Review` — **kernel check exit 0**, no output
  (both runs).
- No `sorry`, `admit`, `native_decide`, or `unsafe` in either pinned source.

### Six named theorems — statements confirmed, axioms as claimed

| Theorem | Statement (short) | Axioms observed | Matches claim |
|---|---|---|---|
| `yesCount_bounded` | `yesCount b ≤ 3` | none | yes |
| `ready_requires_endorsement` | ready ⇒ endorsed | `propext` | yes |
| `ready_requires_review_window` | ready ⇒ `reviewAfter ≤ now` | `propext` | yes |
| `withdrawn_not_ready` | withdrawn ⇒ not ready | `propext` | yes |
| `single_yes_not_endorsed` | `yesCount ≤ 1` ⇒ not endorsed | `propext`, `Quot.sound` | yes |
| `ready_iff_display` | display status ready ⇔ `reviewReady` | `propext`, `Quot.sound` | yes |

The first five are the Governance.lean theorems (plus six passing examples);
the sixth, `ready_iff_display`, is the universal display-status equivalence in
Review.lean. No `Classical.choice` or `sorryAx` anywhere.

### 162 fictional fixtures — confirmed three ways

1. Lean `#eval`: `cases.length = 162`, ready count `14`, `allAgree = true`,
   and both facts are also proved by `decide` examples inside Review.lean, so
   they are kernel-checked, not just evaluated.
2. Independent Python truth table in `replay.py` (own enumeration of
   3³ ballots × withdrawn × `now ∈ {9,10,11}`): 162 cases, 14 ready, all
   agree with both the sum-based `reviewReady` and the pairwise oracle.
   Status distribution: withdrawn 81, pendingEndorsement 60,
   pendingReviewWindow 7, readyForHumanReview 14.
3. Negative controls (tamper must fail, and does): endorsement threshold
   `2 → 3` makes Lean exit 1; flipping one example's expected result makes
   Lean exit 1. Logs in `logs/negative-*.log`.

## Boundary review: community recommendation vs Squads approval

The pinned README separates the two layers clearly and repeatedly:

- "Community proposals are non-binding recommendations… A community vote is
  never sufficient authority for a real treasury operation."
- "Squads remains the proposed independently operated human-controlled
  multisig layer… The illustrative 2-of-3 threshold applies only to this toy
  model. Actual membership, threshold and permissions are not established or
  changed by the model."
- The code itself returns only a `Bool`/`ReviewStatus` display value — no
  transaction, instruction, account, or signer type exists in either file,
  and comments state `endorsed` "is not a Squads authorization check".

Against official Squads documentation, that separation is accurate: in
Squads, actions execute only after a proposal collects approvals meeting the
Squad's configured M-of-N threshold from members with Voter permission, with
separate Proposer/Voter/Executor roles and optional time locks between
approval and execution — all enforced onchain by the Squads program, not by
any advisory vote
([How Squads works](https://new-docs.squads.so/getting-started/how-squads-works),
official docs, updated 2026-11-02). Nothing in the model can create, approve,
or execute such a proposal.

One documentation defect found: the README's Squads citation,
`https://docs.squads.so/main/additional-resources/advanced-security-best-practices`,
now returns **301 → https://docs.squads.xyz/** (the docs home page), so the
specific best-practices page it cites is no longer reachable at that URL
(checked 2026-12-27). The claim it supports (approval thresholds, delayed
execution, separate approval/execution stages) is still correct per the
current official "How Squads works" page above; only the link target is
stale. Suggested fix for the model README: cite
`https://new-docs.squads.so/getting-started/how-squads-works` instead.

Minor wording note: "two-seat endorsement" and the toy 2-of-3 threshold sit
close to Squads vocabulary. The README already disclaims the equivalence
three times, so a careful reader will not conflate them; keeping the
"illustrative/toy model" qualifier next to every threshold mention (as it
does now) is the right guard.

## Limitations

- This replay verifies the abstract Lean model at the pin only. It is not
  evidence about any deployed program, wallet, voting escrow, or Squads
  account, and no live system was inspected.
- Fixture coverage is exhaustive for the toy domain (all 162 combinations of
  the model's own inputs) but the domain itself is fictional: three fixed
  seats, `Nat` timestamps, no identity, delegation, quorum-by-weight, or
  proposal payload.
- `decide`-proved fixture facts and `leanchecker` give kernel-level assurance
  for the statements as written; they do not show the statements capture any
  real governance policy. That remains the "next review gates" work in the
  model README.
- Squads documentation was reviewed as published on 2026-12-27; docs can
  move again (as the stale citation shows).

## Licensing and disclosure

- Pinned source repo `percolator-crust` is Apache-2.0; this report quotes
  hashes and short statement summaries only and adds no copied source.
- This evidence package (`replay.py`, `results.json`, `logs/`, this README)
  is contributed under the Crust repository's existing terms, with a DCO
  `Signed-off-by` line on the commit.
- **AI-assistance disclosure:** AI assistance was used to run the replay,
  write `replay.py`, and draft this report; every command was executed and
  every hash, exit code, and log above was observed from that run before
  submission. Acceptance and payment are not automatic; payout is via the
  universal claims portal only.
