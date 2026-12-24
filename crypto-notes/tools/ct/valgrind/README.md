# valgrind: taint tracking by Memcheck

As in Langley's [ctgrind](https://github.com/agl/ctgrind), the secret inputs of a [ct.h](../ct.h) adapter are marked as undefined; Valgrind's Memcheck reports each branch, address, division and floating-point operation that depends on them. The tool runs on x86-64 (without AVX-512) and AArch64 (without SVE and SHA-3), tracks individual bits, and observes the paths taken by two members of each class of inputs.

    curl -O https://sourceware.org/pub/valgrind/valgrind-3.27.1.tar.bz2
    bash build.sh valgrind-3.27.1.tar.bz2 ~/valgrind && export PATH=~/valgrind/bin:$PATH
    make
    python3 taint.py adapter.so[:arg]... [--inputs classes.py] [--accept FILE] [--only REGEX]
    bash selftest.sh

Reports are *branch*, *value* (an address, a target or an operand of a division), *floating point*, or Memcheck's terms for memory faults. Each line in the file of `--accept` is a regular expression, searched in `lib set op: report: place`. A run also fails if the marks reach neither the output, the status nor `ct_public`, if random inputs are refused or if a call does not return. Fresh heap memory counts as secret, also in the test that the marks arrive.

Conditional moves and selections between registers are taken to run in constant time. The address of a prefetch or of a cache operation, a load into `xzr` and the mask of `pext` are not reported; [steptaint](../steptaint) and [armtaint](../armtaint) are there for these.

## The build

Memcheck was built to find the use of uninitialised memory, and a few of its choices are unsuited to secrets. [build.sh](build.sh) changes them in the pinned source:

- On AArch64 the carry that `adcs` and `sbcs` read and the choice of `ccmp` lie in words that a stock Memcheck treats as defined. The build follows them ([flags-aarch64.edit](flags-aarch64.edit)).
- Two branches to one place stay apart, since a public condition can hide a secret one when they are joined, and a load whose value is overwritten unused is kept ([blocks.edit](blocks.edit)).
- On x86-64 the flags that `inc`, `dec` and rotations keep, the direction flag and the rounding modes are followed ([flags-x86.edit](flags-x86.edit)).
- A `cmov` from memory under a marked condition is reported as a branch, since a processor may skip its load ([cmov.edit](cmov.edit)).
- Divisions and floating-point arithmetic on marked values are reported. A reported value keeps its marks, and the stack keeps its marks over calls and returns ([operations.sh](operations.sh)).

The last of these changes needs a program that runs on a separate stack, as taint.c does. `PLAIN=1 bash build.sh` leaves it out, for a Valgrind that runs any program; `PLAIN=divisions` does the same and still reports divisions of integers. On AArch64 the build also hides the feature bit for SHA-512, which some programs take as a sign of the SHA-3 instructions that Valgrind does not run ([hwcap.edit](hwcap.edit)).

[leaks.c](leaks.c) plants a leak for every change of the list, and selftest.sh fails on an unmodified Valgrind. [bits.leaks](bits.leaks) follows a single secret bit through sums, products, shifts, comparisons and roundings.
