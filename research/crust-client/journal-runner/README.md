# CV-05: Deterministic offline journal runner and restart receipts

Builds a **standalone local Rust journal runner** (`runner_cli.rs`) directly on top of the untouched, accepted [`CV-04`](../state-journal-integration/README.md) `.crust` model (`state_journal.crust`, PR [#963](https://github.com/Solizardking/Crust/pull/963)) via Crust's built-in checked Rust backend (`compiler/codegen_rust.py`). Verifies that **uninterrupted execution** and **clean OS process restarts from saved snapshots on disk** produce **byte-identical final state and receipts**, with repeated fresh builds in separate clean directories, exact pins, SHA-256 digests, raw timings, negative controls, and honest limits.

All prior accepted files in `state-storage/` (`CV-01`), `host-interface/` (`CV-02`), and `state-journal-integration/` (`CV-04`) remain untouched and are hash-verified at replay time.

> **Scope notice:** Strictly local, fictional `u64` host bookkeeping and restart research. No Solana validator consensus, live state, network access, signing, keys, deployment, real funds, or formal proof claim.

## Pinned sources and licenses

| Source | Pin / Revision | License |
| --- | --- | --- |
| `Solizardking/Crust` base | `c757835cad1e904a6b2e1c1351da09e95992613b` | Apache-2.0 |
| `compiler_sha256()` | `b1eef74c507092b239e5efc691868be360a9d2f5381a7f3ec807530655e41583` | Apache-2.0 |
| `python3` | `3.12.16` | — |
| `rustc` | `rustc 1.100.0 (0ef1bc386 2026-11-09)` (`x86_64-unknown-linux-gnu`) | Apache-2.0 / MIT |

Verified predecessor file SHA-256 digests (consistency/integrity digests only, **not** authentication):

| File | SHA-256 |
| --- | --- |
| `research/crust-client/state-storage/state_storage.crust` (`CV-01`) | `4f7bb35f2f1c1520b823a5fd111ebd073fe4f9d74924d80f683909772df310b3` |
| `research/crust-client/state-storage/receipt.json` (`CV-01`) | `9dddaee9decd84cdfa9c8e7a615dae83930c6c7de74a3193fa306c4efce6e4a4` |
| `research/crust-client/host-interface/record_processor.crust` (`CV-02`) | `23166370eb412074c1c8f7dbfa9b07afd13dc897678126a42e6f9f2afffea008` |
| `research/crust-client/host-interface/receipt.json` (`CV-02`) | `a9553e9d70de373cc7b481e28420c2d67cc815d81858bd001abc3c013391d936` |
| `research/crust-client/state-journal-integration/state_journal.crust` (`CV-04`) | `80dfc1c10452ff2da4ff1450949c584cb86d2bbd82ca39e1fcf39140eb6aebd1` |
| `research/crust-client/state-journal-integration/receipt.json` (`CV-04`) | `565c367aadf7940ca705ac5c2258e2edcc0b42699e0151b5c577696658323855` |

## Reproduce offline

From the repository root (requires Python 3.12+ and `rustc` on `PATH`; zero network calls):

```sh
python3 -B research/crust-client/journal-runner/replay_runner.py
```

To regenerate `receipt.json` and print raw end-to-end process timings:

```sh
python3 -B research/crust-client/journal-runner/replay_runner.py --write-receipt --bench
```

Two consecutive local runs produced byte-identical `receipt.json` (`SHA-256: 7097a8c762d1ee245f5a6f55283c62f188a21eea916e8e7c5d3437ce5a71d8e7`). Wall-clock timings are excluded from `receipt.json` so receipts remain deterministic across runs.

## Runner design (`runner_cli.rs`)

Zero external crates — pure Rust `std` wrapping `crust_mod` generated directly from `CV-04`'s `state_journal.crust`:

- `run --input FILE [--config C,R,B,L,T] [--checkpoint-at N --save-snapshot SNAP [--stop-after-checkpoint]] [--receipt OUT]`
- `resume --input FILE --snapshot SNAP [--min-prev-slot S] [--checkpoint-at N --save-snapshot SNAP2 [--stop-after-checkpoint]] [--receipt OUT]`
- `verify-snapshot --snapshot SNAP [--min-prev-slot S]`

Exit codes: `0` success · `2` invalid CLI / malformed record input · `3` Crust arithmetic trap (`None`) · `4` snapshot integrity/compatibility failure.

## Verification results

| Check | Result |
| --- | --- |
| `crust check` on `CV-04/state_journal.crust` | PASS |
| Fresh repeated builds (separate clean temp dirs) | Python codegen, Rust codegen, native `O0`, and native `O3` all byte-identical across 2 fresh builds |
| Main `10,000`-record stream (`stream_sha256: 49e9fb90…`) | Uninterrupted native Rust `O3`, native Rust `O0`, Python reference, and emitted Python **all byte-identical** (`final_receipt_sha256: be425ef79681508c18a19e634485482082dea74c0f4b7d117125b1f33170d860`) |
| Crust interpreter cross-check (first `250` records) | Exact byte-identical match to reference |
| Two-phase clean OS process restarts (`0, 1000, …, 10000`) | **`11 / 11`** byte-identical final receipts |
| Five-stage chained clean restart (`0 → 2000 → 4000 → 6000 → 8000 → 10000`) | **PASS** — byte-identical final receipt |
| Multi-stream restart suite (`100` streams × `50` records, ckpt at `25`) | **`100 / 100`** (`50` `O0` + `50` `O3`) matched reference (`suite_receipts_sha256: c1773ad7…`) |
| Negative / corruption / refusal controls | **`14 / 14`** rejected (SHA-256 mismatch, bad/missing/duplicate keys, bad schema/ver, tampered tag, storage/batch/bytes overflow, histogram mismatch, slot regression, malformed record, unpaired checkpoint flag) |
| Explicit `seq` restore boundary probe | Modifying `seq` with old tag exits `4` (caught by `journal_integrity_tag`); resetting `seq=0` with recomputed tag exits `0` (confirming `snapshot_compatible` does **not** check `prev_seq`) |

Final state of the `10,000`-record stream: `applied=5193`, `refused=4807`, `live=59`, `tombstones=5`, `accepted=26`, `rejected=23`, `bytes_used=7013`, `prev_slot=13963`, `seq=5193`, `tag=2413487907`, `code_counts=[5193, 502, 461, 273, 418, 163, 0, 1888, 1102, 0]`.

## Artifact sizes

| Artifact | Bytes | Stripped bytes | Fresh-dir repeat equal | SHA-256 |
| --- | ---: | ---: | --- | --- |
| `CV-04/state_journal.crust` | 8,456 | — | — | `80dfc1c10452ff2da4ff1450949c584cb86d2bbd82ca39e1fcf39140eb6aebd1` |
| `runner_cli.rs` | 20,950 | — | — | `89ffc0515e0f86bb8704952af92018f292f0d8d8da9a032dc27ead61e17b488a` |
| Generated Python (`--target python`) | 9,995 | — | `true` | `be4bb47eea7f8c6296c34bc846439742f2d881c7a92fe5941910ed381e881aaf` |
| Generated Rust (`codegen_rust.py`) | 6,724 | — | `true` | `e0bf8ec1b531994d34b70a88af98ad625b44e49b69756cbcb1a23d5ec343ae8b` |
| Native runner (`-Copt-level=0`) | 4,742,088 | 494,976 | `true` | `35e00b34fe2e30617a8380645d09de271e32638ab1f8abc618560045238e8e2e` |
| Native runner (`-Copt-level=3`) | 4,556,336 | 392,168 | `true` | `47a01a8b26db08055ddd625598f60ce294d4c435564c196b32dc5af2690eb950` |

*Size caveat:* Native runner binaries include the Rust standard library runtime and are not comparable to sBPF ELF sizes or Solana CU.

## Raw end-to-end timing (separate from `receipt.json`)

Measured via `replay_runner.py --bench` on `Linux-6.18.65-x86_64-with-glibc2.39` (`x86_64`): **10,000** synthetic records per run, **1** warm-up run excluded, **median of 5 runs**. Native modes include full OS process startup, file I/O, snapshot save/verify/reload, and exit.

| Mode | Median elapsed (ms) | Min–Max (ms) | Median records/sec |
| --- | ---: | ---: | ---: |
| Native Rust `O3` uninterrupted (full process) | 7.541 | 6.635–8.017 | 1,326,104 |
| Native Rust `O3` two-phase restart (at `5,000`) | 10.610 | 10.106–12.846 | 942,550 |
| Native Rust `O3` five-stage chained restart | 22.307 | 20.877–24.075 | 448,290 |
| Native Rust `O0` uninterrupted (full process) | 40.858 | 38.536–43.283 | 244,749 |
| Python reference (in-process) | 71.509 | 71.115–72.304 | 139,844 |
| Crust-emitted Python (in-process) | 166.105 | 160.764–195.136 | 60,203 |

*Method caveat:* Measures local synthetic file I/O and host bookkeeping only — **not** Solana network TPS, live validator performance, or sBPF CU.

## Explicit limitations

- **Fictional offline scope only:** No Solana validator consensus, live state, network access, signing, keys, deployment, or real funds.
- **No formal proof claim:** No Z3/Crust proof or Lean 4 kernel proof was run here; evidence is differential execution, fresh-build determinism, clean-restart parity, and negative controls.
- **Digest boundary:** All SHA-256 digests and `journal_integrity_tag` rolling checksums are **consistency/integrity digests only, NOT cryptographic authentication** (no signatures, MAC, or signer identity).
- **Restore boundary:** `next_seq` tracks sequence monotonicity **on update only** (saturating at `U64_MAX`); `snapshot_compatible` checks `schema_ver == 1`, bounds, and synthetic `slot >= prev_slot` **only** on restore (does not verify `prev_seq`).
- **Binary hash portability:** Native binary SHA-256s depend on the host `rustc` version and target triple; source, codegen, stream, snapshot, and final-receipt digests are portable across hosts.

## AI-assistance disclosure

Prepared with **Antigravity** AI assistance and reviewed by contributor `webski101`. This is not a Crust Bot session.
