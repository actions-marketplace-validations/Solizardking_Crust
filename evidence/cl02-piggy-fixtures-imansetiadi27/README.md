# CL-02 portable synthetic account fixtures — imansetiadi27

Offline typed decoder for the fixed synthetic piggy-bank account layout,
with bounded known-good fixtures and a field-by-field comparison against
the existing SDK. Local synthetic data only: no network, keys, signing,
real funds, deployment or live targets.

AI assistance disclosed: prepared with an AI agent (Muse); commands and
results below were run locally and raw output is included in
`evidence.json`. Independent reproduction and maintainer acceptance are
still required before any payout review.

## Pinned revisions

| Item | Pin |
|---|---|
| Crust main checked out | `4acf041b5dc307d0296566840db75c94a52825d6` (2026-12-25) |
| Research foundation | PR #556 head `0da10870f7006baf75f5c2c35e82e911b9ebaa64`, base `f0f74ecd9f39f7bb2b7eb82e73f9c0f404c31685` |
| `examples/programs/piggy_bank.crust` SHA-256 | `e7d2d2b437a1d190371c30fa5f2c1dfb8e0480ee43f9fb880da5375ab27b4c59` (matches PR #556 `receipt.json` `source_sha256`) |
| `sdk/python/crust_sdk/app.py` SHA-256 | `68703496f25a1431756b8d71d5ccaa57be8b7cf3bad178a4270c7bb772892dc0` |
| `compiler/program.py` SHA-256 | `a60d4c2e3d08f5fce8930af134ffda6cf98a69ef0c7771ab33228257e66f3c2c` |
| Dependencies | none — Python 3.10+ standard library only (author run: Python 3.12.3, Linux x86_64) |

## Confirmed layout

From `piggy_bank.crust` (`account Piggy { cap: u64, saved: u64,
always saved <= cap; }`), the SDK decoder (`App.decode`: 8-byte tag,
then fields in declaration order, u64 little-endian, exact length), and
the compiler discriminator rule (`_tag("account:<Name>")` =
`sha256(...)[:8]`):

| Offset | Size | Field | Encoding |
|---|---|---|---|
| 0 | 8 | discriminator | `sha256(b"account:Piggy")[:8]` = `b8a4f829f21a2897` |
| 8 | 8 | `cap` | u64 little-endian |
| 16 | 8 | `saved` | u64 little-endian |

Total 24 bytes, no padding, no trailing bytes. Invariant: `saved <= cap`.

## Files

- `piggy_decoder.py` — typed decoder (`PiggyAccount`, typed refusal
  errors `WrongLength` / `WrongDiscriminator` / `InvariantViolation`),
  strict hex entry point, and a fixture `encode()` that refuses invalid
  fields.
- `fixtures.json` — 8 valid fixtures (2 known-good from the PR #556 SDK
  receipt, 1 derived opened state, 5 boundaries) and 5 invalid fixtures.
- `compare_sdk.py` — comparison against the existing SDK (below).
- `test_piggy_decoder.py` — 10 stdlib unit tests.
- `evidence.json` — raw output of the exact commands below.

## Reproduce

From this directory:

```sh
python3 -m unittest -v test_piggy_decoder
python3 compare_sdk.py
```

From a Crust checkout with this directory under `evidence/`, additionally:

```sh
python3 compare_sdk.py --sdk
```

## Results (raw output in `evidence.json`)

- Unit tests: **10/10 pass** — layout/discriminator pin, every valid
  fixture decodes + round-trips + hex-decodes, every invalid fixture is
  refused with its typed error, non-bytes/hex/encode refusals, derived
  fields (`remaining`, `is_full`).
- Receipt-hash comparison: **PASS**. The two known-good fixtures hash to
  the exact `data_sha256` values PR #556's SDK/LiteSVM run recorded for
  its account bytes:
  - `cap=100, saved=60` → `d020ac52c3b88fc9766225278a6860b283c20686bac19d1ac6c488fe2481edeb`
  - `cap=100, saved=100` → `49172b128091e07814f0471b9917b5fc8710a43f892ae6d6c19af139c752bf22`

  This confirms the byte layout against bytes the existing SDK actually
  produced, independent of this package's own encoder.
- SDK decoder comparison (`compare_sdk.py --sdk`, run in an isolated
  sandbox against the pinned checkout's `sdk/python` + `compiler`):
  **PASS**. `crust_sdk.App.decode("Piggy", raw)` agrees field-by-field
  with this decoder on all 8 valid fixtures, and both refuse the empty,
  truncated, extended and wrong-discriminator fixtures. The one
  divergence is `saved > cap` (documented below).

## Documented divergence from the SDK

The existing SDK decoder returns `{"cap": ..., "saved": ...}` without
checking the program invariant. This decoder refuses `saved > cap` by
default (`InvariantViolation`) and matches SDK behaviour exactly with
`decode(raw, check_invariant=False)`. Length and discriminator refusals
agree with the SDK.

## Unsupported formats (explicit)

- Any account type other than the fixed `Piggy` layout (no generic IDL
  decoding; use the SDK for that).
- Truncated, extended/padded, or trailing-byte accounts — refused, never
  partially decoded.
- Big-endian fields, Anchor/Borsh variants with extra fields, pubkey or
  other field types, and versioned/migrated layouts — not supported.
- Base58/base64 account data — only raw bytes and strict hex are accepted.
- Owner/program-id validation: like the SDK's `decode`, this checks the
  discriminator only; callers must verify account ownership separately.
- Instruction decoding, transaction/ledger replay, RPC, signing: out of
  scope for CL-02.

## Limitations and failed checks

- Finite fixture set (8 valid / 5 invalid); no formal verification and no
  fuzzing campaign. Boundary coverage: 0, 1, 2^53, 2^53+1, u64 max.
- The `opened-empty` fixture is derived from the state PR #556 asserts
  (`vm.read == {"cap": 100, "saved": 0}`), not from a recorded hash.
- No LiteSVM/compiler replay was re-run for this slot; PR #556's receipt
  is taken as the known-good source at its pinned head.

## Licensing

Original work, licensed under Apache 2.0 (same as the open-source part of
Crust; see `LICENSING.md` / `REUSE.toml`, `evidence/**` is Apache 2.0).
No third-party code, data or assets. Fixture values are synthetic;
receipt hashes are quoted from PR #556 for comparison.
