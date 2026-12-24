# x86step: single steps on x86-64

x86step runs a static x86-64 program inside a tool and shows the tool each instruction between two addresses, with the registers and the bytes that the instruction reads or writes. It is the counterpart of [armstep](../armstep/README.md) and needs a processor with AVX2; the tests need AVX-512.

    make                                    # cargo, a C compiler
    ../build/x86step-table PROGRAM TABLE
    ../build/x86step-count table=TABLE begin=0xADDR end=0xADDR -- PROGRAM ARGUMENTS
    bash selftest.sh                        # two minutes

A tool includes [step.h](step.h), defines the six functions declared at its head and is compiled with [flags.mk](flags.mk); [count.c](count.c) is a small one. The program runs freely up to the first address, where at least five bytes of code have to lie before any branch target. From there a copy of each instruction is executed on the processor, while jumps, calls, returns and system calls are interpreted. The general registers and the arithmetic flags are all that passes through memory, since the tool uses no other register. [src/main.rs](src/main.rs) decodes the code before the run, at every byte, with the crate [iced-x86](https://github.com/icedland/iced) 1.22.

The run stops at a signal, at a store to the program's code or any other change to it, and at any instruction missing from the table, including gathers and scatters, masks in vector registers, bit tests in memory by a register, repeated comparisons, and instructions that can set the direction flag. A masked access shows up as the full operand and its mask. The run fails if the table was written for another file or if the program exits without reaching the first address. A program that a signal ends gives the status 128 plus its number. No thread can be started while the program is being stepped.

## Tests

- With `kernel=1` a copy of the process runs the program's own code under the kernel's single steps (ptrace). After each step except a system call, `rdtsc` or `cpuid`, at which the copy is made anew, the address, the general, vector and mask registers, the flags and MXCSR must be equal.
- With `tries=1`, every instruction making one access through a base register, other than masked or repeated ones, branches and prefetches, is first run with the bytes named at either end of accessible pages and with one byte further out; it must not fault in the first case and must fault in the second. On read-only pages, writes must fault while reads must not.
- With `watch=`, count.c compares the writes, copies, masks, calls, returns and accesses to the thread's block with what happens in memory. Neither the address of a prefetch nor the operand of a masked load is tested.
- `selftest.sh` runs [forms.c](forms.c) with these options and with four planted writes to its code, then again after each of 17 changes to the tool. Every change must be detected; a run that reaches the five-minute limit is not counted.
