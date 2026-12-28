# BUILD-10: Reusable `bounded_state` Stdlib Module & Cross-Platform Builder Starter

Original native Crust contribution for **BUILD-10 (`#734`)**: a reusable standalone stdlib module ([`stdlib/bounded_state.crust`](../../stdlib/bounded_state.crust)) paired with a proved companion program starter ([`quota_starter.crust`](quota_starter.crust)), an independent pure-Python integer reference ([`reference.py`](reference.py)), executable unsupported-feature probes ([`unsupported/`](unsupported/)), intentional broken-rule negative controls ([`negative_programs/`](negative_programs/)), and a zero-dependency cross-platform verification harness ([`verify_starter.py`](verify_starter.py)).

> **Strictly local, fictional scope:** No real funds, wallets, keys, transaction signing, broadcasts, live RPCs, or network deployments. Everything runs offline on synthetic inputs.

## What Is Included

| Artifact | Purpose |
| --- | --- |
| [`stdlib/bounded_state.crust`](../../stdlib/bounded_state.crust) | Standalone reusable pure-Crust (`fn`-layer) module with **18 functions**: overflow-safe bounded math (`mul_within`, `clamp_u64`, `abs_diff`, `midpoint_u64`, `checked_div`, `div_ceil`), exact basis-points helpers (`bps_valid`, `bps_floor`, `bps_ceil`, `net_after_bps_ceil`), and deterministic bounded quota/epoch state-transition helpers (`state_valid`, `can_allocate`, `allocate`, `can_release`, `release`, `advance_epoch`, `transition_verdict`, `permits_live_execution`). |
| [`quota_starter.crust`](quota_starter.crust) | Companion native `program` starter demonstrating `account` invariants (`always used <= cap`, `always admin == old(admin)`, `always epoch >= old(epoch)`), instruction postconditions (`ensure`), and monotonic replay protection (`once ticket per ledger`) — 27/27 rules proved with pinned Z3 `5.5.0`. |
| [`negative_programs/`](negative_programs/) | Two intentionally defective programs (`broken_cap_overflow.crust`, `broken_replay_epoch.crust`) verified to be rejected by Z3 with concrete counterexamples (`BROKEN`) and no emitted `.so`. |
| [`unsupported/`](unsupported/) | Eight executable `.crust` probes documenting and verifying fail-closed compiler rejections for currently unsupported language constructs. |
| [`reference.py`](reference.py) | Independent pure-Python exact arbitrary-precision integer reference (zero imports from `compiler/` or `crustcli/`) plus 6 deliberate mutation controls. |
| [`verify_starter.py`](verify_starter.py) | One-command cross-platform replay script (Linux, macOS, Windows; Python 3.10+ stdlib only for core checks; automatically replays Z3 proofs when `z3-solver==5.5.0` is installed). |
| [`expected/`](expected/) | Separate pinned expected outputs: [`expected_results.json`](expected/expected_results.json), [`quota_starter.idl.json`](expected/quota_starter.idl.json), and [`quota_starter.proof.json`](expected/quota_starter.proof.json). |
| [`tests/test_stdlib_bounded_state.py`](../../tests/test_stdlib_bounded_state.py) | Standard `unittest` integration covering compiler determinism, differential parity, mutation controls, unsupported probes, and `--no-proof` program build parity. |

## Pinned Inputs & Toolchain

- **Repository base commit:** `b5a71ecc8b55a508a8c264df0f42e4fa4f83eec2` (`Apache-2.0`)
- **Crust CLI / compiler version:** `0.1.0`
- **`compiler_sha256()`:** `b1eef74c507092b239e5efc691868be360a9d2f5381a7f3ec807530655e41583`
- **Python runtime verified:** `3.14.10` (requires Python `3.10+`, stdlib only for core checks)
- **Z3 solver (pinned for optional formal proof replay):** `z3-solver==5.5.0`

## Cross-Platform Reproduction

Run all commands from the repository root.

### 1. Zero-Dependency Core Verification (Linux / macOS / Windows)

