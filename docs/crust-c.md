# Crust-C: what is supported and how it is tested

Crust-C models a small set of C11 integer code. Anything outside the set is
refused with a line and column. This page covers the integer rules. The
[swap-quote example](../fixtures/crust-c/swap_quote/README.md) shows a proof.

## Support matrix

Proofs and the interpreter use a fixed model. GCC runs use one target,
x86-64 Linux with 64-bit `long`. The model does not depend on that choice
because `long`, `int`, `short` and `char` are refused.

| Area | Accepted | Refused or undefined |
| --- | --- | --- |
| Characters | ASCII code. Other text in comments | A backslash or `??` anywhere, even in a comment, control characters, invisible direction marks |
| Types | `uint8_t` to `uint64_t`, `int32_t`, `int64_t`, `unsigned __int128` | `int`, `long`, `char`, `short`, `int8_t`, `int16_t`, floats, pointers, structs |
| Literals | Decimal and `0x`. No suffix is `int32_t`, or `int64_t` if larger. `u` is 32-bit, `ll` and `ull` are 64-bit | Octal, binary, and any single `l` suffix |
| Promotion | `uint8_t` and `uint16_t` become `int32_t` before arithmetic and shifts | |
| Mixed types | Two unsigned widths, or signed with an unsigned type at least as wide | Two signed widths, or a signed type wider than the unsigned one |
| Bitwise | Unsigned operands | Signed operands, and `~` on a type narrower than 32 bits |
| Shifts | Unsigned amount, or a literal | A signed amount is refused. An amount past the width, a negative value shifted either way, and signed overflow are undefined |
| Unsigned arithmetic | Wraps at the width | Division by zero is undefined |
| Signed arithmetic | Division truncates toward zero | Overflow, division by zero and minimum / -1 are undefined |
| Casts | To any unsigned type that is at least as wide as a signed source, and between unsigned types | Signed to a narrower unsigned type is refused. A value that does not fit a signed target stops the interpreter |
| Control flow | `if`, early return, calls within the file, `for` with constant bounds | `while`, recursion, macros, external calls |

Two entries are stricter than C. Converting an out-of-range value to a signed
type, and shifting a negative value right, are implementation-defined in C11.
Crust-C reports both as undefined instead of choosing GCC's answer.

## What `prove-c` can prove

`prove-c` accepts much less than this table. Everything outside these three shapes
is refused, and no receipt is written.

| Profile | Shape | Proved | Recognized and refuted |
| --- | --- | --- | --- |
| Constant-product quote | [`swap_quote`](../fixtures/crust-c/swap_quote/README.md) | Division defined, matches the spec, agrees with the narrow form where that is safe | The all-`uint64_t` version, which wraps |
| Capped debit | [`capped_debit`](../fixtures/crust-c/capped_debit/README.md) | A successful debit leaves the exact balance, a refusal leaves it unchanged, matches the spec | No overdraft check, and `>=` in place of `>` |
| Saturating fee split | [`fee_split`](../fixtures/crust-c/fee_split/README.md) | The product fits, the share is capped at the amount, the share and remainder sum exactly to the amount, matches the spec | Both halves rounded down, which loses a unit |

Every receipt is evidence about the C model. It is not a proof about compiled
machine code, and it is not an audit.

`check-c --spec` prints which profile applies.

## Native Crust ports

The first two fixtures are also written as native Crust specs and proved with
the toolchain prover: [`capped_debit`](../fixtures/crust-c/native/capped_debit.crust)
carries the same three claims as the C receipt, and
[`swap_quote`](../fixtures/crust-c/native/swap_quote.crust) is the
widened (fixed) quote, pinned to the same spec on the same domain.
Their receipts sit beside the C receipts in
[`fixtures/crust-c/receipts/v1`](../fixtures/crust-c/receipts) and
re-check with `crust verify`. The broken variants are kept as
negative controls the prover refuses to verify. See the
[ports README](../fixtures/crust-c/native/README.md) for the
obligations, the differential run, and the claim ceiling: the ports
are model-level Crust programs, and their proofs are not evidence
about the C code.

