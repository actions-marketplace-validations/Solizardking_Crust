# CV-01: Crust-native fictional state and storage research

Extends the fictional bounded record journal from [`Solizardking/lean-solana-client` PR #45](https://github.com/Solizardking/lean-solana-client/pull/45) (`5d3054ff84ebf8308fac119904db0b8a641b92ff`, **MIT** license) with a two-bucket bounded storage model (live records + tombstones + compaction + snapshot monotonicity + lightweight integrity tag), deterministic disk snapshot round trips, negative/corruption controls, and mutation checks.

All historical files in `research/crust-client/` and `lean-solana-client` PR #45 are preserved untouched.

> **Scope notice:** Strictly local, fictional `u64` record/slot bookkeeping. No Solana account database, validator runtime, consensus, network calls, signing, wallet material, transactions, deployment, or mainnet scope.

## Pinned sources and licenses

| Source | Revision / Pin | License |
| --- | --- | --- |
| `Solizardking/Crust` base | `bf9c03eef3192d114272bfe0426b3ec84dd87aa3` | Apache-2.0 |
| `compiler_sha256()` | `b1eef74c507092b239e5efc691868be360a9d2f5381a7f3ec807530655e41583` *(exact match to PR #45)* | Apache-2.0 |
| `Solizardking/lean-solana-client` PR #45 | `5d3054ff84ebf8308fac119904db0b8a641b92ff` | MIT |
| `python3` | `3.12.16` | — |

Preserved PR #45 upstream file SHA-256 digests:

| File | SHA-256 |
| --- | --- |
| `research/crust-integration/state/state.crust` | `72721c1791dc8b5433f8471b0d6a085ab273b97e22ec40b89bc1f87c5a59d23c` |
| `research/crust-integration/state/replay_state.py` | `b5d5df5f98c791343b4507035d6c2c1ec1e4aaa1c8caa72140450695bd35fabc` |
| `research/crust-integration/state/state-receipt.json` | `59ffcb61b7dc2c3b163412d3d57d346e453fc4ca494782839b7f90bcd08b0e76` |
| `research/crust-integration/README.md` | `4fdd822735e6bf993aaeae852b237e7242996a73b56f9e4eef53e9a72184cd7b` |
| `LICENSE` | `214c1a1e9f511ddce72c14cca2404fde23d74204f1558ca9df29bdfd902aa027` |

## Reproduce offline

From the repository root:

```sh
python3 -B research/crust-client/state-storage/replay_storage.py
```

To regenerate `receipt.json`:

```sh
python3 -B research/crust-client/state-storage/replay_storage.py --write-receipt
```

Two consecutive local runs produced byte-identical `receipt.json` (`SHA-256: 9dddaee9decd84cdfa9c8e7a615dae83930c6c7de74a3193fa306c4efce6e4a4`).

## What is modeled in `state_storage.crust`

1. **Preserved PR #45 baseline (`append_count`, `remove_count`, `remaining_capacity`):** reproduces PR #45's exact 2,048 sequences / 6,144 steps / 24,576 comparisons / 6,144 snapshot round trips and matches historical `fixture_sha256` (`2859a7b5f6efdf1e61c42f54dd257d44653e632de458b30654548f1fe537cade`).
2. **Two-bucket bounded storage (`live` + `tombstones`):**
   - `storage_consistent`: enforces `live <= capacity && tombstones <= capacity - live` without `u64` overflow.
   - `write_live`: inserts only if space fits in `free_slots`, else no-op.
   - `delete_to_tombstone_live` / `delete_to_tombstone_tombstones`: soft-deletes live records into tombstones while conserving `used_slots` (no-op if `deleted > live`).
   - `compact_allowed` / `compact_live` / `compact_tombstones`: reclaims tombstones once `tombstones >= min_tombstones` (and `> 0`), keeping `live` strictly unchanged.
3. **Snapshot metadata, sequence/slot boundaries, and lightweight integrity tag:**
   - `snapshot_seq_next`: tracks a monotonic sequence counter across state transitions (trapping on `U64_MAX` overflow when changed). **Boundary:** sequence monotonicity is tracked on update only — it is **not** checked on restore.
   - `snapshot_compatible`: rejects unknown `schema_version` (`!= 1`), inconsistent bounds, and `slot < prev_slot` rollbacks when restoring. **Boundary:** it checks **`slot` monotonicity only** (`slot >= prev_slot`) and does **not** accept or check `prev_seq`; neither field implies a real validator or slot clock.
   - `snapshot_integrity_tag` / `snapshot_tag_matches`: non-cryptographic rolling checksum mod prime `4294967291` (`< 2^32`, overflow-free for any `u64` input). The external SHA-256 envelope is a **consistency/integrity digest only, not authentication** (no signatures, MAC, or signer identity).

## Results summary

Recorded in [`receipt.json`](receipt.json):

| Check | Count | Outcome |
| --- | ---: | --- |
| PR #45 baseline sequences / steps / comparisons | 2,048 / 6,144 / 24,576 | `0` mismatches; `fixture_sha256` matches PR #45 |
| PR #45 baseline snapshot round trips | 6,144 | `0` mismatches |
| Extended trajectories / steps (seed `20261227`) | 400 / 4,800 | `0` mismatches across interp, generated Python, Python ref |
| Mid-trajectory disk snapshot round trips (save → verify → resume) | 400 / 400 | Resumed final states identical to uninterrupted runs |
| Corrupted / negative snapshot controls | 10 / 10 | All rejected with expected reason codes |
| Source mutation checks | 4 / 4 | All caught (`storage_consistent`, `compact_live`, `snapshot_compatible`, `write_live`) |
| `receipt.json` determinism across 2 runs | 2 / 2 | Byte-identical (`9dddaee9…`) |

## Model assurance vs compiled execution (explicit separation)

| Stage | Status | Notes |
| --- | --- | --- |
| Type check (`crustcli check`) | **Passed** | `state_storage.crust` |
| Model execution (`compiler.interp`) | **Passed** | Zero mismatches |
| Generated Python (`./crust compile --target python`) | **Passed** | Zero mismatches vs interpreter & independent Python ref |
| Compiled sBPF ELF / LLVM native object | **Not run** | Outside this research slice |
| Runtime replay (LiteSVM / Agave / validator) | **Not run** | Fictional local storage model only |
| Scoped Lean 4 / Z3 formal proof | **Not run** | `lean` and `z3` not installed on PATH on this machine |
| Deployment / mainnet | **Not run** | Strictly offline research |

## Explicit limitations

- `snapshot_integrity_tag` is **not** a cryptographic hash — it only detects accidental corruption inside `.crust`. The external SHA-256 envelope is a **consistency/integrity digest only, not authentication** (no signatures, MAC, or signer identity).
- The model tracks `seq` monotonically during transitions (`snapshot_seq_next`), **but only checks `slot >= prev_slot` monotonicity when restoring** (`snapshot_compatible` does not take or verify `prev_seq`). Neither field models a real validator, slot clock, or consensus.
- No persistent append-only WAL, crash recovery under arbitrary byte truncation mid-write, concurrency, or real Solana account serialization is modeled.
- `U64_MAX` is the maximum scalar width; values above `U64_MAX` are outside `.crust`'s `u64` type.
- Independent review by a maintainer or peer is required before acceptance.

## AI-assistance disclosure

This deliverable (`state_storage.crust`, `replay_storage.py`, `receipt.json`, and `README.md`) was drafted with AI assistance (**Antigravity**). All tests and determinism checks executed locally in this environment; human review and DCO `Signed-off-by` are performed by the account holder (`webski101`).
