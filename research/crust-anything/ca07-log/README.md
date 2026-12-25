# Crust Anything — CA-07: `rust-lang/log` Automatic Translation

Independent experimental translation lane for `Solizardking/Crust#518` (`CA-07`), following the methodology of PR `#511` (`research/crust-anything/`). Not affiliated with or endorsed by Blood Anything or the `rust-lang/log` maintainers.

## Pinned Source & Attribution
- **Repository**: `https://github.com/rust-lang/log`
- **Pinned Revision**: `38d4dd42bac93ebca745e1d5e935205275ae8861`
- **Crate Version**: `0.4.35` (`edition = "2021"`, `rust-version = "1.81.0"`)
- **License**: `MIT OR Apache-2.0` — verbatim upstream license files are preserved in [`LICENSE-MIT`](LICENSE-MIT) and [`LICENSE-APACHE`](LICENSE-APACHE).
- **Dependencies**: Zero required dependencies under default features (`serde_core`, `sval`, `sval_ref`, `value-bag` are optional).

## Tool Versions & Environment
- **Python**: `3.14.4`
- **Pinned `rustc` (differential replay)**: `rustc 1.85.1 (4eb161250 2025-03-15)` via `rust:1.85-slim` (`sha256:9f841bbe9e7d8e37ceb96ed907265a3a0df7f44e3737d0b100e7907a679acb36`), flags `--edition 2021 -C overflow-checks=yes`.
- **`cargo`**: Not used for crate builds; no build scripts or procedural macros were executed.
- **Inventory method**: Deterministic token-aware static source scan across all 9 files in `src/` (default + optional `kv`/`serde`/`std` modules explicitly separated by blocked reason). This `277`-body static source-scan denominator (`69` test bodies excluded, `261` blocked non-test visible) is intentionally kept **distinct** from any compiler-derived inventory (such as Blood Anything's `36/81` active-body `rustc` profile on `macOS arm64`, `nightly-2026-10-01`).

## Separate Counts (`receipt.json`)
| Metric | Count | Notes |
| --- | ---: | --- |
| Total `fn` bodies scanned (`src/**/*.rs`) | 346 | All `fn` definitions across 9 files |
| Test bodies excluded (`#[cfg(test)]` / `mod tests`) | 69 | Excluded from denominator |
| **Non-test denominator** | **277** | Preserves all blocked bodies |
| **Generated** (automatic `.crust`) | **16** | Zero hand-ported bodies counted |
| **Type-checked** (`compiler.interp.load_module`) | **16** | Real Crust parser + typechecker |
| **Executable** (`compiler.interp.call`) | **16** | Executed in Crust reference interpreter |
| **Runtime-tested** (`test_ca07.py`) | **16** | 8/8 unit & boundary tests pass |
| **Formally proved** | **0** | No Lean proofs claimed in this PR |
| **Blocked (non-test)** | **261** | Reasons enumerated below |

## Automatically Lowered Subset (16 Functions)
Every function in [`generated/log_core.crust`](generated/log_core.crust) is emitted automatically by [`lower_log.py`](lower_log.py) from the parsed `#[repr(usize)]` enum discriminants (`Level`, `LevelFilter`), the parsed `LOG_LEVEL_NAMES` table, and matched body patterns in `src/lib.rs`:

- `Level::from_usize` → `level_from_usize`
- `Level::max` → `level_max`
- `Level::to_level_filter` → `level_to_level_filter`
- `Level::as_str` → `level_as_str`
- `Level::increment_severity` → `level_increment_severity`
- `Level::decrement_severity` → `level_decrement_severity`
- `PartialEq<LevelFilter> for Level::eq` → `level_eq_level_filter`
- `PartialOrd<LevelFilter> for Level::partial_cmp` → `level_partial_cmp_level_filter`
- `LevelFilter::from_usize` → `level_filter_from_usize`
- `LevelFilter::max` → `level_filter_max`
- `LevelFilter::to_level` → `level_filter_to_level`
- `LevelFilter::as_str` → `level_filter_as_str`
- `LevelFilter::increment_severity` → `level_filter_increment_severity`
- `LevelFilter::decrement_severity` → `level_filter_decrement_severity`
- `PartialEq<Level> for LevelFilter::eq` → `level_filter_eq_level`
- `PartialOrd<Level> for LevelFilter::partial_cmp` → `level_filter_partial_cmp_level`

### Documented ABI Encodings
- `Level`: `Error=1, Warn=2, Info=3, Debug=4, Trace=5`
- `LevelFilter`: `Off=0, Error=1, Warn=2, Info=3, Debug=4, Trace=5`
- `Option<Level>`: `0 = None`, `1..=5 = Some(Level)`
- `Option<LevelFilter>`: `U64_MAX = None`, `0..=5 = Some(LevelFilter)`
- `cmp::Ordering`: `0 = Less`, `1 = Equal`, `2 = Greater`
- Overflow/bounds semantics: `increment_severity` uses checked `u64` addition (traps at `U64_MAX`); `decrement_severity` explicitly lowers `saturating_sub(1)` (`if current == 0 { 0 } else { current - 1 }`); `as_str` and `to_level_filter` trap on invalid discriminants matching Rust array-bounds / `Option::unwrap` panics. Note that `level_to_level_filter(0)` returns `0` (`Some(LevelFilter::Off)`), faithfully matching `LevelFilter::from_usize(0).unwrap()`.

## Blocked Reasons (261 Non-Test Bodies)
| Primary Blocked Reason | Count |
| --- | ---: |
| `kv_feature_trait_or_lifetime_generics` | 172 |
| `borrowed_struct_or_lifetime_not_in_crust` | 31 |
| `macro_private_api_fmt_arguments_or_trait_object` | 15 |
| `reference_or_lifetime_signature_not_in_crust` | 15 |
| `core_fmt_formatting_not_in_crust` | 6 |
| `global_atomic_or_static_logger_state` | 5 |
| `unsafe_or_global_static_state` | 5 |
| `serde_feature_external_trait_impl` | 4 |
| `generics_or_trait_bounds_not_in_crust` | 2 |
| `iterator_closure_not_in_crust` | 2 |
| `string_slice_iteration_or_ascii_fold_not_in_crust` | 2 |
| `trait_object_heap_or_error_struct_not_in_crust` | 2 |

## Pinned Rust-vs-Crust Differential Replay (`diff_results.json`)
- **Runner**: [`run_diff.py`](run_diff.py) compiles and executes [`diff_harness.rs`](diff_harness.rs) under pinned `rustc 1.85.1` (`--edition 2021 -C overflow-checks=yes`), then replays every emitted `(function, args)` vector against `generated/log_core.crust` in Crust's real parser/typechecker/interpreter (`compiler.interp.call`).
- **Comparison semantics**:
  - Value equality: exact (`u64 == u64`, `bool == bool`, `str == str`) using the documented ABI encodings above.
  - Trap equality: Rust panic (`unwrap` on `None`, bounds check, checked `u64` overflow) == `CrustTrap`.
  - Raw ABI note: In safe Rust, `Level`/`LevelFilter` values are inhabited only for `1..=5` / `0..=5`; out-of-range raw `u64` inputs in `diff_harness.rs` explicitly exercise the lowered panic/bounds-check contract.
- **Result**: **16/16 functions covered**, **200/200 vectors matched** (`189` ok + `11` trap/panic, **`0` mismatched**).

## Reproducible Commands
From the repository root (with a checkout of `rust-lang/log` at `38d4dd42bac93ebca745e1d5e935205275ae8861`):
```sh
PYTHONPATH=. python3 research/crust-anything/ca07-log/lower_log.py /path/to/rust-lang-log
PYTHONPATH=. python3 research/crust-anything/ca07-log/run_diff.py --rust-docker-image rust:1.85-slim --write
PYTHONPATH=. python3 -m unittest discover -s research/crust-anything/ca07-log -p 'test_*.py' -v
```
Or directly on a host with `rustc` installed:
```sh
PYTHONPATH=. python3 research/crust-anything/ca07-log/run_diff.py --write
```

## Artifact SHA-256 Hashes
See `receipt.json` (`artifact_sha256`) for the exact generated hashes:
- `generated/log_core.crust`: `74536a61d81e90543d9d88614ed13f47214cb5a01c77ff47cae6a827e723fe36`
- `inventory.json`: `340e74517a1e09872ddedc06aef4fdd8d06883fe075df0a0b0655955d5e9493c`
- `lower_log.py`: `42cde953081009815763105a3817baf2713e51570afd030deafb701949366f73`
- `LICENSE-MIT`: `6485b8ed310d3f0340bf1ad1f47645069ce4069dcc6bb46c7d5c6faf41de1fdb`
- `LICENSE-APACHE`: `a60eea817514531668d7e00765731449fe14d059d3249e0bc93b36de45f759f2`
- `diff_harness.rs`: `69ce17ddf41bf4827401a4c0df6a573133a6885813d825cc6890f83f8b9ef43d`
- `run_diff.py`: `b31dc837703d5c5d74602064c81b0476974b57bbaf8041c56e19293c62c83517`
- `diff_results.json`: `461b7721f38fcc6a34762d502df011fc719092a1bb530639519a07c0857e`

## Limitations & Failures
1. **Standalone pinned-semantics differential harness** (`runtime_rust_comparison: true`): replays all 16 lowered functions against pinned `rustc 1.85.1` (`--edition 2021 -C overflow-checks=yes`) with 200/200 matching vectors; does not execute `cargo test` on the full upstream crate.
2. **Source-level inventory, not HIR/MIR expanded**: macro-generated items or `cfg`-selected active subsets are not resolved via `rustc`.
3. **Pattern-guided subset lowering**: covers 16 pure `Level`/`LevelFilter` functions only; `FromStr` (ASCII case-folding over `&str`), `iter()` (closures/iterators), `Display`/`Debug`, `Metadata`/`Record`, global atomics, `kv`, and `serde` remain explicitly blocked.
4. **No formal Lean proofs** (`formally_proved: 0`).
5. **No live systems, real funds, network calls, keys, signing, or deployments** were used.

## AI-Assistance Disclosure
This contribution (inventory script, automated subset lowering, tests, differential reference harness, and documentation) was authored with AI coding-assistant support and verified locally by executing `lower_log.py` and `test_ca07.py` against Crust's real parser, typechecker, and interpreter.
