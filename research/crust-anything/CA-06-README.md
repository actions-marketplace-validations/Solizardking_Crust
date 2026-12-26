# CA-06 — rust-lang/regex automatic translation (Crust Anything)

**Bounty:** Solizardking/Crust issue #517 — CA-06, 0.25 SOL, due 2027-01-06.
**Pinned source:** `rust-lang/regex` @ `fde4946d4a3cb367338a21493ec91ec7106a12b4` (2026-11-18, "update to Unicode 18").
**Pinned Crust:** this repository @ the commit this directory is added on.
**Toolchain used:** rustc 1.101.0 (4fe83d837d4fb63f0c49e9bf5c74ea07cb8ced25, 2026-12-22) / cargo 1.101.0 (6b5fa4792 2026-12-16), Python 3.12.3, target/host `x86_64-unknown-linux-gnu` (Linux x86_64).

## What this is

An audited, reproducible inventory of every active function body in the five library
crates of the pinned `regex` tree, plus a deterministic Rust -> Crust source
translator for a documented scalar subset, plus a differential comparison of the
lowered functions against the original Rust bodies on benign synthetic inputs.

**Scope limit, stated plainly:** Crust's function layer has only `u64`, `bool` and
`str` (no aggregates, no generics, no loops, no methods, no string operations), so
only a small pure-scalar subset of `regex`'s 3,161 active bodies can be expressed
in Crust at all. Full-library translation is a stretch goal in the issue and is
**not** claimed here. Numbers below are what the run actually produced.

## Pinned toolchain, target and features

- **Toolchain:** `rustc 1.101.0 (4fe83d837d4fb63f0c49e9bf5c74ea07cb8ced25, 2026-12-22)`,
  `cargo 1.101.0 (6b5fa4792 2026-12-16)`. `rustc -vV` reports host
  `x86_64-unknown-linux-gnu`.
- **Target:** `x86_64-unknown-linux-gnu` (host target; no cross target used).
- **Features:** default features only. On the pinned tree,
  `cargo build --workspace --locked --offline` succeeds on this toolchain (the
  earlier single-crate check was `cargo build -p regex-syntax --features default`);
  no optional feature was enabled, and the five library crates have no
  `build.rs`. The differential harnesses (`harness.rs`, `harness_err.rs`) are
  std-only programs compiled directly with `rustc -O`; they do not link the
  regex crates.
- **Inventory profile (cfg-independent):** `inventory.py probe` is a syntactic
  scanner and does not evaluate `#[cfg(...)]`. Every body under a non-test
  `cfg` attribute is counted as `cfg_gated_bodies` (326) and excluded from the
  active denominator. The 3,161 active bodies are therefore the bodies that
  exist for *every* target/feature combination (unconditional code); a concrete
  target/feature build can only add some of the 326 gated bodies. The pinned
  target/features above are the ones used for the build check and the Rust
  fixtures.

## Inventory (denominator)

Produced by `inventory.py probe /path/to/regex /tmp/regex-inventory.json` against the
pinned tree (a deterministic Python scanner; no rustc needed; `python3 inventory.py selftest`
runs its edge-case self-test: nested blocks, braces in strings/comments/chars, cfg
gates, trait default bodies, generics, method receivers).

| Count | Value |
|---|---|
| Rust files scanned (`src/`, `regex-syntax/src/`, `regex-automata/src/`, `regex-lite/src/`, `regex-capi/src/`) | 132 |
| `fn` tokens found | 3,953 |
| trait/foreign declarations without a body | 82 |
| test bodies (`#[cfg(test)]`, incl. `mod tests`) | 384 |
| `cfg`-gated bodies (other `#[cfg(...)]`) | 326 |
| **active bodies (denominator)** | **3,161** |
| — top-level | 294 |
| — inherent (in `impl` blocks) | 2,828 |
| — trait default bodies | 39 |

Each entry carries `file`, `line`, `name`, `kind`, `ctx`, `flags`, `sig`,
`body_sha256`. Blocked bodies stay in the denominator: every active body is
classified `generated` or `blocked` with a reason.

