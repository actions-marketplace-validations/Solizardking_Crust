# CA-05 · ryu integer helpers to Crust

[Issue #516](https://github.com/Solizardking/Crust/issues/516) asks for an automatic translation of
[dtolnay/ryu](https://github.com/dtolnay/ryu/tree/75f9e707e77c89717ffb9c2a01fe2c28a016cc82) and a
comparison with the original Rust. This folder translates 17 of ryu's 40 active functions.
They are the integer helpers. **It cannot format a float yet.**

| Active | Blocked | Generated | Type-checked | Executable | Runtime-tested | Formally proved |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 40 | 23 | 17 | 17 | 17 | 17 | 0 |

The original Rust functions and the generated Crust gave the same answer for all 671,985 different
inputs, in the Crust interpreter and in the generated Python. Rust also panicked on 68 bad inputs.
Crust trapped on 56 of them. The other 12 have a negative `i32`, which a Crust `u64` cannot hold.

## Files

| File | Content |
| --- | --- |
| [ryu.crust](ryu.crust) | Generated Crust. Do not edit |
| [lower.py](lower.py) | The translator |
| [inventory.tsv](inventory.tsv) | All 40 functions, each with its status, reason and source hash |
| [oracle/](oracle/src/main.rs) | Rust program that calls the original functions |
| `rust_output.tsv.xz`, `rust_traps.tsv` | Raw output of that program |
| [mutations.tsv](mutations.tsv) | 297 deliberate errors and what happened to each |
| [receipt.json](receipt.json) | Versions, counts and SHA-256 hashes |
| `upstream/` | The four translated ryu files, unchanged, so the tests need no download |

## How the translation works

`lower.py` reads each function as tokens, builds a syntax tree and writes Crust from it. The list of
functions to translate is fixed, but no rule depends on a function's name. Unknown syntax stops the
translation. The replay also runs the translator on the other 23 functions. It refuses all of them.

* `u32`, `u64` and non-negative `i32` become `u64` with range checks.
* `debug_assert!` becomes `assert`. `x >> p` becomes `x / 2^p`, and `x & ((1 << p) - 1)` becomes `x % 2^p`.
* A `loop` with `break` becomes a recursive function.
* Two helpers, `pow2` and `wrapping_mul_u64`, are handwritten. They are not in the count of 17.

The comparison follows a Rust debug build: overflow checks and `debug_assert!` are on.

## Why 23 functions are blocked

Each function has one reason, the first that applies in this order.

| Reason | Functions | What is missing |
| --- | ---: | --- |
| `raw_pointer` | 11 | Writing through pointers. Includes `format32`, `format64` and `d2d` |
| `u128_arithmetic` | 1 | 128-bit multiplication (`mul_shift_64`) |
| `lookup_table` | 2 | ryu's tables of powers of five |
| `float_argument` | 4 | `f32` and `f64` values |
| `buffer_object` | 4 | The `Buffer` type and references |
| `struct_result` | 1 | A struct result (`f2d`, which also needs signed numbers) |

The `detail` column shows the first thing the translator itself refused.

## Inputs

* `log2_pow5`, `pow5bits`, `ceil_log2_pow5`, `log10_pow2`, `log10_pow5`: every allowed input.
* The other 12: zero where allowed, the limits, powers of 2, 5 and 10 with their neighbours, and 2,000
  fixed-seed random inputs each. These are samples, not all inputs. `mul_shift_32` has most of the rows.

## Deliberate errors

`mutation.py` changes one number or operator at a time, in the Rust source before translation or in a
helper. Of 297 changes, 282 gave a different result, 10 were refused and 5 survived:

* Four change nothing. Another check still traps for the same input. For example, `e <= 3529` in
  `log2_pow5` lets 3529 through, and the next multiplication overflows.
* One changes `wrapping_mul_u64` in a way that ryu's fixed multiplier does not show.
  `test_wrapping_mul` tests the helper with other numbers and catches it.

## Limits

* This is testing, not a proof.
* A negative `i32` cannot be passed. Where Rust would continue with one after a cast, Crust traps.
  The assertions in these 17 functions rule that case out.
* Rust release builds skip the `debug_assert!` checks. They were not compared.
* The translator covers what these functions need. It is not a general Rust translator.
* No native Solana program was built. Only the interpreter and the generated Python ran.

## Reproduce

Without Rust, on Linux with Python 3.12, from the repository root (about half a minute on 12 threads):

```sh
PYTHONPATH=. python3 -B -m compiler check research/crust-anything/ca05-ryu/ryu.crust
PYTHONPATH=. python3 -B -m unittest discover -s research/crust-anything/ca05-ryu -p 'test_*.py' -v
```

These tests repeat every comparison with the stored Rust output, and every deliberate error.

With Rust 1.93.0 on x86_64 Linux, this also rebuilds the inventory and the Rust output, then compares
every stored file byte for byte. `RUN` is a new folder outside the repository.

```sh
RUN=$(mktemp -d)
git init -q "$RUN/ryu"
git -C "$RUN/ryu" fetch -q --depth 1 https://github.com/dtolnay/ryu.git 75f9e707e77c89717ffb9c2a01fe2c28a016cc82
git -C "$RUN/ryu" checkout -q FETCH_HEAD
D=research/crust-anything/ca05-ryu
PYTHONPATH=. python3 -B "$D/replay.py" "$RUN/ryu" "$RUN/work" "$D" --check
```

Only the fetch uses the network. ryu has no active dependencies, and its `build.rs` is never run. The
inventory uses rustc's internal HIR dump through CA-02's [inventory.py](../imageproc/inventory.py),
which was written for rustc 1.95.0. It works here with 1.93.0 and `RUSTC_BOOTSTRAP=ryu`.

## Credits

ryu is by David Tolnay, translated from Ulf Adams' C code, under
[Apache-2.0](LICENSE-APACHE) or [BSL-1.0](LICENSE-BOOST). The translated code keeps those terms.
New code here is offered under Apache-2.0. AI assistance: Anthropic Claude wrote the translator, tests
and this text. xAI Grok wrote the Rust oracle and reviewed the result. All data is synthetic, and no live system was used.
