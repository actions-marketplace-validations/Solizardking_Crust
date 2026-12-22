# Crust Agent Council

The Crust Agent Council (`council/`) is a small, index-first learnings knowledge base for Crust work, plus reusable prompt checklists. Python 3 standard library only; no network access.

Inspired by the index-first learnings layout in `kevkaseeker-source/ai-council-public`, with its weak points fixed: no self-assigned confidence scores (lessons carry `verified_at` + `evidence` instead), a strict closed vocabulary, a one-line-per-lesson index checked for merged lines, and locked append-only handovers (the upstream `appendStand` re-appended the whole previous file).

## Layout

Paths below are relative to `council/`. From the repo root, prefix commands with `council/`, for example `python3 council/kb.py validate` or `python3 -m unittest discover -s council -p 'test_*.py'`.

```
README.md          this guide
INDEX.md           one line per lesson; search this first
learnings/         one atomic lesson per file, <id>.md
checklists/        reusable prompt checklists (crust-run-report, hub-service-change, external-repo-audit)
handovers/         <area>.stand.md append-only handover logs (created by kb.py)
kb.py              stdlib CLI: search, validate, append-handover, retro (read-only)
test_kb.py         stdlib unittest suite
```

## INDEX.md format

Every lesson row is exactly one line:

```
- `<id>` | <category> | <scope> | <one-line summary>
```

The file ends with a newline. Two lessons on one line, duplicate ids, or rows that do not match this shape fail `validate`.

## Lesson schema

Each `learnings/<id>.md` starts with flat frontmatter containing exactly these fields:

| Field | Rule |
| --- | --- |
| `id` | lowercase kebab-case, equal to the filename stem |
| `category` | one of: `verification`, `targets`, `toolchain`, `service`, `safety`, `workflow` |
| `scope` | one of: `all-crust-runs`, `native-sbpf-v3`, `ctc1-preview`, `lean-proof`, `crust-bot-hub`, `external-input`, `studio` |
| `verified_at` | `YYYY-MM-DD` date the lesson was last checked against evidence |
| `evidence` | where the fact was checked (revision, file, command, or log) |
| `saves` | what following the lesson avoids |

`confidence` and any other field are rejected. `category` and `scope` must match the lesson's index row.

Only verified, factual Crust knowledge belongs here. Never add invented metrics, SHAs, or claims.

## Index-first search

```
python3 kb.py search "offline cargo"            # matching INDEX.md rows only
python3 kb.py search "proxy IP" --open          # also prints up to --max lesson files
python3 kb.py search "exact-ELF" --open --max 2
python3 kb.py validate
```

1. Search `INDEX.md` only. Rows containing every query token are returned; if none do, partial matches are ranked.
2. Open at most 5 lesson files (`--max` is capped at 5).
3. If nothing matches, do the work from primary sources, and propose a new lesson in the retro instead of guessing.

## Handovers

```
python3 kb.py append-handover hub "Hub auth committed locally at 4d12f66; rotation not started"
```

Appends one timestamped line to `handovers/<area>.stand.md`. Writes take an `fcntl.flock` lock and use `O_APPEND`, so earlier entries are never rewritten or duplicated. `<area>` must be a lowercase slug; `../`, `/`, dots, and symlinks are rejected.

## Read-only retro check

```
python3 kb.py retro                                   # as of today, stale after 90 days
python3 kb.py retro --as-of 2026-12-21 --max-age-days 90
python3 kb.py retro --json                            # machine-readable report
```

`retro` never writes, creates, or edits any file. For each lesson in `learnings/` it flags:

- `stale_verified_at`: `verified_at` is more than `--max-age-days` days before `--as-of`.
- `future_verified_at`: `verified_at` is later than `--as-of`.
- `missing_evidence_path`: a repo-relative path cited in `evidence` (for example `studio/hub.py`, `DEVELOPER-PREVIEW.md`, `lean-toolchain`) does not exist at the repo root.
- `invalid_frontmatter`: the lesson cannot be checked as written (run `validate`).

URLs, absolute or `~` paths (`/tmp/...`, `~/.cargo/...`), `../` paths, `@`-pinned refs, and relative paths whose first folder is not in the repo (local notes folders, `owner/repo` GitHub names) are not treated as repo paths. A bare name without an extension (such as `lean-toolchain`) counts as a repo path only while it exists. Each flag comes with a proposed action for dev to review; nothing is applied. Exit code is 0 when nothing is flagged, 1 when lessons are flagged, and 2 for invalid arguments.

## Human-gated retro and pruning

1. After a run, draft at most 5 proposed lessons (new, updated `verified_at`, or removal), each with evidence and what it saves.
2. Show the proposals to dev. Nothing is added, changed, or removed until dev approves.
3. After approval: write the lesson file, add exactly one index row, run `python3 kb.py validate` and `python3 -m unittest test_kb.py`.
4. Prune lessons whose evidence no longer holds at the current revision, or merge duplicates; keep `INDEX.md` 1-to-1 with `learnings/`.
5. Committing, pushing, or opening a PR for KB changes waits for dev's explicit OK.

## Credit / Inspiration

The index-first learnings knowledge base and the reusable checklist layout in this council were inspired by [kevkaseeker-source](https://github.com/kevkaseeker-source) and the architecture of [kevkaseeker-source/ai-council-public](https://github.com/kevkaseeker-source/ai-council-public), particularly its `INDEX.md` + `learnings/` layout, human-gated retro workflow, and `prompt-bausteine` prompt building blocks. This implementation is adapted for Crust and is not affiliated with that project.
