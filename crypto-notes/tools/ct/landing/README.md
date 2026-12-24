# landing: control-flow protection

landing tests that code runs where control flow is protected by landing pads (Arm's BTI, Intel's IBT), shadow stacks (Intel's SHSTK, Arm's GCS) and signed return addresses (Arm's PAC). Compilers see to this when asked; assembly and raw machine code have to do so themselves.

    make
    python3 landing.py read OBJECT... [--only REGEX] [--marks 'IBT SHSTK BTI']
    python3 landing.py step ADAPTER.so[:ARG]... [--only REGEX] [--data REGEX] [--inputs classes.py] [--accept FILE]
    python3 landing.py real ADAPTER.so[:ARG]... [--run 'qemu-aarch64 -cpu max']
    python3 landing.py step|real --program [--accept FILE] [--run EMULATOR] -- PROGRAM ARGUMENT...

| mode | test |
|---|---|
| read | Each visible symbol of the code begins with a pad, and the object carries exactly the marks that `--marks` names. A system enforces a protection only if all objects of a program are marked, so a false mark crashes the program and a missing one takes the protection from it. On AArch64 local functions count too, since a linker may reach them through a veneer. |
| step | Each operation is stopped at the calls, returns and indirect jumps of the adapter's file. An indirect branch within the file has to land on a pad of its kind (*nopad*), and a return has to go behind the latest open call (*unpaired*). No support by the processor is needed. |
| real | The processor or an emulator guards the file's pages (AArch64 with BTI) and authenticates pointers if it can. |

The adapter is built with `-fcf-protection` or `-mbranch-protection=standard`, in Rust with `-Zcf-protection=full` or `-Zbranch-protection=bti,pac-ret`. Rust's standard library comes without pads, so it is built as well (`-Zbuild-std`).

An operation is called on random inputs and once on every [case and relation](../README.md#adapters), or only once with `--first`. Under `--program` the file is a program, for instance one that runs a note's vectors, and the system's start files are excused. `--data` names the tables in executable sections, as for [float](../float/README.md). The file of `--accept` holds one regular expression per line, searched in `lib set op: report`.

Steps follow the threads of a single process. They do not see where code outside the file calls back, and they report long jumps, exceptions and signal handlers as unpaired. A program that handles SIGILL itself hides faults from `real`.

`selftest.sh` runs the calls of [plants.S](plants.S) and, where the processor enforces pads, compares the steps with it.