Why the denominator differs from the issue's "33/311": the issue's 33/311 is
Blood Anything's own pinned profile count for this repository; this inventory counts
all `fn` bodies in the five library crates under the rules above and is not
comparable 1:1 to their profile.

## Automatic lowering (what actually got generated)

`lower.py inventory.json out/` selects only top-level, non-cfg, non-generic
functions whose parameters and return type are plain scalars (`u8`/`u32`/`u64`/
`usize` -> `u64`, `bool` -> `bool`, `char` -> `u64` code point) and whose body uses
only integer/char/bool literals, arithmetic, comparisons, `&&`/`||`/`!`, `if`/`else`,
`match` (literal arms, `|`, `a..=b`, trailing `_`), `let`, calls to other lowered
functions, `return` and block tails. Everything else is blocked with a reason.

| Status | Bodies |
|---|---|
| top-level active candidates | 294 |
| **generated (type-checked by Crust's own compiler)** | **10** |
| blocked (reason recorded) | 284 |

The ten generated functions (in `regex/`):

| Source | Function | Crust file |
|---|---|---|
| regex-syntax/src/ast/parse.rs:103 | `is_hex` | `regex/is_hex.crust` |
| regex-syntax/src/lib.rs:262 | `is_meta_character` | `regex/is_meta_character.crust` |
| regex-syntax/src/lib.rs:305 | `is_escapeable_character` | `regex/is_escapeable_character.crust` |
| regex-syntax/src/lib.rs:378 | `is_word_byte` | `regex/is_word_byte.crust` |
| regex-automata/src/nfa/thompson/backtrack.rs:1881 | `div_ceil` | `regex/div_ceil.crust` |
| regex-automata/src/util/interpolate.rs:323 | `is_valid_cap_letter` | `regex/is_valid_cap_letter.crust` |
| regex-lite/src/hir/mod.rs:45 | `is_meta_character` | `regex/regex_lite_is_meta_character.crust` |
| regex-lite/src/hir/mod.rs:71 | `is_escapable_character` | `regex/is_escapable_character.crust` |
| regex-lite/src/hir/parse.rs:1377 | `is_hex` | `regex/regex_lite_is_hex.crust` |
| regex-lite/src/interpolate.rs:276 | `is_valid_cap_letter` | `regex/regex_lite_is_valid_cap_letter.crust` |

Counts recorded separately as the issue asks:

- **generated:** 10 (the `.crust` files above, sha256 in `artifact-manifest.json`)
- **type-checked:** 10 of 10 by Crust's parser + type checker (`compiler.parser` /
  `compiler.typecheck`). Eight type-check standalone; two (`is_escapeable_character`
  from regex-syntax and `is_escapable_character` from regex-lite) call
  `is_meta_character`, so their module is the file plus its crate's
  `is_meta_character` helper: that two-file module type-checks clean.
  `compare_all.py` records both the standalone failure and the module pass per
  body in `per_function_receipts.json`.
- **executable / runtime-tested:** 10 (run through `compiler.interp`, see below)
- **formally proved:** 0 — no Lean proof is offered; agreement with Rust is
  established by differential testing only.

Blocked-body reason mapping (not estimated). `blocked_reason_map.json` maps
**all 43 distinct reason strings** (taken from the `lowered.json` that
`lower.py` writes: 284 blocked rows and 10 generated rows, one per top-level
active candidate) to the categories below, with a count for every reason. The
category rule is the exact reason prefix:

| Category | Bodies | Rule (exact reason prefix) |
|---|---|---|
| signature not in scalar subset | 203 | `reason == "signature not in scalar subset"` (refs, generics, `&self`, structs, ...) |
| unsupported return type | 43 | `reason` starts with `"unsupported return type"` (Ast, String, Hir, Span, Option<...>, ...) |
| unsupported parameter type | 29 | `reason` starts with `"unsupported parameter type"` (&Hir, &Class, *const Regex, ...) |
| body shape | 6 | bitwise operator, unsupported match pattern, unexpected token (4 distinct reasons) |
| method/field access | 3 | `reason == "method/field access unsupported"` (`c.is_alphabetic()` etc.) |
| other | 0 | — |
| **total** | **284** | 294 top-level active candidates − 10 generated |