Runs `crustcli check`, two-run byte-identical `ir-json` and `python` compilation, 3-way differential testing (`compiler.interp` vs compiled Python vs independent `reference.py`), 6 mutation controls, 8 unsupported-feature probes, and two-run `--no-proof` sBPF + IDL determinism check.

**Linux / macOS (`sh` / `bash`):**

```sh
python3 -B examples/build10-reusable-starter/verify_starter.py
python3 -m unittest -v tests.test_stdlib_bounded_state
```

**Windows (`PowerShell`):**

```powershell
py -3 -B examples/build10-reusable-starter/verify_starter.py
py -3 -m unittest -v tests.test_stdlib_bounded_state
```

Direct compiler commands on the stdlib module:

```sh
python3 -m crustcli check stdlib/bounded_state.crust
python3 -m crustcli compile stdlib/bounded_state.crust --target ir-json --out bounded_state.ir.json
python3 -m crustcli compile stdlib/bounded_state.crust --target python --out bounded_state.py
```

### 2. Optional Full Z3 Formal Proof Replay (`z3-solver==5.5.0`)

Install the repository's exact pinned Z3 version in an isolated virtual environment, then re-run `verify_starter.py` and the standalone receipt re-check:

**Linux / macOS:**

```sh
python3 -m venv .venv-build10
.venv-build10/bin/python -m pip install z3-solver==5.5.0
.venv-build10/bin/python -B examples/build10-reusable-starter/verify_starter.py
.venv-build10/bin/python -m crustcli program examples/build10-reusable-starter/quota_starter.crust --receipt examples/build10-reusable-starter/expected/quota_starter.proof.json
```

**Windows (`PowerShell`):**

```powershell
py -3 -m venv .venv-build10
.\.venv-build10\Scripts\python.exe -m pip install z3-solver==5.5.0
.\.venv-build10\Scripts\python.exe -B examples/build10-reusable-starter/verify_starter.py
.\.venv-build10\Scripts\python.exe -m crustcli program examples/build10-reusable-starter/quota_starter.crust --receipt examples/build10-reusable-starter/expected/quota_starter.proof.json
```

Without `z3-solver==5.5.0` installed, `verify_starter.py` never claims the formal proof passed — it explicitly prints `NOT RUN`.

## Reported Results & Artifact SHA-256 Digests

| Artifact / Output | SHA-256 | Notes |
| --- | --- | --- |
| `stdlib/bounded_state.crust` | `2faaac01d41e4a7d857cbdb830ab3804285c66d8c8120587d3f3738093ff4997` | `stdlib/bounded_state.crust: ok` |
| Compiled `ir-json` output | `d4af485c5e9bd0c25a9035bc079effb41b8279e790a6fa25e473c439ffc26c97` | 2-run byte-identical |
| Compiled `python` output | `90b4ef303ba90603a79e2bdc91b109bc441985821a12041d57ee626aa01fe081` | 2-run byte-identical |
| `quota_starter.crust` | `d67cb407393b5c1a733049083dc42434a857e81b614fea7bf295511740c454a4` | 27/27 Z3 rules proved (`--network both`) |
| Compiled `quota_starter.so` (`2776` bytes) | `508ad013481be15a33ded5f0042fa9049f4c0e8d4eefcf055d16095cf4b7d170` | 2-run byte-identical (`--no-proof` & proved) |
| `expected/quota_starter.idl.json` | `8f2b815e769085af559d62584623ed1456deb218eaa092c31dc2a4513743a8b0` | 2-run byte-identical |
| `expected/expected_results.json` | `cb5c67ca89a7c31af9e136a63bc6b72e5a27bb169edd887a2fd3e0483885f156` | 2-run byte-identical |

