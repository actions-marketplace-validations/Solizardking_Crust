# Receipt — `results.json` field documentation

The harness writes one machine-readable receipt, `results.json`, next to
`replay.py`, plus human logs under `logs/`. The receipt is the object a
reviewer checks; the README is prose *about* it. Field names and structure
follow the GOV-01 receipt (`research/gov-01-lean-replay/results.json`, PR
#852) — keep them stable across instantiations so receipts stay comparable. Check names are standardized rather than literal copies of the GOV-01 names.
`results.template.json` in this directory is the fill-in skeleton.

## Top-level fields

| Field | Meaning |
|---|---|
| `template` | Must be explicitly `false` in an actual receipt; `true`, absent, and unfinished placeholders are refused. |
| `slot` | Slot id the replay is evidence for (e.g. `"GOV-01"`). |
| `issue` | URL of the Crust issue for the slot. |
| `source_repo` | URL of the pinned source repository. |
| `source_pr` | PR number in the source repo, or `null`. |
| `pinned_commit` | Full commit SHA the replay ran against (see `PINS.md`). |
| `run_utc` | Run timestamp, ISO-8601 UTC (`YYYY-MM-DDTHH:MM:SSZ`). Non-reproducible metadata; byte-identity is judged on the exact evidence logs and deterministic receipt fields. |
| `checks` | Map of check name → check record (below). Every check the harness ran appears exactly once. |
| `source_sha256` | Map of pinned file name → SHA-256 observed at run time. |
| `lean_version` | Full `lean --version` output string observed at run time. |
| `theorems` | Map of theorem name → `{"axioms": [...]}` as observed from `#print axioms`. |
| `python_oracle` | Present only when an oracle cross-check ran: its observed facts (case count, key totals, `all_agree`, status distribution). Omitted entirely when the model has no computable fixture domain — never present-but-empty. |
| `verdict` | `"pass"` iff **every** entry in `checks` has `"pass": true`; otherwise `"fail"`. The harness exit code mirrors it (0 ⇔ pass). |

## Check records

Each entry in `checks` is an object with `"pass": true|false` plus
check-specific detail fields (observed vs expected values, exit codes,
counts). Standard check names, in protocol order (see README):

| Check name | Detail fields | Passes when |
|---|---|---|
| `pinned_commit` | `head`, `expected` | checkout HEAD equals the pin (or no `.git` present, recorded as `head: null`) |
| `source_sha256` | `observed`, `expected` | per-file hashes equal `PINS.md` exactly |
| `lean_version` | `version` | toolchain output contains the pinned version and commit markers |
| `no_forbidden_tokens` | `found` | `found` is empty (no `sorry` / `admit` / `native_decide` / `unsafe`) |
| `lean_<step>_run1`, `lean_<step>_run2` | `exit` | build step exits 0 in that run |
| `leanchecker_run1`, `leanchecker_run2` | `exit`, `output_bytes` | kernel check exits 0 |
| `fixture_eval` | `eval` | `#eval` output lines equal the expected lines, in order |
| `two_runs_byte_identical_logs` | — | run 1 and run 2 logs are byte-identical |
| `negative_control_<name>` | `exit`, `class` | the tampered build is **rejected** (nonzero exit) — see `TAMPER.md` |
| `theorem_axioms` | `observed`, `expected`, `outside_allowed_set` | observed profile equals the `AXIOMS.md` expectation and no axiom falls outside the allowed set (`propext`, `Quot.sound`, `Classical.choice`); `sorryAx` fails here |
| `python_oracle` | the oracle's fact dict | the independent oracle agrees with the Lean results on every case |

## Reading a receipt — reviewer checklist

1. `template` is explicitly `false`, no placeholders remain, `verdict` is `"pass"` **and** no check is missing: an absent check is
   not a passed check.
2. `pinned_commit`, `source_sha256`, and `lean_version` match `PINS.md`.
3. `theorems` matches `checks.theorem_axioms.observed`, and both match the
   `AXIOMS.md` expectation.
4. Every configured `negative_control_*` entry is present, with a nonzero `exit`, and at least one has `class: semantic`.
5. Spot-check at least one log under `logs/` against the numbers the
   receipt claims for it.

In the GOV-01 receipt this shape carries 16 checks, all passing, including
the two negative controls and the 162-case Python oracle — that is the
completeness bar an instantiation should be reviewed against.

## Deterministic evidence versus metadata

The `deterministic_evidence()` helper is a reviewer-side projection; the harness writes the full receipt and does not populate optional `run_metadata` by default. Compare all evidence fields exactly, including source hashes, toolchain pin, checked theorem/axiom profiles, fixture counts and check outcomes. Only top-level `run_utc` and optional `run_metadata` (wall/CPU seconds and host observations) are excluded from the deterministic projection. Never discard evidence fields based on their names elsewhere in the receipt. Keep the original logs and metadata for review. Suggested by @GalleylaCryptoCurrancy in PR #857.
