# armtaint: taint tracking on AArch64

armtaint reports every branch, address and variable-time instruction that a secret reaches in one call of AArch64 code, including NEON, cryptographic and some SVE2 instructions. It steps through the call with [armstep](../armstep/README.md) and is the counterpart of [steptaint](../steptaint/README.md).

    sudo apt install llvm
    make
    ./link.sh OUT NAME adapter.c FILES...      # the static program OUT/NAME
    python3 armtaint.py OUT/NAME[:ARG]... [--only REGEX] [--inputs classes.py] [--accept FILE] [--dit] [--callers] [--one-path] [--forms] [--kernel]

A taint bit is attached to every byte of registers and memory, and to the flags and FPSR. [rules.py](rules.py) reads the program with llvm-objdump and writes one rule per instruction, which [follow.h](follow.h) applies. The call runs on the host processor unless `RUN='qemu-aarch64 -cpu max,sve256=on'` substitutes an emulator, for other machines, for instructions that the processor lacks and for SVE vectors of up to 512 bits. `STEP` passes options to armstep; with `--kernel`, each step is compared with the kernel's.

Operations run on random public inputs and on those of each [case and relation](../README.md#adapters). Bytes passed to `ct_public` lose their taint and are replaced by those of the first run. Since getrandom returns fixed public bytes, secret randomness has to be an input.

## Reports

| report | a secret reaches |
|---|---|
| branch, target | a conditional branch, or the target of a jump, call or return |
| address | a base, an index, the stack pointer or the bounds of a predicate |
| shift count, variable time | the count of a shift by register; a division or floating-point arithmetic |
| system call, mode | an argument or the bytes of a write (a call that `harmless` in taint.c does not list is always reported); the value written to DIT |
| DIT off | (with --dit) a function while DIT is clear; --callers adds the nearest of the last six calls that has a line of source outside Rust's library and the entries of its allocator, or `?` |
| unknown instruction, absent | (an instruction without a rule ran; the processor lacks an instruction) |
| second thread, shared memory, accesses not as expected | (the program has started a thread or mapped memory that may have a second address; rule and armstep differ on the size or direction of an access) |
| rule | (two calls differ in a value that the rules left untainted) |
| path | (with --one-path, calls on other secrets differ in an instruction or address, at accepted places too) |
| empty | (no secret reached the output, or random inputs were refused) |

The file of `--accept` has one regular expression per line, searched in `lib set op: kind: function file:line [instruction]`; reports in the table down to DIT off are the only ones that can be accepted. An accepted branch or address declares its outcome public, and what follows from that outcome is not tainted; `--one-path` tests that it is the same for other secrets. Tainted bytes left in registers, stack and other memory are counted but not reported; [scan](../scan/README.md) checks for them.

## How the rules are tested

A call without reports takes the same path and addresses for every value of the secrets, given its public inputs, if the rules are sound ([the argument](../steptaint/README.md#why-a-clean-run-covers-all-secrets)). The rules are not proved; they are tested in four ways.

- Every operation runs on two random secrets and on zeros; until a secret sends the runs different ways, they must agree on each untainted byte that an instruction writes to a register or the flags.
- [trials.py](trials.py) decodes all data-processing words and runs each form that has a rule (roughly 6,500) four times on partly secret registers, under the same comparison.
- Every function in [leaks.c](leaks.c) must receive the report that its name states. `selftest.sh` runs these functions, the trials and the [tests of armstep](../armstep/README.md#how-it-is-tested); a complete run needs SVE2, SHA-3 and I8MM, or `RUN`.
- [mutants.py](mutants.py) alters the tool and armstep in 123 ways; `selftest.sh` must fail on every one, within fifteen minutes. A full pass needs a processor with SVE2, since some changes are exposed only by the kernel's steps.
