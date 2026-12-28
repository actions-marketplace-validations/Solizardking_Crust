# CV-02: Crust-native portable host interface and reproducibility

Extends the fictional record-count host interface from [`Solizardking/lean-solana-client` PR #45](https://github.com/Solizardking/lean-solana-client/pull/45) (`5d3054ff84ebf8308fac119904db0b8a641b92ff`, **MIT** license) with a bounded fictional record-processing interface written in genuine `.crust` source, compiled through Crust's built-in Python and checked Rust backends into native `x86_64` Linux executables (`O0` and `O3`), verified across five backends, and accompanied by live-probed unsupported compiler capabilities, malformed CLI controls, source mutation checks, artifact sizes, and reproducible throughput measurements.

All existing files in `research/crust-client/` (including `CV-01` under `state-storage/`) and upstream PR #45 are preserved untouched.

> **Scope notice:** Strictly local, fictional `u64` record-processing research. No Solana shreds, accounts, transactions, validator runtime, consensus, networking, signing, wallet material, deployment, or mainnet scope.

## Pinned sources and licenses

| Source | Revision / Pin | License |
| --- | --- | --- |
| `Solizardking/Crust` base | `2bc916427165488a74dd3aa5fd510d02e6389a5a` | Apache-2.0 |
| `compiler_sha256()` | `b1eef74c507092b239e5efc691868be360a9d2f5381a7f3ec807530655e41583` *(exact match to PR #45)* | Apache-2.0 |
| `Solizardking/lean-solana-client` PR #45 | `5d3054ff84ebf8308fac119904db0b8a641b92ff` | MIT |
| `python3` | `3.12.16` | — |
| `rustc` | `rustc 1.100.0 (0ef1bc386 2026-11-09)` (`x86_64-unknown-linux-gnu`) | Apache-2.0 / MIT |

Preserved PR #45 upstream file SHA-256 digests (consistency/integrity digests only, **not** authentication):

| Upstream file | SHA-256 |
| --- | --- |
| `research/crust-integration/batch_summary.crust` | `f36ef54596140ceb1afb3870560616ef48bb0c8ccc0a2a6b6e58900bae1794e5` |
| `research/crust-integration/replay.py` | `a101ebf7af4c613414551daa2c8534d18ef05c7ef4c3fc38e00f99b41e3668a4` |
| `research/crust-integration/receipt.json` | `72ed025e656c8e0aa6bded47332cb1725b0a8bf00c83ae45ffa2e081cb8c3ce9` |
| `research/crust-integration/host_feasibility.py` | `9f3bbd02aec0bf7e3851eddc3ea42dd864996e6dd4ea3ccb5a81b89208718a52` |
| `research/crust-integration/host-receipt.json` | `3694852a224bb89ddb1cccc73175d23387a747130e49f042da73837f13844d9f` |
| `research/crust-integration/client.c` | `a28ef1bb0f87466aa5d9bd7450bae096adc386d7517b56e521d614b855f59e8f` |
| `research/crust-integration/build_client.py` | `3a508b1aba3b4bb93cd6d9b0198c705b859bb6d1cd58f03ec194ecbbf638cfc7` |
| `research/crust-integration/client-receipt.json` | `913bcd3c8ee4f567c117e81a1573ba987aca7aa313d9cf684358a78e2786b061` |
| `research/crust-integration/client_smoke.py` | `caeeba3cce55a02d0cff096f3bfa09300814d36bac4aa47031ab553ac5dade9a` |
| `research/crust-integration/README.md` | `4fdd822735e6bf993aaeae852b237e7242996a73b56f9e4eef53e9a72184cd7b` |
| `LICENSE` | `214c1a1e9f511ddce72c14cca2404fde23d74204f1558ca9df29bdfd902aa027` |

*Note:* Upstream PR #45 also references an isolated LLVM host emitter template from Crust draft [PR #500](https://github.com/Solizardking/Crust/pull/500) (`73fa9fd5b8a0aecea1f52ca8fbb7a23b86437633`). That emitter is **not** downloaded or required here; this replay uses only backends built directly into `Solizardking/Crust` `main` (`compiler.interp`, `./crust compile --target python`, and `compiler.codegen_rust.generate_rust`).

## Reproduce offline

From the repository root (requires Python 3.12+ and `rustc` on `PATH`; zero network calls):

```sh
python3 -B research/crust-client/host-interface/replay_host.py
```

To regenerate `receipt.json` and also run the throughput benchmark:

```sh
python3 -B research/crust-client/host-interface/replay_host.py --write-receipt --bench
```

Two consecutive local runs produced byte-identical `receipt.json` (`SHA-256: a9553e9d70de373cc7b481e28420c2d67cc815d81858bd001abc3c013391d936`). Wall-clock timings are intentionally excluded from `receipt.json` so the receipt remains deterministic across runs.

## What is modeled

- **`record_processor.crust`** (genuine native `.crust` source):
  - Preserves PR #45's `remaining_records`, `batch_complete`, and `count_agrees` functions with exact parity.
  - Adds bounded fictional record validation (`schema_ok`, `kind_ok`, `slot_monotonic`, `batch_is_consistent`, `classify_record`) returning explicit status codes `0` (accept), `1` (bad schema), `2` (unsupported kind), `3` (invalid length), `4` (synthetic slot regression), `5` (record capacity full), `6` (byte capacity full), and `7` (inconsistent prior batch state).
  - Adds overflow-safe state transitions (`next_accepted`, `next_rejected`, `next_bytes_used`, `remaining_bytes`, `batch_remaining_records`, `next_slot`) and a non-cryptographic rolling checksum (`checksum_step`, mod prime `4294967291`, inputs reduced before multiply/add so `U64_MAX` cannot trap).
- **`host_cli.rs`** (thin Rust CLI wrapper):
  - Delegates every calculation directly to `crust_mod::*` generated by `compiler/codegen_rust.py` and fails closed on `None` (Crust trap).
  - Provides `summary`, `counts`, `step`, `batch` (stdin streaming), and `bench N` subcommands.
  - Strictly validates ASCII decimal `u64` inputs and exits `2` on malformed input.

## Verification results

| Check | Result |
| --- | --- |
| `crust check record_processor.crust` | PASS |
| PR #45 baseline parity (5 backends) | `3,825` cases / `15,300` comparisons, **`0` mismatches**, exact `fixture_sha256` match (`14fc6f4c2d5bf8e15c488ab6245bb7711132619d106af7670a24e5bc75689f67`) |
| Extended corpus parity (5 backends) | `4,026` cases (`26` explicit boundary/`U64_MAX` + `250` batches × `16` steps) / `16,104` comparisons, **`0` mismatches** (`fixture_sha256: b536b997053173f71ca018fcb2d3dd034db06fbec3fd30e7aa80fcbf4ad96fb4`) |
| Rejection/accept code coverage (`0..7`) | `0`: 1329, `1`: 262, `2`: 247, `3`: 240, `4`: 196, `5`: 383, `6`: 445, `7`: 924 |
| Total backend/reference comparisons | **`31,404`**, **`0` mismatches** |
| Single-call CLI smoke checks | `3/3` PASS (`summary`, `counts`, `step`) |
| Malformed CLI inputs rejected (exit `2`) | `10/10` PASS |
| Single-token source mutations caught | `4/4` PASS (`schema_version_check`, `kind_upper_bound`, `slot_monotonic_op`, `accept_byte_guard`) |
| Deterministic Python & Rust codegen | PASS (2 consecutive emissions byte-identical) |
| Deterministic native Rust ELF rebuilds (`O0`, `O3`) | PASS (`--remap-path-prefix`, `-Cdebuginfo=0`, 2 builds byte-identical) |

The five compared backends are: independent Python reference oracle, Crust interpreter (`compiler.interp`), Crust-emitted Python (`./crust compile --target python`), native `x86_64` Rust ELF (`-Copt-level=0`), and native `x86_64` Rust ELF (`-Copt-level=3`).

## Artifact sizes

| Artifact | Bytes | Stripped bytes | Deterministic repeat | SHA-256 |
| --- | ---: | ---: | --- | --- |
| `record_processor.crust` | 4,608 | — | — | `23166370eb412074c1c8f7dbfa9b07afd13dc897678126a42e6f9f2afffea008` |
| `host_cli.rs` | 10,307 | — | — | `6de7f0e7cf110ddc4aa0d9149600364412042ec75e94d07cf701abc3c6435cd4` |
| Generated Python (`--target python`) | 5,922 | — | `true` | `35b4aeab62a06a3e009c70c52a25dd5aa87dbdcd34187fd8c8025f480f0f97c3` |
| Generated Rust (`codegen_rust.py`) | 4,112 | — | `true` | `6fab31a444d7b7120cdda69ad7458705df1384b44157415aec6cfd2352001428` |
| Native Rust CLI (`-Copt-level=0`) | 4,642,432 | 439,432 | `true` | `3cea4b59dfa9d030777c6678558d28014e549d1e2c5bea93e797aae846f3898a` |
| Native Rust CLI (`-Copt-level=3`) | 4,568,400 | 394,592 | `true` | `2869c895a44263d2ee6b1a268957aa04ddd18add3a8a740f92566039e5766414` |

*Size caveat:* Native Rust CLI binaries include the Rust standard library and CLI I/O runtime, so their sizes are **not** comparable to PR #45's 672-byte relocatable LLVM `.o` object or Solana sBPF compute units.

## Throughput benchmark (separate from `receipt.json`)

Measured locally via `replay_host.py --bench` on `Linux-6.18.65-x86_64-with-glibc2.39` (`Intel(R) Xeon(R) CPU @ 2.00GHz`, 4 vCPUs): **200,000** synthetic records per run, **5,000**-record warm-up excluded, **median of 5 runs**. All four backends converged to the identical final state `[42, 22, 17696, 131239, 3968486929]` (`accepted`, `rejected`, `bytes_used`, `prev_slot`, `tag`).

| Backend | Median elapsed (ms) | Min–Max (ms) | Median records/sec |
| --- | ---: | ---: | ---: |
| Crust-emitted Python | 875.262 | 865.345–889.139 | 228,503 |
| Python reference | 541.417 | 535.582–546.829 | 369,401 |
| Native Rust CLI (`O0`, via `codegen_rust.py`) | 64.691 | 63.589–74.360 | 3,091,609 |
| Native Rust CLI (`O3`, via `codegen_rust.py`) | 3.685 | 3.613–4.212 | 54,272,597 |

*Method caveat:* Native Rust runs measure the internal `bench` loop inside the compiled binary (excluding process spawn/stdin serialization), matching the Python in-process loop timing. This measures host CPU bookkeeping throughput only — **not** Solana network TPS, validator ingestion speed, or sBPF CU.

## Live-probed unsupported compiler capabilities

Each item below was tested directly against the pinned Crust compiler (`b1eef74c…`) in `replay_host.py` and rejected at the stage shown:

| Capability | Stage | Observed error (truncated) |
| --- | --- | --- |
| `struct_declaration` | `parse` | `expected 'policy' or 'fn' declaration, found 'struct'` |
| `enum_declaration` | `parse` | `expected 'policy' or 'fn' declaration, found 'enum'` |
| `for_loop` | `parse` | `expected '}', found 'i'` |
| `while_loop` | `parse` | `expected '}', found 'x'` |
| `mutable_binding` | `parse` | `expected '=', found 'y'` |
| `signed_i64_type` | `typecheck` | `unknown type 'i64' (expected one of ['bool', 'str', 'u64'])` |
| `native_u128_type` | `typecheck` | `unknown type 'u128' (expected one of ['bool', 'str', 'u64'])` |
| `string_in_rust_codegen` | `codegen_rust` | `Rust generation does not support type str` |
| `if_without_else_in_rust_codegen` | `typecheck` | `if expression requires an else branch (only a statement-position if whose block returns may omit else)` |
| `cli_target_x86_64` | `crust_cli` | `invalid choice: 'x86_64'` |
| `cli_target_llvm` | `crust_cli` | `invalid choice: 'llvm'` |

## Explicit limitations

- **Fictional offline scope:** Synthetic `u64` record bookkeeping only. No Solana shreds, accounts, transactions, validator runtime, consensus, networking, signing, wallet material, deployment, or live protocol support claim.
- **No formal proof run here:** Neither `z3-solver` (Crust proofs / `verify/programs.py`) nor Lean 4 (`lean`) is installed on this host. Verification here is differential testing across five backends plus malformed CLI and mutation controls — **not** a Z3/Crust proof over all inputs, **not** a Lean kernel proof, and **not** a security audit.
- **Digest boundary:** All SHA-256 hashes and `checksum_step` rolling checksums are **consistency/integrity digests only, NOT cryptographic authentication** (no signatures, MAC, or signer identity).
- **Slot boundary:** `slot_monotonic` checks synthetic `slot >= prev_slot` only; it does not model a real validator slot clock, leader schedule, or fork choice.
- **Compiler target boundary:** Native `x86_64` binaries are compiled from `compiler/codegen_rust.py` output via `rustc` (not via a built-in `./crust compile --target x86_64` or LLVM backend). Binary SHA-256s depend on the pinned `rustc` version and target triple; source/codegen/fixture digests are portable across toolchains.

## AI-assistance disclosure

Prepared with **Antigravity** AI assistance and reviewed by contributor `webski101`. This is not a Crust Bot session.
