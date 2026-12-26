# Third-party notices — CA-06 (rust-lang/regex)

CA-06 translates a small audited subset of **rust-lang/regex**.

- Upstream: https://github.com/rust-lang/regex
- Pinned commit: `fde4946d4a3cb367338a21493ec91ec7106a12b4` (2026-11-18)
- License: **MIT OR Apache-2.0** (dual-licensed at the user's option)

## What is reproduced here

- `harness.rs` contains **ten Rust function bodies copied verbatim** from the
  pinned tree, in modules named after their source crate
  (`regex_syntax`, `regex_automata`, `regex_lite`). Each body is taken from
  the file:line recorded in `CA-06-README.md` and `per_function_receipts.json`.
- `regex/*.crust` are generated from those same bodies by `lower.py`: the body
  text is preserved, only the syntax is lowered to Crust.
- `harness_err.rs` reuses the `div_ceil` body (same source line) for the
  error/edge harness.

No other upstream files are copied into this directory.

## License texts (unmodified copies)

The upstream root license texts are included verbatim:

| file | bytes | sha256 |
|---|---|---|
| `licenses/regex-LICENSE-MIT` | 1071 | `6485b8ed310d3f0340bf1ad1f47645069ce4069dcc6bb46c7d5c6faf41de1fdb` |
| `licenses/regex-LICENSE-APACHE` | 10847 | `a60eea817514531668d7e00765731449fe14d059d3249e0bc93b36de45f759f2` |

The MIT text carries: `Copyright (c) 2014 The Rust Project Developers`.

Source files at the pinned commit:
`https://github.com/rust-lang/regex/blob/fde4946d4a3cb367338a21493ec91ec7106a12b4/LICENSE-MIT`
and `.../LICENSE-APACHE`.