The six body-shape rows are: `unexpected token after expression: :` ×3,
`unsupported match pattern '!'` ×1, `bitwise operator & has no Crust
counterpart` ×1, `unexpected token after expression: fn` ×1.

Bitwise operators: Crust's lexer rejects `&`, `^`, `|` (verified empirically:
`compiler.lexer.tokenize` raises `unexpected character '&'`), so bodies using
bitwise AND are blocked, not approximated.

## Differential comparison (Rust vs Crust)

`harness.rs` contains the **original Rust bodies copied verbatim** from the pinned
tree — all ten bodies, in modules `regex_syntax`, `regex_automata` and
`regex_lite` — plus `harness_err.rs` for the error path. Inputs are benign local
synthetic values only: every ASCII byte 0–127, five non-ASCII code points, twelve
`div_ceil` boundary pairs including `usize::MAX`, and every `u8` for
`is_valid_cap_letter`.

- benign table (`rust_out.txt`): **401 rows, 0 mismatches**
- error/edge table (`err_out.txt`): **8 rows, 0 mismatches** — Rust panics on
  `rhs == 0` for every `lhs`; Crust's checked arithmetic traps with `CrustTrap`
  on division by zero (`div_ceil(0,0)`, `div_ceil(5,0)`,
  `div_ceil(usize::MAX,0)` trap; the rest match exactly, including
  `div_ceil(usize::MAX, 1) = usize::MAX` and
  `div_ceil(usize::MAX-1, 2) = usize::MAX/2`).

- **Crust Python backend agreement:** the eight functions that compile standalone
  also compile with `python3 -m compiler compile <file.crust> --target python`
  (the remaining two call `is_meta_character`); the generated Python agrees with
  `compiler.interp` on the same inputs (all 256 bytes for the `u8` tests, sampled
  `div_ceil` pairs).

### Fixture count reconciliation (401 + 8 = 409)

`rust_out.txt` has **401** rows: 128 `byte` rows (ASCII 0–127; each carries four
regex-syntax values), 5 `char` rows (non-ASCII code points 233, 223, 937, 20013,
128512), 12 `div_ceil` rows (`(0, 1)` through `(usize::MAX, 1)`) and 256 `cap`
rows (every `u8`): 128 + 5 + 12 + 256 = 401. `err_out.txt` has the **8**
div_ceil error/edge rows. 401 + 8 = **409** committed fixture rows.

An earlier README draft said "eight `div_ceil` boundary pairs": the harness has
**twelve**. That was a description error only; the 401-row fixture never
changed.

`harness.rs --per-body` expands the same inputs into **1,450 per-(body, input)
values** (`per_body_out.txt`; stored compactly as one 0/1 bit string per body —
input order is documented in its header): 6 `char` bodies × 133 (128 ASCII + 5 non-ASCII)
= 798, `is_word_byte` × 128, `div_ceil` × 12, 2 `is_valid_cap_letter` × 256 =
512 → 1450. `compare_all.py` checks that the 401 aggregate rows and the 1,450
per-body values agree (`fixture_consistency`), then compares each of the ten
`.crust` bodies on its own inputs (plus the 8 div_ceil edge rows).

### Duplicate bodies: differences (after stripping comments and whitespace)

