# Tests for leaks

These tools test whether compiled code leaks secrets by its running time, by its branches and addresses, or by what it leaves behind after a call. The *taint tools* valgrind, steptaint and armtaint, built on Valgrind's Memcheck, the decoder [iced-x86](https://github.com/icedland/iced) and the stepper [armstep](armstep/README.md), handle branches and addresses. Three further tools search for floating point and for conditional moves from memory, and run the code under control-flow protection. All tools other than `float`, `cmov` and the two steppers read one description of the code under test, called an *adapter*. Each tool must catch the leaks planted for it (`selftest.sh`).

| tool | question | runs on |
|---|---|---|
| [run.py](#the-timing-test) | Does the time of a call depend on its secrets, and how small a difference would have been seen? | x86-64, AArch64; Linux, macOS |
| [valgrind](valgrind/README.md) | Does a secret reach a branch, an address, a division or floating point? | what Valgrind executes |
| [steptaint](steptaint/README.md) | the same, and other variable-time instructions, on the processor itself | x86-64 Linux with AVX; its self-test needs AVX-512 |
| [armtaint](armtaint/README.md) | the same | AArch64 Linux, or QEMU |
| [armstep](armstep/README.md), [x86step](x86step/README.md) | Which instructions run, on which registers and addresses? (for other tools to build on) | AArch64, x86-64; Linux |
| [scan](scan/README.md) | What does a call leave in registers, stack and heap? | x86-64, AArch64 |
| [float](float/README.md) | Which functions compute in floating point? | ELF files for x86-64, AArch64 |
| [cmov](cmov/README.md) | Which functions have a conditional move from memory? | ELF files for x86-64 |
| [landing](landing/README.md) | Does the code run under BTI, PAC, IBT and shadow stacks? | x86-64, AArch64 |

[qemu.sh](qemu.sh) builds QEMU 11.1 for AArch64, under which the self-tests of armtaint and scan also cover SVE.

## Adapters

An adapter ([ct.h](ct.h)) lists the operations of a library, which the tools name as `lib set op`: library, parameter set and operation. Each operation has a function to call, which returns a status that has to be 0 on random inputs, and a list of inputs like `Key:32,msg:64`, in which a name in upper case is a secret. An optional second function, which is not tested, builds the bytes that the operation reads; since the tools copy these bytes, they hold no pointers. An input like `Case:a|b|c` chooses among *cases* that this function builds, such as a ciphertext with its last bit changed. The operation can call `ct_public` on bytes that may be known from there on. [example/](example) has adapters for C, Rust (1.82 or later, with [ct.rs](ct.rs)) and raw machine code. A private Rust function is reached by adding the adapter as a module to a copy of the crate.

Secrets are tried with *classes* of special values, among them zeros, ones, single bits and repeated bytes ([inputs.py](inputs.py)). A short Python file, passed with `--inputs`, adds classes for more structured inputs, and *relations*, which draw all the inputs of an operation jointly.

    python3 -m venv ~/ct && . ~/ct/bin/activate                  # the timing test needs Python 3.9 or later
    pip install -r requirements.txt && make                      # a C compiler
    bash link.sh out mine adapter.c code/*.c code/*.S            # or libmine.a, or image.bin; eight links
    python3 run.py out/time out/@/mine.so --inputs classes.py    # out/time/cells.csv; last line PASS, FAIL or INCOMPLETE
    python3 table.py out/*/cells.csv                             # limits in cycles, by operation and processor

link.sh links adapter and code eight times, with other padding and another order of the files. In a path, `@` stands for the eight *links* in run.py and for the first in the other tools.

The tools that follow or scan for secrets take a file of accepted reports (`--accept`). Since they can share one file, a run prints a line that it does not use and does not fail on it.

## The timing test

The test follows dudect [1] in comparing special with random secrets. It differs in taking its errors from the data, in measuring what it can detect, and in replicating its findings.

**Groups.** Eight processes time an operation, each pinned to one CPU, with a separate table of inputs, separate addresses and one of eight links of the code. Inputs come in groups of eight. Sixteen *reference* groups are random. In each of the other groups, one secret comes from a class and the remaining inputs are random.

**Sampling.** The sampler ([sample.c](sample.c)) does not know the classes. It draws the inputs in random order, copies them to one buffer with the same code, moves them to new places after every fourth pass and logs calls under random labels. Calling each input twice yields three *histories*: after another input, after the same input, and a random input counted under the class of the call before it. The clock is the core's cycle counter if user code may read it, else the constant-rate counter, converted to cycles by a chain of additions.

**Statistics.** Each time has the median of its sixteen neighbours subtracted. A class is compared with the reference calls by the median, the mean of the middle 90%, the share of late calls and the share of early calls, and all classes together by a sum of squares. Single inputs are compared by two further figures, the *scatter* among the reference inputs and the input that lies farthest out. If time does not depend on the input, every group behaves like a reference group, which lets the differences among the reference groups give the standard error without a model of the noise. Processes are joined by a weighted mean, and by a sum of squares for effects whose sign changes with placement; no single process can raise a flag on a class.

**Rule.** A figure beyond 4.5 standard errors is *flagged*, and the operation is sampled again in at least eight new processes. The flag *stands* above 3.5 with the same sign, is *cleared* below 2.5 if the first estimate is excluded (below 1.5 for figures without a sign), and is *open* otherwise ([judge.py](judge.py)).

**Limits.** Every timed interval ends in a chain of instructions whose latency depends on their operands, which inserts a known delay without a branch. Five more groups of random inputs get +1, +4, −16 and +64 steps, and +64 steps in one call of sixteen; a step is one or a few cycles, or roughly 1/20,000 of a long call. The *detection limit* is the shift that is flagged nine times out of ten. It holds for a difference common to a class; a single unusual member among eight is diluted.

**Finer test.** Without classes, 256 random inputs are timed in every process. The figure is the r.m.s. difference among them that recurs from process to process; its limit is the size flagged half of the time. A flag is repeated in new processes on the same inputs, and stands above 3.5 or is cleared below 1.5.

**Verdicts.** *pass*: no flag stands or is open, and the inserted shifts were seen (the verdict names any limit that is missing). *differs*: a flag stands. *open*, *noisy*, *no classes*: nothing is claimed, as for an operation that does not run.

**Tests of the test.** Unless told not to, a run also times four controls ([controls.c](controls.c)): arithmetic in registers must pass, while two branches and a lookup in a large table must differ. [simulate.py](simulate.py) checks the rates of false flags and of detection on simulated times, and [plants.c](plants.c) has a leak for each history, kind of class and placement. [mutants.py](mutants.py) spoils the test in 35 places, and these checks notice each ([mutants.txt](mutants.txt)).

**What it does not see.** A pass holds for the classes tried, the core, the build and warm caches; the test observes only its own process. A lookup in a table that stays in the first-level cache usually passes; the taint tools find it. Where the clock is the constant-rate counter, any change in the core's frequency counts as time: on Zen 5 the finer test sees random inputs of the control on registers differ by 0.06 cycle in 5,000. That flag does not fail the run but indicates the scale at which a difference need not come from the code; on AMD the sampler can count core cycles instead ([options](#options)).

## Results

`cells.csv` has a line per operation and `figures.csv.gz` a line per class and figure.

| column | |
|---|---|
| cycles | time of a call |
| limit_shift, limit_scatter, limit_single | detection limits in cycles: all calls of a class, random inputs among themselves, one input |
| limit_late | the same as a percentage of calls that are 64 steps late |
| finer, finer_limit, finer_z, finer_flag | the finer test |
| varying | processes of the finer test in which inputs differ in a way of their own (not part of the verdict) |
| null_sd, null_max | the figures of the reference groups, which should look like a normal law |
| welch_max | dudect's statistic, for comparison |
| links, left_out | links of the code that were used; lines of `--accept` that apply |
| largest | the largest flags: class, history, figure, size (error) |

## Options

| option of run.py | |
|---|---|
| `--accept FILE` | classes that may differ, such as one that varies a public value; they are left out, and `--classes` times them alone |
| `--ssbd`, `--dit` | set these modes (speculative store bypass disabled, data-independent timing) for the sampling process |
| `--probe` | sorts calls by whether the core's other thread ran, with a probe after [Wong's measurement of the reorder buffer](https://blog.stuffedcow.net/2013/05/measuring-rob-capacity/) |
| `--options` | passes switches on to the sampler; `--options=-a` counts core cycles on AMD where the machine allows it |
| `--label`, `--cpus` | to be given on macOS, where calls count only on the performance cores |

[1] O. Reparaz, J. Balasch, I. Verbauwhede. Dude, is my code constant time? DATE 2017, ePrint 2016/1123.