Summary counts verified in [`expected/expected_results.json`](expected/expected_results.json):
- **3-way differential testing (`compiler.interp` vs compiled Python vs `reference.py`):** `2,151` direct edge/boundary/trap cases (`1,904` ok, `247` traps) + `70` algebraic BPS conservation checks (`bps_ceil + net == gross`, `floor <= ceil <= floor + 1`) + `150` seeded multi-step trajectories (`3,000` steps: `658` accepted, `2,342` rejected) — **`0` mismatches**.
- **Mutation controls:** **`6 / 6` caught** (`wrapping_allocate`, `silent_swap_clamp`, `unguarded_bps_floor`, `naive_div_ceil_overflow`, `non_monotonic_epoch`, `allows_live_mode`).
- **Unsupported-feature probes:** **`8 / 8` rejected fail-closed** by the compiler.
- **Z3 `5.5.0` formal proof on `quota_starter.crust`:** **`27 / 27` rules proved** (`134` symbolic paths, `2,254` SMT queries, receipt re-verified with `MATCHES`); **`2 / 2` broken negative programs rejected** with counterexamples (`broken_cap_overflow.crust` breaks `always used <= cap`; `broken_replay_epoch.crust` breaks `once ticket per ledger`).

## Supported vs. Documented Unsupported Features

Every unsupported item below is backed by an executable probe in [`unsupported/`](unsupported/) checked by `verify_starter.py`:

| Probe File | Feature | Status in Crust `0.1.0` | Verified Compiler Diagnostic |
| --- | --- | --- | --- |
| `01_cross_file_import.crust` | Cross-file `use` / imports between `.crust` files | Unsupported (vendor/copy standalone modules) | `expected 'policy' or 'fn' declaration, found 'use'` |
| `02_for_while_loop.crust` | Imperative `while` / `for` loops | Unsupported (use bounded recursion or step functions) | `expected '}', found 'acc'` |
| `03_struct_aggregate.crust` | User `struct` / aggregate types in `fn` modules | Unsupported (`fn` layer has scalar `u64`, `bool`, `str` only) | `expected 'policy' or 'fn' declaration, found 'struct'` |
| `04_non_exhaustive_match.crust` | Non-exhaustive `match` without `_` or binding | Rejected fail-closed | `non-exhaustive match: add a wildcard '_' or binding arm` |
| `05_variable_shadowing.crust` | Variable shadowing in the same scope | Rejected fail-closed | `duplicate binding 'y' in this scope` |
| `06_u64_literal_overflow.crust` | Integer literal above `U64_MAX` | Rejected fail-closed | `integer literal 18446744073709551616 does not fit u64` |
| `07_missing_else_value.crust` | Value-producing `if` without `else` | Rejected fail-closed | `if expression requires an else branch (...)` |
| `08_unsupported_float_type.crust` | Floating-point types (`f64`) | Unsupported (exact checked `u64` integers only) | `unknown type 'f64' (expected one of ['bool', 'str', 'u64'])` |

## Scope & Limitations (What Was NOT Run or Proved)

- **Not run locally:**
  - No LiteSVM, Agave, or Solana validator runtime execution of `quota_starter.so`.
  - No local Lean 4 replay (`lean` is not installed in the verification environment; `quota_starter.proof.json` references the repository's `Crust.Once.never_twice` theorem hash, which was not re-checked locally with `lean`).
  - No devnet/mainnet deployment, live RPC calls, wallet interactions, signing, or real funds.
- **Not proved:**
  - Parity between `stdlib/bounded_state.crust` (`compiler.interp` / compiled Python) and `reference.py` is established by deterministic differential testing, not a machine-checked Lean correspondence proof.
  - The Z3 proof on `quota_starter.crust` checks only the 27 rules explicitly written in the file under the assumptions listed in `quota_starter.proof.json` (sBPF model, Z3 refutations, Solana input layout, runtime rollback on error). It does not cover compute-unit budgets, loader behavior, or whether a downstream application chose the right specification.
  - This contribution is a developer preview / reusable starter and is **not a security audit**.

## License & AI Assistance Disclosure

- **License:** Original work contributed under the repository's **Apache License 2.0** (`REUSE.toml` covers `stdlib/**`, `examples/**`, and `tests/**`; no proprietary files touched; no third-party code copied).
- **AI Assistance Disclosure:** Drafted with AI coding assistance (`Antigravity / Gemini`), with all compilation, determinism, differential, mutation, negative-control, and Z3 `5.5.0` proof checks executed locally and reviewed under DCO sign-off by `Sir1usZ`.
