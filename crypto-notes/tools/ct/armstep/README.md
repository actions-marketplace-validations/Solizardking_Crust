# armstep: single steps on AArch64

armstep runs a static AArch64 program one instruction at a time and shows a tool each instruction, the registers and the bytes that it reads or writes. [armtaint](../armtaint/README.md) is built on it. Under armtaint a core steps roughly 35 million instructions per second. On another machine, or for a length of SVE vectors that the processor lacks, the tool runs under `qemu-aarch64` ten times more slowly.

A tool is one C file that includes [step.h](step.h), defines the six functions declared at its head and is compiled with the flags in [flags.mk](flags.mk).

    TOOL [hwcap=MASK] [hwcap2=MASK] [midr=VALUE] [stack=MIB] [kernel=1] [options of the tool] -- PROGRAM ARGUMENTS

## How it steps

The tool loads the program into the process it runs in. Since it uses only general registers and no library, vector registers, predicates, FPCR, FPSR, DIT and the thread pointer stay in the processor. For each instruction, [run.h](run.h) loads the program's general registers and flags, has the processor execute a copy of the instruction, and stores them back. One of x19 to x27 that the instruction does not name is set aside for the way out.

Branches, `adr` and `adrp` are interpreted. A load from a literal goes through a register. Exclusive loads and stores become accesses without the monitor, with the stores always succeeding. Return addresses are not signed. A branch through a signed pointer ends the run unless it is `retaa` or `retab`. [access.h](access.h) computes the bytes accessed from the instruction word for the loads, stores and atomic operations of the base and SIMD instruction sets up to Armv8.4 (`ldraa` and `ldrab` excepted), for `dc zva`, and for SVE's `ld1`, `st1`, `ld1r`, `ldr` and `str` under predicates that select the first elements. Other forms are marked as not decoded.

Stepping covers the entire run, or begins whenever the program reaches an address that the tool names and continues until the tool lets it run freely. During stepping no signal reaches the program, its changes to handlers and masks have no effect, and `clone` and `execve` fail. A jump outside the program's code, a store to it or an earlier change of it ends the run. The run fails if the program calls `exit_group` without reaching the address. For runs to be comparable, getrandom returns fixed bytes, the heap and new mappings receive fixed addresses and the kernel's vDSO is hidden. To this end, every word in the code that reads as `svc` becomes a branch, even if it is data. `/proc/self/exe` names the tool. `hwcap` and `hwcap2` mask the features that the kernel passes to the program, with FEAT_MOPS always hidden, and `midr` gives the value that the program reads from MIDR_EL1.

## How it is tested

- With `kernel=1` a copy of the process runs the program's own code under ptrace. After each single step of the kernel, the address, the general registers, the flags, FPSR and the low 128 bits of the vector registers have to equal the tool's. System calls, exclusive accesses, signing and reads of the clock or MIDR_EL1 are not compared. This mode requires the processor itself.
- [tries.c](tries.c) enumerates every value of the upper 22 bits of load and store instructions, roughly 470,000 words that a processor runs. Each has to run when the bytes named begin or end next to a page without access, to fault when moved out by one byte (not tried with `sp` as the base), to fault on read-only pages if and only if it writes, and to change all bytes named if it is a store.
- The [self-test of armtaint](../armtaint/README.md#how-the-rules-are-tested) runs both, and its mutants also alter these files.
