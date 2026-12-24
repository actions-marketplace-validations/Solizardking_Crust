# steptaint: taint tracking by single steps

steptaint follows secrets through x86-64 code, including the AVX-512 code that Valgrind does not run. It decodes with the crate [iced-x86](https://github.com/icedland/iced) 1.22, steps through one call of a [ct.h](../ct.h) adapter and records, for every byte of registers and memory, every flag and every bit of a mask register, whether it may depend on a secret. It reports every place where a secret reaches a branch, an address or an instruction of variable time. If its rules are sound, a run without reports covers all values of the secrets. It neither measures time nor models speculation, caches, power or prefetchers.

    make                                       # x86-64 Linux; cargo, a C compiler, Python 3, binutils
    python3 steptaint.py adapter.so[:arg]... [--inputs classes.py] [--accept FILE] [--cleared] [--once] [--cold] [--one-path] [--only REGEX]
    bash selftest.sh                           # a minute; needs AVX-512 IFMA and VBMI2, VAES, GFNI, SHA
    python3 mutants.py 8                       # six minutes on eight cores

An operation is run several times, on different secrets and on the [cases and relations](../README.md#adapters) of its inputs. A core steps about 300,000 instructions per second, and comparing runs stores eight bytes per step. For long calls, `--once` does one run without the cases, roughly three times as fast. Each run comes after a direct call, so work done at first use, and a secret kept then, go unobserved; `--cold` makes one run with no earlier call.

## Reports

| report | a secret reaches |
|---|---|
| branch, target | a conditional jump, or the target of a jump, call or return |
| address | a base, an index, the stack pointer, the count of `rep`, the index of a gather or scatter, an argument of the allocator or of `ct_public` |
| mask | the mask of `vpmaskmov` or of an instruction with a memory operand |
| cmov load | the condition of a `cmov` from memory, which a processor may skip loading if the condition is false |
| variable time | a division, root, gather, compress, expand, floating point other than sums and products of vectors of doubles, or the mask of `pdep` or `pext` |
| MXCSR | a vector multiplication or floating-point instruction while MXCSR is not 0x1fbf, the value of [Intel's guidance](https://www.intel.com/content/www/us/en/developer/articles/technical/software-security-guidance/best-practices/mxcsr-configuration-dependent-timing.html); `ldmxcsr` |
| unusual double | (an operand or result of vector floating point is subnormal, infinite or not a number, in the inputs that were run) |
| stored | memory outside stack, heap and output |
| left | (with `--cleared`) the stack, the heap, a register or a flag at the return, named by the instruction that wrote it |

A line of the `--accept` file is a regular expression, searched in `lib set op: report: place`. A place inside another object, the C library for instance, names its caller; since the library's `memcmp` reads whole vectors, it can be reported for secrets next to a short public block. Reports outside the table cannot be accepted: an instruction that [src/table.rs](src/table.rs) does not list, an output that no secret reached, a rule refuted by the processor, and taint lost between runs.

Accepting a branch, address, mask or cmov load declares its outcome public, which restricts the argument below to secrets that agree on those outcomes. With `--one-path` the runs on other secrets also have to execute the same instructions with the same addresses, masks and conditions of `cmov` from memory, including at accepted places. For an adapter that holds the accepted outcomes fixed, this tests that they follow nothing else.

The line for an operation also counts secret bytes left behind, input bytes read twice or after a byte of output was written, plain loads of secret words (`mov r, [base + offset]`, `movzx` of a byte, `pop`), and loaded words that reach an address, a jump or a saved register with no `lfence` between. The last two are relevant on cores that predict loaded values.

## Why a clean run covers all secrets

Take two calls that differ in their secrets alone. They start at the same instruction and agree on all untainted state. If whatever a rule leaves untainted depends on untainted values alone, they still agree after the instruction. If nothing is reported, the next instruction and every address are untainted, hence equal. By induction every value of the secrets takes the same path with the same addresses. This holds for the public parameters of the run: the build, the public inputs, the bytes given to `ct_public`, the places of buffers and stack, MXCSR at entry, and what earlier calls left in memory.

## What is trusted, and how it is tested

The decoder (iced-x86), the rules (src/table.rs and `step` in [src/main.rs](src/main.rs)), the stepping and the list of instructions of variable time are trusted; that list is an assumption about the processor.

By default a result depends on all its sources. Finer rules cover copies, lanes, masks, flags, idioms like `xor r, r`, and `cmov` under public flags. A shuffle with a public control is executed again with all tainted bytes inverted, and the bytes that change are tainted. A copy of each instruction is executed on the processor. Jumps, calls and returns are interpreted, while a system call ends the run. The allocator is replaced by one that gives all runs the same addresses and counts what a freed block holds. Four kinds of test are run on the tool.

- *Trials.* Each executed instruction is also run in isolation four times on random values with random taint, and again with the tainted values changed. Everything the rule leaves untainted has to agree. Jumps, scatters, variable-time instructions and a few addressing forms are not trialled.
- *Runs.* An operation runs on two random secrets and on zeros with the public bytes of the first run, including those of `ct_public`. Untainted registers have to agree before each instruction. A run that leaves the path after a report is no longer compared. Each case and relation of the inputs gets a separate run, which is not compared. The first run has to give the result of a direct call.
- *Planted leaks.* Each function of [leaks.c](leaks.c) has to get the report that its name begins with, or none.
- *Mutants.* [mutants.py](mutants.py) spoils one rule of the tool at a time, and leaks.c must reveal each one ([mutants.txt](mutants.txt)).

## Environment variables

| variable | effect |
|---|---|
| `STEPTAINT_LOADS=1` | lists the plain loads and the loaded words; `plain`: the former only |
| `STEPTAINT_KINDS=1` | lists the forms of instructions that ran |
| `STEPTAINT_HELD=1` | lists the tainted registers and bytes at the return |
| `STEPTAINT_HEAP=N` | MiB of heap (64) |
| `STEPTAINT_TRIALS=N` | trials for each instruction |
| `STEPTAINT_PLACE=A,B,C,M` | (hexadecimal) moves the input by A bytes, the output by B, both and the stack by 16·C more, against the alignment of ct.h; enters with MXCSR = M |
