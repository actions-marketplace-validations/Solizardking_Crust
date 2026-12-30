# CV-GP-05 — Agave reference-version release-note crosswalk

**Slot:** [CV-GP-05 / issue #1125](https://github.com/Solizardking/Crust/issues/1125),
0.25 SOL equivalent, deadline 6 January 2027. **Activation:** ledger PR #1188
merged at `5a90d3a2ef8de8114c52ff8b432953680f492bb6`, which is also the review
base for every citation below. Sole active slot for @creasylol; work started
only after that merge. Documentary and offline only: no source-code security
audit, no consensus work, no runtime testing, no live transactions,
deployments, signing, funds, or market execution.

**Question:** which Crust documentation statements that rest on a pinned Agave
reference version need an explicit version qualifier, judged only from the
public release notes (and the tagged `CHANGELOG.md` each note points at) of
the pinned versions?

**Answer in one line:** of 20 statements crosswalked, 11 need a qualifier, 2
are unclear from release notes alone, 5 are already correctly qualified, and 2
are stable negative controls that must not be flagged. The full machine-readable
crosswalk, with exact recommended wording per statement, is
[`crosswalk.json`](crosswalk.json).

## Inventory: every pinned Agave version cited in the repo

Method (recomputed by the checker, not hand-counted): one citation is one
(version, file, line) matched by the regex set in `check_crosswalk.py` over the
checkout at the review base, excluding `.git`, the bounty-administration files
(`BOUNTIES.md`, `bounties/ledger.json`, `bounty-site/data/ledger.json`),
`Cargo.lock` files (summarised separately below), and this package.
`scripts/fetch_solana.py:11` is counted once as the 4.3.2 fetcher pin.

| Version | Citations | Role in Crust |
|---|---:|---|
| 2.2.14 | 2 | Historical tarball trust statement; E2B template install |
| 3.1.8 | 13 | Compute-budget / syscall constants in crypto-notes |
| 4.3.1 | 2 | Benchmark receipt CLI build string — **no public tag or release exists** |
| 4.3.2 | 15 | Default validator/replay lane, receipts, workflows, fetcher |
| 4.4.2 | 13 | Toolchain pin: build receipt, launchpad, pq-verifier, reruns |
| 4.5.2 | 12 | **CV-15/CV-16 receipt pin** (via `research/cv-evid-01/`), compatibility lane, observer |
| 5.0.0-alpha.2 | 2 | Observed on EdgeNet; pre-release, not a Crust pin |
| **Total** | **59 citations, 41 files, 7 versions** | |

Separately: 8 of the repo's 30 `Cargo.lock` files each lock 23 `solana-*` /
`agave-*` crates at 4.3.2 (184 entries), corroborating the 4.3.2 pin; the
`enum-ordinalize 4.4.2` lock entries are not Agave and are excluded.
Unversioned or future pins also exist and are recorded in `crosswalk.json`:
Agave commit `f38fae58…` with no version stated (CL-04 reference), a moving
`blob/master` link, draft PR anza-xyz/agave#17382, and a roadmapped "Agave
v5.0" with no stable release at check time.

The CV receipts themselves (CV-15/CV-16) pin exactly one Agave version:
**4.5.2**, cited in the merged `research/cv-evid-01/` review
(`README.md:31`, `README.md:39`, `EVIDENCE-MATRIX.md:17/24/45`) of the
still-unmerged PR heads #1095/#1098/#1100. Every other version above is a
documentation/toolchain/receipt pin elsewhere in the repo; they are included
because documentation statements rest on them and a qualifier judgement needs
the whole set, but they are not CV-receipt pins and are not presented as such.

## Pinned public sources

Tag commits and dates were read from the official `anza-xyz/agave` tags on
2026-12-29; dates are tag-commit dates, not release publish dates (the fetched
pages did not state publish dates). Changelog SHA-256 hashes the fetched
`CHANGELOG.md` bytes at each tag; the third-party text is summarised and
linked, not copied into this package.

| Tag | Tag commit | Tag-commit date | Release | Note bullets | CHANGELOG.md SHA-256 (bytes) |
|---|---|---|---|---:|---|
| v2.2.14 | `e2b577603e06fed3eaba420d6c0261ee7ff11c65` | 2025-05-09 | [release](https://github.com/anza-xyz/agave/releases/tag/v2.2.14) | 7 | `330e40be…` (12,131) |
| v3.1.8 | `2717084afeeb7baad4342468c27f528ef617a3cf` | 2026-01-26 | [release](https://github.com/anza-xyz/agave/releases/tag/v3.1.8) | 3 | `9557f172…` (20,099) |
| v4.3.1 | — none — | — | no tag/release (404; `git ls-remote` empty) | — | — |
| v4.3.2 | `a203300045b405f86c9c84308b2eae76af69ac3b` | 2026-10-16 | [release](https://github.com/anza-xyz/agave/releases/tag/v4.3.2) | 23 | `e3be71bb…` (34,773) |
| v4.4.2 | `1def29ed73e3b6ab84dae0a0df02658b412ae67a` | 2026-11-27 | [release](https://github.com/anza-xyz/agave/releases/tag/v4.4.2) | 8 | `1e47213a…` (36,455) |
| v4.5.2 | `cc3309b573fc46ea7e5beece3bcfb2b455cf3599` | 2026-12-22 | [release](https://github.com/anza-xyz/agave/releases/tag/v4.5.2) | 4 | `c90a7517…` (43,820) |
| v5.0.0-alpha.2 | `5426d0eec802b30661120a70fe3d48c7e0518434` | 2026-12-07 | [pre-release](https://github.com/anza-xyz/agave/releases/tag/v5.0.0-alpha.2) | not counted | `b9b8661b…` (48,253) |

Full hashes, statuses and one-paragraph note summaries are in
`crosswalk.json` (`sources`).

## Crosswalk findings

Classifications are kept separate: **needs-qualifier** (release notes show a
change, or the statement is unversioned where defaults differ),
**unclear** (notes are silent or no note exists — silence is never treated as
stability), **already-qualified** (correct as written; keep the version
attached), **stable-negative-control** (true as written; flagging it would be
a false positive). Exact Crust file:line citations, evidence and recommended
wording for each row are in `crosswalk.json` (`statements` Q01–Q20); the
checker verifies every cited line still contains its needle.

| ID | Class | Statement (short) | Why, from the notes |
|---|---|---|---|
| Q01 | needs-qualifier | CU/syscall constants labelled "live", sourced v3.1.8 (`conventions.md:32-37`) | v3.1.8 note and 4.3/4.4/4.5 changelogs are silent on these constants |
| Q02 | needs-qualifier | sBPF limits "are hard", v3.1.8 (`04-program-verifiers.md:3,27`) | Same silence; present-tense generalisation unsupported |
| Q03 | already-qualified | CV-15/CV-16 pin Agave 4.5.2 | v4.5.2 changes do not retroactively alter a named-version receipt |
| Q04 | needs-qualifier | Default 4.3.2 test-validator + simulate-only lane (`native/AGAVE.md:3,7`) | 4.5.0: test validator starts Alpenglow by default, TowerBFT impossible; simulate error messages changed |
| Q05 | already-qualified | Lifecycle harness vs 4.3.2 (`CTC1-LIFECYCLE.md:136`) | Version already named |
| Q06 | needs-qualifier | Exact error codes on 4.3.2 (`agent-permit.md:50`) | 4.5.0 changed error message text, codes unchanged — say which is exact |
| Q07 | needs-qualifier | 2.2.14 tarball trusted / installed (`audit-guide.md:47`, E2B template) | May-2025 Testnet/Devnet release; historical, not the current lanes |
| Q08 | needs-qualifier | CI downloads v4.4.2 then `cargo build-sbf` (`build-receipt.md:38,42`) | 4.5.0 unbundles cargo-build-sbf; example breaks silently on bump |
| Q09 | already-qualified | solana-cli 4.4.2 + cargo-build-sbf 4.5.0 pinned separately | Already the correct post-unbundling pattern |
| Q10 | unclear | Benchmark receipt solana-cli 4.3.1 `src:487f1df2` | No public v4.3.1 tag/release; bump sits inside v4.3.2 notes |
| Q11 | already-qualified | 4.5.2 lane summary (`AGAVE-4.5.2.md:3`) | Matches the 4-bullet note; tighten "scheduler recovery" to the note's wording |
| Q12 | needs-qualifier | 87 empty blocks on local 4.5.2 node (`observer/README.md:63`) | 4.5.x genesis default differs from 4.3.2; keep version attached |
| Q13 | needs-qualifier | EdgeNet result on 5.0.0-alpha.2 | Pre-release, testing only; removes RPC/CLI surface vs stable pins |
| Q14 | needs-qualifier | Scheme "ships in Agave v5.0" (`03-transaction-signatures.md:22`) | Only 5.0.0-alpha.2 exists; roadmap, not shipped |
| Q15 | unclear | CL-04 reference copied from commit `f38fae58`, no version | Cannot place on release timeline; v4.5.2 inflation-feature removal relationship unstated |
| Q16 | needs-qualifier | Unversioned "local Agave validator" statements (4 docs) | Defaults and error text differ across pins; not reproducible as written |
| Q17 | already-qualified | sBPF v3, CLIs before 4.x refuse (`fetch_solana.py:11`) | Carries its own boundary; notes do not independently prove it |
| Q18 | stable-negative-control | solana-sbpf 0.27.0 is a separate pin from Agave 4.5.2 | No note renumbers it; do not conflate, do not flag |
| Q19 | stable-negative-control | Account-ownership blob link pinned at v4.4.2 | Already revision-pinned; v4.4.2 note announces no change there |
| Q20 | needs-qualifier | Rerun pins cargo-build-sbf 4.5.0 + Agave v4.4.2 (`RERUN-02.md:14`) | Pins must travel together; 4.5.0+ installs cargo-build-sbf separately |

The three changes that do most of the work: **4.5.0 unbundles
cargo-build-sbf** (Q08/Q09/Q20), **4.5.0 makes the test validator
Alpenglow-by-default and changes simulate/send error messages** (Q04/Q06/Q12/Q16),
and **4.5.0 deprecates / 5.0 removes the rpc_accounts_scan methods and
/v0/circulating-supply** (Q13; 4.4.2 already gates the latter behind
`--full-rpc-api`). Everything resting on v3.1.8 constants (Q01/Q02) is a
silence problem, not a demonstrated change, and is labelled as such.

## Reproduce (offline, Python 3 stdlib only)

```sh
cd research/cvgp05-agave-release-note-crosswalk
python3 -m unittest test_crosswalk -v
python3 check_crosswalk.py
sha256sum -c SHA256SUMS
```

The checker recomputes the 59-citation inventory from the checkout and fails
loudly on drift from the review base, on any statement citation whose line no
longer contains its needle, on missing qualifier wording, and on count
mismatches. Tests include negative controls: tampered needle, blank qualifier,
dropped citation, an invented v4.3.1 release, and an unknown classification
each fail for the named reason.

## Limitations

- Release notes and tagged changelogs only. Silence is recorded as unclear,
  never as proof a behaviour is stable across versions.
- No Agave binary was run and no source code was audited; nothing here is a
  runtime, consensus, or security claim.
- CV-15/CV-16 receipt files live on unmerged PR heads; they are cited through
  the merged `research/cv-evid-01/` review exactly as it pins them.
- Tag-commit dates are recorded instead of release publish dates, which the
  fetched pages did not state. The v5.0.0-alpha.2 note bullet count was not
  machine-counted and is recorded as null rather than estimated.
- Changelog hashes prove which bytes were summarised, not that the summaries
  are complete; the linked notes are the authority.
- Inventory completeness is bounded by the documented regex set and
  exclusions; a version cited in a form the regexes do not match would be
  missed, which is why the method is stated exactly and recomputed by code.

## Independent review

A reviewer with only this package and the public links can check, in order:
(1) run the three reproduce commands and confirm the OK line and 9/9 tests;
(2) open each release URL in the source table and confirm tag, status and
bullet count, and confirm v4.3.1 returns no release; (3) spot-check any
statement row by opening its Crust file:line and its release-note evidence;
(4) confirm the two negative controls (Q18/Q19) are not flagged and the two
unclear rows (Q10/Q15) claim no stability; (5) confirm no statement in this
package asserts runtime or consensus behaviour. Disagreement on a
classification is welcome as a comment naming the row ID and the note text
relied on.

## Disclosures

AI assistance (Muse agent) was used for research, implementation and drafting
under the account holder's direction. No third-party code or assets are
included; Agave release-note content is summarised in original wording with
links, and hashes identify the summarised bytes. DCO `Signed-off-by` is on
the delivery commit. Claims only via https://crust.trade/claim under existing
terms; reward unpaid and not escrowed; no DMs.
