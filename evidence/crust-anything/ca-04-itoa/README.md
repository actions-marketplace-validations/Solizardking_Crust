# CA-04: dtolnay/itoa automatic translation (subset)

Bounty: Crust Anything CA-04 (#515), activated for Mamco1ntrg. Scope per the
issue: integer formatting and output bounds.

**AI assistance disclosure:** this contribution was produced with AI
assistance (Muse). All counts below were produced by running the commands
shown; nothing is claimed beyond what those runs checked.

## Pinned inputs

| Item | Value |
|---|---|
| Upstream | dtolnay/itoa 1.0.19 @ `9339ca99a43c550b5ee36e2afe524d1c90413461` |
| License | MIT OR Apache-2.0 (attribution: David Tolnay; no upstream code is copied into this directory — `lower.py` reads the pinned source and emits Crust) |
| Profile | x86_64-unknown-linux-gnu, target_pointer_width = 64, default features (`no-panic` off) |
| Dependencies active | none (`no-panic` is optional/off; criterion is bench-only dev-dependency, not built) |
| Crust base | `4f6951de8a3c79d874650bf3645bac8346b1a854` |
| Tools | Python 3.12.3, rustc 1.101.0 (4fe83d837 2026-12-22), cargo 1.101.0 |

Source hashes and the full per-body inventory are in `inventory.json`.
The inventory is **pinned source/template-derived, not rustc-derived**:
bodies are enumerated from the pinned source structure and macro invocation
lists, and each body records its stable source location (file, body/template
line range, macro invocation line where applicable) plus a SHA-256 of the
exact source span (template text + invocation line for macro expansions).
The pinned source was only read by `lower.py` (no build scripts or macros
executed); the differential reference builds it as a normal path dependency
in an isolated temp project, offline.

## Inventory and counts (denominator preserved)

Active function bodies on the pinned profile: **26** (macro expansions
counted per active expansion; generic `enc_16lsd` counted once). This
matches the 26 in the issue's reference count.

Translation classes are kept separate and must not be summed as full
function translations:

| Class | Bodies |
|---|---|
| **Full supported-domain body lowering** (R1) | **1 / 26** — `divmod100` |
| **Partial arithmetic projections** (R2/R3) | **14 / 26** — `Unsigned::fmt` u8/u16/u32/u64 (4) + `Sealed::write` u8/u16/u32/u64/i8/i16/i32/i64/isize/usize (10); offset arithmetic only, buffer/digit writes removed |
| Generated total (automatic, rules R1–R3 in `lower.py`) | 15 / 26 |
| Type-checked (`crustcli check itoa.crust`) | 15 / 26 (1 full + 14 partial) |
| Executable (interpreter runs the generated file) | 15 / 26 (1 full + 14 partial) |
| Runtime-tested (differential below) | 15 / 26 (1 full + 14 partial) |
| Formally proved | **0 / 26** |
| Blocked (kept in denominator) | **11 / 26** |

The 15 generated bodies lower to 24 Crust functions in `itoa.crust`
(tuple split and loop-to-recursion helpers). Only `divmod100` is a full
lowering of its supported domain; the 14 fmt/write bodies are partial
projections and are not comparable to full function translations.

Blocked reason counts: Buffer construction (MaybeUninit array) 3; generic
`Buffer::format` with unsafe pointer cast 1; u128/i128 exceeding Crust
u64 5 (write u128, write i128, fmt u128, `div_rem_1e16`, `mulhi`);
unsafe slice-to-`&str` conversion 1; `enc_16lsd` buffer writes with no
numeric return 1.

## What the lowering does and does not cover

Crust has `u64`/`bool`/`str`, recursion, and checked arithmetic, but no
arrays, pointers, tuples, shifts, or string operations beyond equality.
The automatic lowering therefore covers the **offset/output-bound
arithmetic** that decides how long the formatted string is:

- R1: `divmod100` verbatim arithmetic; `>> 19` rewritten as `/ 524288`,
  tuple return split into `divmod100_div`/`divmod100_rem`, the
  `debug_assert!(value < 10_000)` precondition rewritten as Crust `assert`.
- R2: `Unsigned::fmt` with unsafe buffer writes removed and the `while`
  quad loop rewritten as recursion; `buf.len()` and the value are explicit
  parameters. Constants (999, 10000, 9, offsets 4/2/1) are extracted from
  the source by `lower.py`, which fails closed if a pattern is absent.
- R3: `Sealed::write` offset arithmetic verbatim, with the `fmt` result
  and the sign test as explicit parameters; slice conversion removed.

**Not covered, not claimed:** the digit bytes themselves, the
`DECIMAL_PAIRS` lookup writes, `enc_16lsd`, all u128/i128 paths, and any
formal proof. No hand-ported body is counted as automatic: `itoa.crust`
is emitted by `lower.py` from the pinned source.

## Differential results (`results.json`)

Rust side formats each input with the real `itoa::Buffer` from the pinned
checkout; Crust side must reproduce `MAX_STR_LEN - len(formatted)` through
the generated offset chain. Inputs are synthetic and deterministic:
exhaustive u8/i8, boundaries (0, powers of ten ± 1, type min/max) and a
fixed-seed LCG sample for wider types.

- Offset cases: **2,591** across u8/u16/u32/u64/usize/i8/i16/i32/i64/isize
  — **0 failures**.
- `divmod100`: exhaustive over its whole precondition domain 0..10000
  against plain `/ 100` / `% 100` reference arithmetic (the function is
  private upstream) — **10,000 cases, 0 failures**.
- Arithmetic/error semantics: 4 trap cases all trap as expected —
  `divmod100_*` at the precondition boundary 10000, `fmt_offset_u64` with
  a too-small `buf_len` (checked subtraction), and `write_offset_i64`
  sign-byte underflow (checked subtraction). Rust would instead hit
  `debug_assert` / buffer overrun UB territory; Crust traps explicitly.

## Reproduce

```bash
git clone https://github.com/dtolnay/itoa && cd itoa
git checkout 9339ca99a43c550b5ee36e2afe524d1c90413461 && cd ..
python3 evidence/crust-anything/ca-04-itoa/lower.py --itoa-src ./itoa
python3 -m crustcli check evidence/crust-anything/ca-04-itoa/itoa.crust
python3 evidence/crust-anything/ca-04-itoa/differential.py --itoa-src ./itoa
```

Artifact SHA-256 (as committed): `itoa.crust`
`052ad23f960885af436cfb21ec5867d9747da52fc3c2354cb0c82f69e9d90615`,
`inventory.json`
`5d47eecd086a4ba444f375e36ebfb649c89832e8d9c3532d566aae81b25e85de`,
`lower.py`
`a4cdc37c809d5f7f89dbae142aebcae6e72aec6da1ba15bb488bbef94c072267`,
`differential.py`
`c81a0f12ab362dba043cae42c6d86956ee0570a5f84681a04971bdc0831d3b58`,
`results.json`
`5503e3d179c6c793426ab44aa231aebb38fe42d5eb0b7321204eed43fa46dde2`.

## Limits / failures

- Full-library translation is not achieved and not claimed (stretch goal):
  digit-byte production is inexpressible in current Crust.
- No formal proofs; runtime differential only.
- rustc used for the reference is 1.101.0 stable, not a pinned historical
  toolchain; itoa itself requires only Rust 1.68+ and the formatted output
  is version-independent decimal text.
- The u8 `fmt` quad loop is dead upstream (`size_of::<u8>() > 1` is false);
  the lowering preserves that by omitting the quad step for u8 only.