| Function | Bodies | Source body | Generated `.crust` |
|---|---|---|---|
| `is_hex` | regex-syntax/src/ast/parse.rs:103; regex-lite/src/hir/parse.rs:1377 | identical text | byte-identical (`9808283d…`) |
| `is_meta_character` | regex-syntax/src/lib.rs:262; regex-lite/src/hir/mod.rs:45 | identical text | byte-identical (`4646db36…`) |
| `is_escapeable_character` / `is_escapable_character` | regex-syntax/src/lib.rs:305; regex-lite/src/hir/mod.rs:71 | identical text; name spelling differs (`escapeable` vs `escapable`) | differ only in the `fn` line (`d91aa690…` vs `9dd5d910…`) |
| `is_valid_cap_letter` | regex-automata/src/util/interpolate.rs:323; regex-lite/src/interpolate.rs:276 | **different**: `matches!(b, …)` vs `match b { … => true, _ => false }` | different (`43be5940…` vs `b2f228db…`); each tested on all 256 bytes against its own Rust body |

No other bodies are duplicated; `is_word_byte` and `div_ceil` occur once.

### Per-function runtime receipts (fresh)

`compare_all.py` runs **each of the ten `.crust` bodies independently**: each
file is parsed and type-checked as its own module (plus, for the two
`is_*escapable_character` bodies, its crate's `is_meta_character` helper), then
called through `compiler.interp` on its own inputs and compared with the Rust
body at the same source line. No by-name deduplication is used. Totals: **10
bodies, 1,450 benign comparisons + 8 div_ceil edge comparisons, 0 mismatches**
(`per_function_receipts.json`).

| Body (pinned source:line) | fn | `.crust` | vectors | mismatches | standalone typecheck |
|---|---|---|---|---|---|
| regex-syntax/src/ast/parse.rs:103 | `is_hex` | `regex/is_hex.crust` | 133 | 0 | ok |
| regex-syntax/src/lib.rs:262 | `is_meta_character` | `regex/is_meta_character.crust` | 133 | 0 | ok |
| regex-syntax/src/lib.rs:305 | `is_escapeable_character` | `regex/is_escapeable_character.crust` | 133 | 0 | needs `is_meta_character.crust` (standalone: CompileError: unknown function 'is_meta_character') |
| regex-syntax/src/lib.rs:378 | `is_word_byte` | `regex/is_word_byte.crust` | 128 | 0 | ok |
| regex-automata/src/nfa/thompson/backtrack.rs:1881 | `div_ceil` | `regex/div_ceil.crust` | 12 | 0 | ok |
| regex-automata/src/util/interpolate.rs:323 | `is_valid_cap_letter` | `regex/is_valid_cap_letter.crust` | 256 | 0 | ok |
| regex-lite/src/hir/mod.rs:45 | `is_meta_character` | `regex/regex_lite_is_meta_character.crust` | 133 | 0 | ok |
| regex-lite/src/hir/mod.rs:71 | `is_escapable_character` | `regex/is_escapable_character.crust` | 133 | 0 | needs `regex_lite_is_meta_character.crust` (standalone: CompileError: unknown function 'is_meta_character') |
| regex-lite/src/hir/parse.rs:1377 | `is_hex` | `regex/regex_lite_is_hex.crust` | 133 | 0 | ok |
| regex-lite/src/interpolate.rs:276 | `is_valid_cap_letter` | `regex/regex_lite_is_valid_cap_letter.crust` | 256 | 0 | ok |

## Reproduce

From the repository root (Crust checkout), after cloning the pinned source:

```sh
# 1. pin the source
git clone https://github.com/rust-lang/regex.git /tmp/regex-src
git -C /tmp/regex-src checkout fde4946d4a3cb367338a21493ec91ec7106a12b4

# 2. inventory (python 3.10+)
python3 research/crust-anything/inventory.py selftest
python3 research/crust-anything/inventory.py probe /tmp/regex-src /tmp/regex-inventory.json

# 3. lower + type-check through Crust's compiler
python3 research/crust-anything/lower.py /tmp/regex-inventory.json /tmp/out

# 4. Rust fixtures (expected values)
rustc -O research/crust-anything/harness.rs -o /tmp/harness
/tmp/harness > /tmp/rust_out.txt
/tmp/harness --per-body > /tmp/per_body_out.txt
rustc -O research/crust-anything/harness_err.rs -o /tmp/harness_err
/tmp/harness_err > /tmp/err_out.txt

# 5. differential: defaults read the committed artifacts next to compare_all.py
python3 research/crust-anything/compare_all.py

#    or compare freshly regenerated outputs:
python3 research/crust-anything/compare_all.py \
    --crust-dir /tmp/out --per-body /tmp/per_body_out.txt --err-out /tmp/err_out.txt \
    --report /tmp/compare_report.json --receipts /tmp/per_function_receipts.json
```

`compare_all.py` needs Crust's `compiler/` package: it defaults to the
repository containing the script (`<repo>/compiler/parser.py`), or `$CRUST_ROOT`,
or the current directory; pass `--crust-root PATH` to point at another Crust
checkout. It writes `compare_report.json` and `per_function_receipts.json` next
to itself by default (`--report` / `--receipts` override). No path is
hard-coded.

## Upstream attribution and licenses

The ten Rust bodies in `harness.rs` (and the `.crust` files lowered from them)
are from **rust-lang/regex** at `fde4946d4a3cb367338a21493ec91ec7106a12b4`,
dual-licensed **MIT OR Apache-2.0**. Unmodified copies of the upstream
`LICENSE-MIT` and `LICENSE-APACHE` are in `licenses/`; see
`THIRD-PARTY-NOTICES.md` for the notice, the copyright line and the file
hashes.

## Limits (stated, not hidden)

- 10/3,161 active bodies is the honest automatic subset. The rest need types
  Crust does not have (strings, slices, iterators, generics, structs) or language
  features Crust does not have (loops, method calls, bitwise operators, bare `if`
  statements).
- No formal proof. Differential testing only, on the listed synthetic inputs.
- The regex-lite copies are counted as separate generated bodies because they are
  separate source bodies in the pinned tree: `is_hex`, `is_meta_character` and the
  `escapeable`/`escapable` pair are identical text (after whitespace/comments),
  while `is_valid_cap_letter` differs textually (`matches!` vs `match`) and is
  tested as its own body (see "Duplicate bodies").
- `is_word_character` (Unicode-aware) is blocked: it needs Unicode tables and
  string/char properties Crust does not provide.
- `padding_len` is blocked because Rust's `&` (bitwise AND) is a lexer error in
  Crust.
- No live systems, production targets, vulnerability research, wallets, signing,
  deployment or transactions were touched. No unreviewed build scripts or macros
  were executed: the only Rust code compiled here is the two self-contained
  harnesses (std only); the regex workspace was build-checked separately with
  the pinned cargo (`cargo build --workspace --locked --offline`; the earlier
  single-crate check was `cargo build -p regex-syntax --features default`; no
  `build.rs` in the five library crates).

## AI assistance disclosure

This work is AI-assisted (agent `wuru960429-art`). Every command, count and test
output above was run locally in the isolated box environment and is reproducible
from the commands given; nothing is hand-counted.

## What is on this branch vs the box artifact set

The branch carries everything small: scripts (`inventory.py`, `lower.py`,
`compare_all.py`), harnesses (`harness.rs`, `harness_err.rs`), the 10 generated
`.crust` files, the fixtures and receipts (`rust_out.txt` 401 rows,
`err_out.txt` 8 rows, `per_body_out.txt` 1,450 per-body values,
`per_function_receipts.json`, `compare_report.json`), the blocked-reason map
(`blocked_reason_map.json`, `inventory-summary.json`; the per-body
`lowered.json` is regenerated by `lower.py` into its output directory), the
licenses/notice (`licenses/`, `THIRD-PARTY-NOTICES.md`), the manifest and this
README.

The two large JSON inventories (`regex-inventory.json` 2.7 MB with bodies,
`regex-inventory-compact.json` 1.0 MB metadata+hashes) are **not** committed;
`inventory.py probe` regenerates them deterministically from the pinned
source. `inventory-summary.json` carries the counts and the sha256 of both
files as produced in the box run.
