# CL-04: a validator commission split in host Crust

Agave splits each stake reward between the validator (voter) and its stakers with
`commission_split_preserve_lamports`. This folder ports that function to Crust and compares the
port with the pinned Rust original on the host. Issue: [#560](https://github.com/Solizardking/Crust/issues/560).

**Result:** 675,589 inputs, 0 mismatches in native code, in the interpreter and in generated Python.
Lean also checks the port's formula for every `u64` input. Native speed is about the same as the
original: the difference is smaller than the noise on this machine.

## What is here

| File | What it is |
| --- | --- |
| [`commission_split.crust`](commission_split.crust) | The port: one version with only `u64` steps, one with the builtin `muldiv` |
| [`reference.rs`](reference.rs) | The function and its unit test, copied from Agave `f38fae58` |
| [`controls/`](controls) | Three versions that are wrong on purpose |
| [`unsupported/`](unsupported) | One small file for each construct that does not work |
| [`host.rs`](host.rs), [`run.py`](run.py) | The comparison and the timing |
| [`CommissionSplit.lean`](CommissionSplit.lean), [`prove.py`](prove.py) | The generated Lean model, the proofs and their check |
| [`correctness.json`](correctness.json), [`benchmark.json`](benchmark.json) | Raw results, with every timing |

## Run it

From the repository root, with Python 3.10+ and `rustc`:

```bash
python3 evidence/cl04-host-arithmetic/run.py check    # about 1-2 minutes
python3 evidence/cl04-host-arithmetic/run.py bench    # about 10 seconds
CRUST_LEAN=/path/to/lean-4.36.0/bin/lean python3 -B evidence/cl04-host-arithmetic/prove.py
```

`check` gives the same `correctness.json` every time. None of the commands uses the network, keys or
real funds. Set `CRUST_LEAN`: without it, `prove.py` uses the default Lean of `elan`, which may be a
different version and may start a download.

## How native code is made

`crustcli` has no command for a host program. The repository does have `compiler/codegen_rust.py`,
which turns pure `u64`/`bool` functions into checked Rust. `run.py` calls it and compiles the result
with `rustc -O3`. So "native" here means Crust to Rust to x86-64, not a Crust machine-code backend.

## What does not work in host Crust

The exact messages are in `correctness.json`.

| In Agave | Crust says | Used instead |
| --- | --- | --- |
| `u128` product | `unknown type 'u128'` | The amount is split by 10,000, or `muldiv` |
| `u16` commission | `unknown type 'u16'` | `u64` |
| Result of three values | `expected an identifier, found '('` | One function per value |
| `as` cast | `expected '}', found 'as'` | Not needed |
| `.min(MAX_BPS)` | `expected '}', found '.'` | `if` |
| Constants | `expected 'policy' or 'fn' declaration, found 'const'` | Literals |
| `match` | Passes the check, but `Rust generation does not support Match` | `if` |

The split by 10,000 is exact. With `on = 10000 * q + r`, the stakers' part
`floor(on * s / 10000)` equals `q * s + floor(r * s / 10000)`. For `s <= 10000`, `q * s` is at most
`on` and `r * s` is below 10^8, so nothing overflows.

## Comparison

| Inputs | Cases |
| --- | ---: |
| Every commission from 0 to 10,001 and 65,535, each with 14 edge amounts up to 2^64 - 1 | 140,042 |
| Every amount from 0 to 20,000, each with 14 commissions | 280,014 |
| Every other `u16` commission, one random amount each | 55,533 |
| Random pairs, commission 0 to 10,000 | 200,000 |

That is 675,589 cases, 668,607 of them different. Both versions of the port match the original on all
of them in all three ways of running. The seed is 20261225. Agave's own unit test passes on the copy.

| Wrong on purpose | Mismatches | First one |
| --- | ---: | --- |
| Both parts rounded down | 496,121 | 1 lamport at 1 basis point: the lamport is lost |
| Remainder goes to the stakers | 496,121 | 1 lamport at 1 basis point: paid to the wrong side |
| No limit at 10,000 | 95,563 | 10,001 basis points: Crust traps |

## Proof

`prove.py` generates the Lean model from the Crust source again and checks 13 theorems with Lean
4.36.0, a kernel replay and an axiom check. For all `u64` inputs, both versions return
`on * (10000 - min(commission, 10000)) / 10000` for the stakers and the rest for the voter, never
trap, and the two parts of the `u64`-only version add up to the amount.

The proofs are about Crust's checked `u64` model. They do not cover the generated Rust, the machine
code or Agave's source. The link to those is the comparison above.

## Speed

One run of 41 rounds over the same 200,000 random pairs, plus a warm-up round that is not counted.
The order changes every round. One call produces all three values. Nanoseconds per call:

| | Median | Middle half |
| --- | ---: | ---: |
| Agave original | 7.8 | 7.6-8.3 |
| Crust, `u64` only, native | 8.3 | 8.1-8.7 |
| Crust, `muldiv`, native | 8.1 | 7.8-8.5 |
| The empty loop, included in the three rows above | 2.8 | 2.8-3.1 |
| Crust, generated Python | 2,841 | 2,757-3,256 |
| Crust, interpreter | 52,559 | 51,348-57,690 |

The two Python rows use the first 2,000 pairs. Reading the input file took 24 ms and is not included.

The machine is a shared 6-CPU virtual server that was busy with other work (load 13.7), so do not read
the small gaps between the native rows as a ranking. The numbers say nothing about sBPF compute units.

## Limits

- The timings and the Lean check come from one x86-64 Linux machine with `rustc` 1.100.0 and Python 3.12.3.
  `run.py check` also gave the same `correctness.json` on GitHub's Linux x86-64, Linux ARM64 and Windows
  machines with `rustc` 1.100.1 ([run](https://github.com/mmajjd926-netizen/Crust/actions/runs/51837782636)).
- The commission is a `u64` in Crust. The comparison covers all 65,536 `u16` values, because the
  original takes no others.
- Only this one function is ported, not the points calculation or anything else in Agave.
- Synthetic numbers only. This is not a validator component and not an audit.

## License and AI use

`reference.rs` contains code from [Agave](https://github.com/anza-xyz/agave) under Apache License 2.0;
its header lists the lines, the commit and the changes. Everything else is new and under this
repository's Apache 2.0 license. No other dependencies.

The code, the proofs and this text were written with an AI model (Claude), which also ran the commands.