## Checking a receipt

```bash
python3 -m crustcli verify-c receipt.json          # or --json for a report
```

`verify-c` takes only the C source and the spec from a receipt. It proves them
again from Crust's own templates and compares every field with the result. It
ignores three fields that describe the machine that made the receipt:
`source_path`, `gcc_version` and `ubsan_stderr`. It never uses a path or a
command from a receipt.

| Status | Model label | Exit code | Meaning |
| --- | --- | ---: | --- |
| `proved` | C model checked | 0 | Lean checked every obligation again |
| `refuted` | Refuted in the C model | 2 | Lean checked a counterexample to the spec |
| `unknown`, rejected | Unknown/not run | 2 | The receipt is malformed, altered or unsupported |
| `unknown` | Unknown/not run | 3 | Lean or GCC is missing or did not finish |

The report has a separate label for GCC, **GCC witness replayed** or
**Unknown/not run**. It covers the listed inputs on one machine and never stands
in for the proof. The report also states the domain, which Crust writes itself
and does not copy from the receipt.

### Limits

| Input | Limit |
| --- | --- |
| C source, spec | 64 KiB each |
| Receipt | 1 MiB, integers only, no duplicate keys |
| Spec | 32 witnesses, 16 clauses per list, 1,000 characters per expression |
| Evaluation | 200,000 steps per call |
| GCC, witness program, Lean | 30, 15 and 120 seconds, 1 MiB of output |

Child programs run without a shell and do not see the caller's environment, so
tokens in it are not passed on. This is not a sandbox: a child could still use
the network and the file system. Run `verify-c` in a container without network
or credentials before accepting receipts from strangers. Studio has no button
that runs it.

### Receipt versions

Saved receipts for each version are in
[`fixtures/crust-c/receipts`](../fixtures/crust-c/receipts), and tests keep their
status fixed. A new format gets a new version and new fixtures. An old receipt
is never relabelled.

A receipt pins the hash of `native/CIntModel.lean`. If that model changes, older
receipts are rejected and must be made again from their source and spec.

**Receipts from before this change.** The format is still version 1, and receipts
that `prove-c` wrote still pass. Edited fields that used to be ignored are now
rejected. So is C source that contains a backslash or `??`: GCC could read such a
comment differently from Crust and run code that Crust never checked.

## Differential runner

```bash
python3 -m crust_c.differential --seed 1 --out /tmp/differential.json
```

The runner generates small integer functions from a seed and compares the
interpreter with GCC.

- **Defined:** GCC at `-O0` and `-O2` must return the interpreter's value, and
  UBSan must stay quiet.
- **Undefined:** a sample runs under UBSan. The receipt counts what UBSan
  reported and what it did not. Silence never counts as agreement.
- **Refused:** 20 sources outside the subset must be refused for the right reason.
- **Controls:** the run fails unless it catches two deliberately wrong versions
  of the arithmetic.

It is testing on generated inputs, not a proof.

When a comparison fails, the receipt keeps the original case. For up to three
failing functions it also adds `smallest`: a simpler function and arguments that
fail in the same build in the same way. For example, with a bug planted in the
interpreter's xor for values above 777,777:

```text
found     ((b << 63u) ^ ((c && b) <= (c & b)))   b = 18446744073709551615
smallest  0 ^ a                                  a = 777778
```

`smallest` is easy to read, but not always the smallest possible. It is `null`
when the function does not fail on its own. A run that passes gives the same
receipt as before.

## Baseline

```bash
fixtures/crust-c/baseline.sh /tmp/crust-c-baseline
```

This needs GCC and Lean 4.36.0. It checks the Lean model, runs the tests and
fails if any are skipped, runs the differential twice and requires identical
output, then replays the three examples. Results go to three folders:

| Folder | Contents |
| --- | --- |
| `reference/` | The three proved receipts, test log, axiom list and differential receipt |
| `refuted/` | The wrapping quote, the two wrong debits and the fee split that loses a unit, each refuted with a counterexample |
| `unproved/` | The error from `prove-c` without Lean. No receipt is written |
