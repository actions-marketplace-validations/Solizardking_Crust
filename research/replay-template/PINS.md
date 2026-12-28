# Pins — the replay contract

A pin is the contract a replay is checked against: the exact source commit,
the SHA-256 of every pinned file, and the exact toolchain. The harness
verifies all three **before** building anything and fails closed on any
mismatch. Compute every value yourself from the pinned checkout — never copy
a hash from an unverified secondary source (if the pinned source's own
documentation records hashes, matching them is a *finding to report*, as in
the worked example below, not a substitute for computing them).

## Fill-in template

| Item | Value |
|---|---|
| Slot / issue | `<SLOT-ID>` / `<issue URL>` |
| Source repo / PR | `<owner/repo>` PR `#<n>` (or `n/a`) |
| Pinned commit | `<full 40-char commit SHA>` |
| Source subdirectory | `<path within the source repo, if the replayed files are not at its root>` |
| Lean | `<version>`, commit `<toolchain commit SHA>` (`<target triple>`, Release) |

| Pinned file | SHA-256 |
|---|---|
| `<File1.lean>` | `<sha256>` |
| `<File2.lean>` | `<sha256>` |

Rules:

- **Full SHAs, always.** Short commit ids and abbreviated hashes are for
  prose, never for the pin table or the harness `CONFIG`.
- **One row per file the harness reads.** If the build touches a file, it is
  pinned and hashed.
- **Toolchain is a pin too.** Version *and* toolchain commit; a replay on a
  different Lean is a different replay and must say so.
- **Changing a pin is a new replay.** Never edit a pin to match a moved
  source and keep the old results — re-run and record fresh values.

## Worked example — GOV-01 (from the merged `research/gov-01-lean-replay/`)

| Item | Value |
|---|---|
| Slot / issue | GOV-01 / https://github.com/Solizardking/Crust/issues/822 |
| Source repo / PR | `Solizardking/percolator-crust` PR #41 |
| Pinned commit | `b52ebca693586ebba8f1c7ddb6f96cde0b59176f` |
| Source subdirectory | `research/governance-lean` |
| Lean | 4.36.0, commit `611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9` (x86_64-unknown-linux-gnu, Release) |

| Pinned file | SHA-256 |
|---|---|
| `Governance.lean` | `35a0458538a1c00762b6b141ce6e737b3bf3de92da8f49ac9487da9ccd50c764` |
| `Review.lean` | `5d6650ee97a2a3e54375901dd6d15fe7fd4d38e0ffa8257715c2c10548628f6a` |

In that replay, both source hashes also matched the values recorded in the
pinned source's own README/REPLAY.md, and the Lean commit matched the one the
README names — agreements the replay reported as findings.
