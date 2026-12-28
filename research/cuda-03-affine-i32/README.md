# CUDA-03: Reproducible PTX artifact provenance (`affine_i32`)

**Bounty:** CUDA-03 — issue [#365](https://github.com/Solizardking/Crust/issues/365) (0.25 SOL or USDC equivalent, deadline 2027-01-06)
**Contributor:** [@0xlawal](https://github.com/0xlawal)
**Upstream project:** [Solizardking/cuda-Crust](https://github.com/Solizardking/cuda-Crust) @ `42786cc8aaf83bbaa2dafc9eedb1a82eb366f88e`
**AI assistance:** disclosed per issue #365 (prepared with an OpenCode agent under the contributor's supervision; all builds and controls executed locally on the contributor's machine).

## What this is

Evidence package for a minimal benign CUDA Rust kernel built **twice from clean
checkouts** at the pinned cuda-Crust revision, proving the emitted PTX/LL
artifacts are byte-identical, with negative controls that the verifier rejects.

The kernel (`src/main.rs`):

```rust
const SCALE: i32 = 3;
const OFFSET: i32 = 7;
// out[i] = in[i].wrapping_mul(SCALE).wrapping_add(OFFSET)
```

No allocation, no atomics, no I/O. `main()` never launches the kernel
(device compile-only), so it runs on GPU-less hosts.

> **Note on repo layout:** the canonical home of this example is
> `cuda-oxide/crates/rustc-codegen-cuda/examples/affine_i32/` in
> `Solizardking/cuda-Crust` (see PR
> [cuda-Crust#5](https://github.com/Solizardking/cuda-Crust/pull/5)).
> This Crust-repo copy is the self-contained evidence package: source,
> artifacts, manifest, verifier, and raw build/control records.

## Layout

| Path | What |
|---|---|
| `src/main.rs` | original kernel + compile-only host `main()` |
| `Cargo.toml`, `Cargo.lock` | crate manifest; lock is a byte-copy of `vecadd`'s (same dep set) |
| `affine_i32.ptx` / `.ll` / `.opt.ll` | the pipeline outputs being proven (2067 / 6135 / 4386 bytes) |
| `manifest.json` | machine-readable pins: revision, toolchain, flags, hashes, arch, comparison verdict |
| `verify-artifact.ps1` | self-contained verifier (git + PowerShell only), exit 0 = PASS |
| `PROVENANCE.md` | full report: pins table, two-build method, controls, limitations, AI disclosure |
| `evidence/` | raw records: env pins, both build logs + source hashes, byte comparison, 8 control transcripts, repo-gate outputs |

## Headline results

- **Two clean builds**, separate empty `CARGO_TARGET_DIR`, `CARGO_INCREMENTAL=0`,
  both exit 0, source tree hash stable across both (`9fa91aed…d8ef413`).
- **Raw byte comparison first** (no normalization): `ALL_ARTIFACTS_BYTE_IDENTICAL`
  - `affine_i32.ptx` `b140c0f148e11db05dba8ff4bdeccfb97caafdafeaa6b06a54c6e4e334817f55`
  - `affine_i32.ll` `66e76177425cb5c72f156895014ed6b5d2b9d09a3d90c188fd6d247a9c3f4987`
  - `affine_i32.opt.ll` `cf23ff9f004c2ba85913284e42509d53df7c46df5dcc781e02f85b1d411dca42`
- **8 negative controls, all as-expected** (`evidence/controls/summary.tsv`,
  unexpected=0): changed constant → REJECT, `--arch sm_80` → REJECT,
  hand-edited PTX → REJECT; every restore → PASS.
- **Runtime: NOT RUN** — host has an Intel UHD 620 only, no NVIDIA GPU.
  Bounty terms are offline/synthetic only; device compilation is proven,
  kernel execution is explicitly out of scope.

## Verify

```powershell
# From a clean cuda-Crust checkout at 42786cc8aaf83bbaa2dafc9eedb1a82eb366f88e:
cd cuda-oxide/crates/rustc-codegen-cuda/examples/affine_i32
powershell -File verify-artifact.ps1    # exit 0 = PASS, 1 = REJECT
```

The verifier binds four claims: pinned revision in git history, source-tree
SHA-256, artifact SHA-256s, and the PTX `.target`/`.version`/`mad` line.
`evidence/controls/` shows it rejecting each mutation.

## Limitations

- No kernel execution (no NVIDIA device on this host).
- Single host: Windows 11 x86_64 only; determinism claim is scoped to the
  pinned revision + pinned toolchain + pinned flags in `manifest.json`.
- `ptxas`/cubin not produced (pipeline stops at PTX/LL by design).

## Reproducibility & pins

Full tool hashes (rustc 1.99.1, MSVC 19.44, WinSDK 10.0.26100.0, LLVM 23.1.6,
CUDA 13.3, libffi 3.8.2, cargo-oxide 0.5.0, backend DLL) are in
`evidence/env/env-pins.txt` and summarized in `PROVENANCE.md` §2.
