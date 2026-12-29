# BOT-06: typed byte labels — a beginner offline learning guide

A short, fully offline learning flow for Crust's typed fixed byte arrays
(`[u8; N]`), built around one original fictional three-byte label. It is
not a network message, account layout, or protocol encoding, and it uses
no live tools, credentials, funds, transactions, deployment, advice, or
trading signals.

Pinned sources (accessed 2026-12-29):

- Host feature, PR #1033 "M1: typed fixed byte arrays in Crust grammar
  and host lowering", merge commit
  `1c1123863810c5d9bf85380430d35f7efec25607`. Function-module `[u8; N]`
  for N in 1–64, literal construction and indexed reads, in the grammar,
  AST, checker, typed IR, interpreter, generated Python, and generated
  Rust host lowering. It explicitly disallows the feature in
  program/sBPF and spec/Lean grammar.
- Instruction-local sBPF correspondence, PR #1036 "M3: actual typed
  byte-array instruction and exact sBPF correspondence", merge commit
  `06ecbc76a315c1c45dee950e452594600ba4b461` (see the scope table — that
  result is narrower and different from this guide).

## One-shot setup

From a checkout of this repository, at its root, with Python 3 only —
nothing to install, no network:

```sh
python3 -B -m compiler check research/bot06-typed-data-guide/byte_label.crust
PYTHONPATH=. python3 -B research/bot06-typed-data-guide/check.py
PYTHONPATH=. python3 -B -m unittest discover -s research/bot06-typed-data-guide -v
```

Expected: the check prints `.../byte_label.crust: ok`, the offline check
ends with `BOT-06 offline check: PASS`, and the tests pass (3 tests).

## The exercises

All examples live in `byte_label.crust`. A `[u8; 3]` value is exactly
three bytes, each 0–255; the width is part of the type, so the compiler
rejects a two-byte literal where three are declared.

### Exercise 1 — build a label

```crust
fn label(a: u64, b: u64, c: u64) -> [u8; 3] { [a, b, c] }
```

```
label(7, 0, 255)  ->  (7, 0, 255)
```

Try it: what should `label(1, 2, 3)` give? (Answer: `(1, 2, 3)`.)
What happens with `label(256, 0, 1)`? 256 is not a byte, so both host
backends trap at runtime with `invalid fixed byte array` — the check
verifies this refusal instead of letting it wrap silently.

### Exercise 2 — read one byte back

```crust
fn pick(label_value: [u8; 3], i: u64) -> u64 { label_value[i] }
```

```
pick((7, 0, 255), 2)  ->  255
```

Indices are 0-based and checked: `pick((7, 0, 255), 3)` traps with
`byte index out of bounds` on both host backends.

### Exercise 3 — compare labels

```crust
fn same(a: [u8; 3], b: [u8; 3]) -> bool { a == b }
```

```
same((7, 0, 255), (7, 0, 255))  ->  True
```

### Exercise 4 — build and read in one step

```crust
fn first(a: u64, b: u64, c: u64) -> u64 { label(a, b, c)[0] }
fn last(a: u64, b: u64, c: u64) -> u64 { label(a, b, c)[2] }
```

```
first(7, 0, 255)  ->  7
last(7, 0, 255)  ->  255
```

### Exercise 5 — refusals are part of the lesson

Each of these is rejected at compile time; the check asserts all four:

- wrong width: `fn f() -> [u8; 3] { [1, 2] }`
- byte literal too large: `fn f() -> [u8; 2] { [1, 256] }`
- length below range: `fn f() -> [u8; 0] { [] }`
- length above range: `fn f(a: [u8; 65]) -> u64 { a[0] }`

Lengths 1 and 64 — the ends of the documented host range — are exercised
positively in the check.

## Scope: host vs sBPF vs model proof

Do not blur these three. This guide only demonstrates the first row.

| Layer | What it covers | What it does not cover |
| --- | --- | --- |
| Host (this guide) | `[u8; N]` (1–64) in function modules: literals, indexed reads, equality; interpreter and generated Python agree with an independent reference here (generated Rust host lowering exists in #1033 but was not replayed for this guide — no `rustc` in the authoring environment) | Programs, accounts, sBPF execution, deployment, any on-chain claim |
| sBPF (#1036) | One instruction-local shape: immutable literal `[u8; 2]` binding plus scalar indexed reads in the ordinary non-optimized backend, with an exact source-to-compiled-byte correspondence (Z3, 592-byte ELF) and local VM cases for that fixture | Array arguments/account fields, array-returning calls, equality, other lengths as proved fixtures, standalone/fast/optimized programs, a compiler-wide proof, loader or chain assurance |
| Model proof | Nothing here. The host feature is outside the spec/Lean grammar (#1033), and #1036 is a correspondence result for one program, not a Lean theorem about byte arrays in general | Any claim that these exercises are formally verified |

So: passing this guide's check shows the host examples behave as
documented on two host backends. It says nothing about sBPF execution of
your own program, and it is not a proof.

## Evidence

`check.py` compares the interpreter and generated Python against an
independent reference: 4,096 exercise comparisons (every first-byte value
0–255 across all exercises), 134 boundary comparisons at lengths 1 and
64, 4 compile-time refusals, and 4 runtime traps (2 cases × 2 backends).
`receipt.json` records the pins, counts, not-run legs, and file hashes;
`SHA256SUMS` covers every file in this directory. Regenerate both with:

```sh
PYTHONPATH=. python3 -B research/bot06-typed-data-guide/check.py --write-receipt
cd research/bot06-typed-data-guide && sha256sum -c SHA256SUMS
```

Pass / fail / not-run, honestly:

- Pass: compiler check, offline check, 3 guide tests, hash verification.
- Fail: none.
- Not run: generated Rust host replay (no `rustc` here); sBPF program
  build or VM execution (host guide only — see #1036); Lean/model proof
  (outside spec grammar); a live Crust Bot session (not required by
  #1038, and no bot run is claimed); repo-wide test suite (additive
  package only).

AI assistance (Muse) was used to prepare this guide and is disclosed;
all examples are original and fictional.
