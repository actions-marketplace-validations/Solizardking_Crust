# check

This folder gives one form to every note's `check.sh` and one to every stored run. A stored result, a *record*, lists the files it was made from and fails the check once they have changed. The programs need what [all the tools](../README.md) need; sanitizers, Miri and fuzzing have their own needs, listed below.

## check.sh

A note copies [template.sh](template.sh), defines one function per level it has, and lists that level's stages there. [lib.sh](lib.sh) handles everything else.

| Level | What it runs |
|---|---|
| `quick` | pages, tests, generated files, vectors and stored records |
| `one` | the smallest claim, from source |
| `full` | everything but mutants and timing |
| `mutants` | changes of the code against the tests ([mutate](../mutate/)) and of Lean definitions against the proofs ([lean](../lean/README.md#changed-definitions)) |
| `timing` | timing tests on the processor at hand |

The stage names are fixed: `text`, `tests`, `generated`, `vectors`, `sanitize`, `fuzz`, `taint`, `build`, `audit`, `basis`, `lock`, `replay`, `kernels`, `controls`, `records`, `mutants` and `timing`. The stages from `audit` to `controls` run the [checks on Lean proofs](../lean/README.md#the-checks) of these names, and `taint` and `timing` the [tests for leaks](../ct/README.md). A stage can have parts, such as `tests/aarch64` or `audit/spec`. The stage `text` runs [text.py](text.py), which checks links to files and headings, the title and byline, and that `vectors/` has a README, and [scripts.py](scripts.py), which looks in shell, Makefiles, Python, C and C++ for slips that can destroy a reader's files or hide a failure, for instance an unquoted path under `rm`, a `cd` that may fail or an unchecked exit status. Its head lists them; a line that is right as it stands says why in a comment `safe: REASON`.

Each stage prints `PASS`, `FAIL` or `SKIP`, its name and its seconds, followed by its processor time, peak memory and the count of tests ignored by cargo, or else by the reason it was skipped. The last line is `FAIL` if a stage or a command outside any stage failed, `INCOMPLETE` if a stage was skipped, and `PASS` otherwise. The exit status is 0 only for `PASS`.

| Variable | Meaning |
|---|---|
| `ONLY` | a pattern that selects stages |
| `JOBS` | the number of cores |
| `LEAN435` | an unpacked Lean 4.35 release, which holds [two independent kernels](../lean/README.md#other-kernels) for Lean proofs |

Variables that alter the behaviour of compilers and test programs, for example `RUSTFLAGS`, are cleared as listed in lib.sh. The Python programs clear nothing when they are run directly.

`--record` after the level stores the lines of the stages as `results/check-LEVEL.txt`, each with the lines of the stage's output that start with `COUNT`, or else with its last line. A long level can be recorded piece by piece. Runs of selected stages on the same files and machine add up to one record, except that earlier results of `text`, `generated` and `records` are not carried over; `record.py join` joins the records of several machines.

## Records

A record is a text file under `results/`, written by [record.py](record.py):

```
record: fuzz
files: 3f0c9a51d27e8b64 code vectors
tools: 9b1e44c07a2d5f83
machine: x86_64, AMD EPYC 9B45, 12 cores
versions: cc 13.3.0; Python 3.12.3; rustc 1.99.0

(the results)

PASS
```

The line `files` gives a hash of the named files and folders; a path that starts with `!` is a pattern for files to omit. The hash leaves out:

- what `.gitignore` excludes, and folders named `target`, `.lake`, `venv` or `__pycache__`;
- `results/`, text and figures, unless a path names them;
- the comments of C, C++, Rust, assembly, Python and Lean, except in files where a tool reads comments (examples in Rust, `#guard_msgs` in Lean).

The stage `records` recomputes the hash. It fails if a hash differs, if a verdict is not `PASS`, or if a record that `check.sh` names is missing. Records of `check.sh` itself count only if they are named. A long run is not always repeated whole after a change: parts on which the changed files have no bearing keep their results and times under the new hash. The line `tools`, a hash of these tools at the time of the run, is not compared. The line `versions` names what runs in the note's own folder; a rust-toolchain.toml in a folder below pins another compiler for the code there.

## Sanitizers, Miri and fuzzing

[dynamic.py](dynamic.py) runs a command under one of three regimes, in a copy of the files that the record names. Its head lists the forms of the command.

| Regime | Needs | Fails if |
|---|---|---|
| `sanitize` | GCC or Clang (addresses, leaks, undefined behaviour); the note's own Rust (addresses, leaks) | a process reports a fault, none ran under the sanitizer, or cargo ran no test |
| `miri` | `rustup toolchain install nightly-2026-11-14 --profile minimal -c miri -c rust-src` | Miri reports a fault, or no test ran |
| `fuzz` | Clang with libFuzzer (on Ubuntu 24.04, `clang` and `libclang-rt-18-dev`); `cargo install --locked cargo-fuzz@0.13.2` | a target crashes, hangs or has no coverage |

Fuzz targets are built with the address sanitizer; an input that crashes one is kept in the temporary folder as `fuzz-TARGET-…`. Rust's standard library, C built by `build.rs`, assembly and any object compiled without `$SANITIZE` are not instrumented.

## Self-test

`./selftest.sh` plants faults against these rules and fails unless each is refused. It prints `SKIP` for tools that are absent, and then ends with `INCOMPLETE`.
