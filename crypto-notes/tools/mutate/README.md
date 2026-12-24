# mutate

mutate shows whether a note's regular tests notice small changes to its code, in Rust, C, C++, assembly (x86-64, AArch64 and Thumb, for the GNU assembler) and Python. The note's check fails unless every change that the tests miss has a written reason.

```
python3 ../../tools/mutate/mutate.py run code        # or in parts: run code 0/4, run code 1/4, ...
python3 ../../tools/mutate/mutate.py record code     # writes results/mutants-code.txt
python3 ../../tools/mutate/mutate.py check           # part of the stage records
```

Here `code` is a set of mutants described in the note's mutants.toml. The program needs Linux, Git, Python 3.11, the note's compilers and, for Rust, `cargo install --locked cargo-mutants@27.1.0`.

## The changes

[sites.py](sites.py) changes operators, numbers, integer types, conditions, opcodes, registers and the order of operands, and deletes statements and instructions. For Rust, [cargo-mutants](https://mutants.rs) 27.1.0 supplies the changed operators and function bodies, and sites.py adds constants, statements, conditions, vector intrinsics, operators in macros and unsafe functions, and parts left out of hash inputs and sums. Every sample that `draw` takes includes the changes of the kinds `check`, which disables a refusal, and `guard`, which removes a wipe, a value barrier, a fence or `volatile`. Code under `#[cfg(test)]` and debug assertions are not changed.

The mutators match C, Rust and assembly against patterns rather than parsing them. Because they miss, among other things, operators spaced on one side only and lines of assembly with a semicolon or in upper case, the output of `mutate.py list SET` is worth reading for a new set.

## Outcomes

A mutant is built and tested in a copy that holds only the files named in the record.

| Outcome | The mutant |
|---|---|
| invalid | does not build; a build by `cargo check` passes some code that the compiler refuses, which then counts as killed |
| same | gives the same program |
| killed | fails a stage of tests twice; the first such stage is named |
| timeout | needs four times the time of the unchanged code plus 20 seconds, and three times that in a second run |
| survived | does none of these |

A timeout needs no reason, since the tests do not end; the record counts timeouts apart from kills and names each one. An outcome counts only once its copy, unchanged, has been built again and has passed the tests; this is tried at intervals and at the end. A run resumes from those outcomes that remain valid for the files. Its parts may run on separate machines. A mutant counts as killed if it is killed on any one architecture.

## mutants.toml

```toml
[code]                                         # results/mutants-code.txt
mutate = ["code/src/**/*.rs"]                  # the files to change
files = ["code", "vectors"]                    # all that the build and the tests read
cargo = "code"                                 # for Rust: the workspace
build = "cd code && cargo test --locked --release --tests --no-run"
test = { unit = "cd code && cargo test --locked --release --lib", slow = "cd code && cargo test --locked --release --tests" }
```

| Further key | Meaning |
|---|---|
| `same` | a command whose output identifies the built program, such as `sha256sum` of the binary. A mutant that is the same is not tested, so the command has to cover every build that a stage tests, such as one with sanitizers |
| `own` | files under `files` that one stage alone reads, such as `own = { slow = ["code/tests/slow.rs"] }`; when they change, the kills of other stages stand |
| `items` | a pattern for the functions, macros and tables to change |
| `leave` | for Rust, a pattern for attributes and macros whose code is not changed, such as `proof\|cfg\(verus` |
| `skip` | a pattern for mutants to leave out, matched against the kind and the name |
| `draw`, `tables` | the sample from each function (all by default) and from each table of constants (8) |
| `always` | a pattern like `skip` for mutants that are part of every sample |
| `share` | a fraction of the sample to keep, checks and guards included |
| `remarks` | `true` adds the comment at the end of the line to the name, for generated code |
| `hand` | mutants written by hand: `"name" = ["file", "old", "new", ...]`, or a list of such lists for several files |
| `env`, `memory`, `repeat` | variables for the commands, the limit in GB (4), and `false` if one failure is enough |
| `stop` | a pattern for a line of output after which a test is certain to fail (by default, that of `cargo test`) |

A name records the file, the function and the changed text but no line number, so edits elsewhere leave it intact. The sample depends only on the names. A set is refused if a pattern under `mutate` gives no mutant, if no mutant of a file changes the built program, or if no mutant reaches the tests.

## mutants-survivors.txt

The file lists the survivors by name, beneath a line that gives a class and a reason. An ellipsis (`…`) after the path of the changed file denotes any text.

```
# equivalent: the operands have no bit in common, so | and ^ agree.
code/src/bits.rs read: replace | with ^ #1
```

| Class | The mutant |
|---|---|
| `equivalent` | gives the same results on all inputs |
| `unreachable` | differs only on inputs that no caller can produce or find |
| `redundant` | removes something that a second check or wipe also does |
| `performance` | changes only time or memory |
| `display` | changes only messages for people |
| `elsewhere` | is refused by another stage, which the reason names |
| `untested` | is a fault that no test finds |

`check` fails if a survivor is not listed or has two classes, if a listed name is not a survivor, or if the files or the settings have changed since the record was made. If a mutant is `untested`, the verdict of `check.sh` is `INCOMPLETE`.

## Self-test

`./selftest.sh` compares the mutants of small programs in each language, and their outcomes, with stored lists, and plants faults in both the record and the list of survivors.
