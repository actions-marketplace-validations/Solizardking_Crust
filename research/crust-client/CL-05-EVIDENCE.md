# CL-05 clean-checkout onboarding evidence

## Scope and provenance

- Bounty: CL-05, Crust Client onboarding and developer experience.
- Original activated revision: `0da10870f7006baf75f5c2c35e82e911b9ebaa64`.
- Current-main rerun revision: `9762865ab25727ce53bec62769f642ddc1e3ad1a`.
- Reproduction date: 2026-12-26 SAST.
- Data: local checked-in synthetic piggy-bank fixture only.
- Excluded: live networks, peer messaging, wallets, credentials, signing, voting,
  deployment, exploitation, and real funds.
- License: this documentation contribution is submitted under the repository's
  Apache-2.0 documentation terms and Developer Certificate of Origin.
- AI assistance: an AI coding/writing agent helped inspect the public repository,
  run the commands, preserve evidence, and draft this documentation. Every factual
  result below comes from recorded local executions or the maintainer's public review;
  no result was invented.

## Platform and dependency matrix

| Item | Original checkouts 1 and 2 | Current-main checkout 3 | Status |
|---|---|---|---|
| OS | macOS 26.5.2 / Darwin 25.5.0 | same | reproduced |
| Architecture | Apple arm64 | same | reproduced |
| Python | CPython 3.11.15 | same | reproduced |
| `jsonalias` | 0.1.1, hash-pinned lock | same | installed |
| `solders` | 0.29.0, hash-pinned lock | same | installed |
| `typing-extensions` | 4.16.0, hash-pinned lock | same | installed |
| `z3-solver` | 5.5.0.0, hash-pinned lock | same | installed |
| Linux x86-64 | independently replayed by maintainer | not run locally | maintainer-confirmed |
| Windows | not run | not run | untested |
| macOS x86_64 | not run | not run | untested |

## Current-main clean checkout rerun

A new branch and worktree were created directly from upstream `main` after the
foundation work in #556 merged. The onboarding edits were reapplied to the current
README without removing its research scope, limitations, roadmap, or Lean-reference
link.

```console
$ git rev-parse HEAD
9762865ab25727ce53bec62769f642ddc1e3ad1a

$ /opt/homebrew/bin/python3.11 --version
Python 3.11.15

$ uv venv --python /opt/homebrew/bin/python3.11 .venv
Using CPython 3.11.15 interpreter at: /opt/homebrew/opt/python@3.11/bin/python3.11
Creating virtual environment at: .venv
Activate with: source .venv/bin/activate

$ uv pip install --python .venv/bin/python --require-hashes -r native/requirements-install.lock
Resolved 4 packages in 413ms
Installed 4 packages in 14ms
 + jsonalias==0.1.1
 + solders==0.29.0
 + typing-extensions==4.16.0
 + z3-solver==5.5.0.0
```

Setup timings: virtual environment 0.11 seconds; cached dependency install 0.54
seconds. Package-cache time is not part of the tutorial command timing.

### Replay

```console
$ export PATH="$PWD/.venv/bin:$PATH"
$ ./crust python research/crust-client/client.py replay
{
  "elf_bytes": 840,
  "elf_sha256": "8bd723dd56f475d969f7451ec06b06fdb3d383eddee01b564823468ef936e705",
  "final_account": {"cap": 100, "saved": 100},
  "proof_status": "proved",
  "reference_agreement": 6,
  "rules_proved": 2,
  "schema": "crust-client/local-replay/v1",
  "scope": "fixed synthetic accounting fixture",
  "source_sha256": "e7d2d2b437a1d190371c30fa5f2c1dfb8e0480ee43f9fb880da5375ab27b4c59"
}
```

The display above abbreviates the six transition objects; the command printed the
complete checked-in receipt structure. Replay returned exit 0 in 3.118557 seconds.
SHA-256 of the exact complete stdout bytes:
`9877a457256d792d1dc13e70507d5f785139e7aabac6d6c72bb3d63fd34008f4`.
This is byte-identical to both original clean-checkout runs.

### Receipt check and tests

```console
$ ./crust python research/crust-client/client.py check
PASS: the fixed local replay matches the receipt

$ ./crust python research/crust-client/test_client.py
....
----------------------------------------------------------------------
Ran 4 tests in 0.708s

OK

$ ./crust python research/crust-client/test_transcripts.py
....
----------------------------------------------------------------------
Ran 4 tests in 0.321s

OK
```

All commands returned exit 0. Measured wall times were 0.193168 seconds for the
receipt check, 0.796970 seconds for the client suite, and 0.407191 seconds for the
transcript suite. All four documented commands took 4.515886 seconds together.

## Original activated-revision evidence

Two separate clean worktrees pinned to
`0da10870f7006baf75f5c2c35e82e911b9ebaa64` each used a newly created `.venv` and
the same hash-pinned four-package lock file. Both returned exit 0 for replay, receipt
check, 4/4 client tests, and 4/4 transcript tests. Both remained clean after execution.

| Measurement | Checkout 1 | Checkout 2 |
|---|---:|---:|
| Replay | 3.367 s | 1.851 s |
| Receipt check | 0.194 s | 0.193 s |
| Client tests | 0.822 s | 0.804 s |
| Transcript tests | 0.402 s | 0.403 s |
| Three user-facing commands (`replay`, `check`, client tests) | 4.384 s | 2.848 s |
| Replay stdout SHA-256 | `9877a457256d792d1dc13e70507d5f785139e7aabac6d6c72bb3d63fd34008f4` | same |

The first uncached dependency download took 15.707 seconds; network-dependent setup
was reported separately from the tutorial command time.

## Independent maintainer replay

In the public review on PR #661, the maintainer reported an independent replay on
Linux x86-64 against the foundation plus tutorial, using hash-pinned dependencies in
a credential-free, network-isolated environment. The maintainer reproduced the exact
replay stdout SHA-256 above; the receipt check and both 4/4 test suites passed.

## Observed friction and proposed improvements

| Observation | User cost | Proposed improvement |
|---|---|---|
| The original replay section assumed an existing environment and did not show a clean install. | A new contributor must infer Python compatibility, environment creation, and the hash-pinned install command. | Document the clean install; later add `crust client doctor` with exact remediation. |
| The executable examples used `crust`, but a fresh checkout does not install a global command. | A newcomer may receive `command not found` despite having a valid checkout. | Use `./crust` in checkout documentation; later add a supported install/alias path. |
| The first command exposes an internal Python script path. | It leaks implementation structure and is harder to remember. | Add `crust client replay` and `crust client check` aliases. |
| The receipt fields were not explained next to the replay steps. | A successful run is visible, but its exact claim boundary is easy to overstate. | Add a receipt field guide and later a `receipt explain` command. |
| A mismatch reports only `receipt differs from a fresh local replay`. | The failure is safe but does not identify the first divergent field. | Print the first differing JSON path and values while retaining exit 1. |

## Limits

This reproduction establishes deterministic local behavior for the pinned fixture
across three clean macOS arm64 worktrees and records the maintainer's independent
Linux x86-64 replay. It does not establish portability to other untested platforms,
validator correctness, network compatibility, ledger replay, consensus safety,
formal verification of the Python/SDK runtime, or production readiness.
