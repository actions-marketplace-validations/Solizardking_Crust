# scan: what a call leaves behind

scan lists the bytes of registers and memory that depend on a secret after a call has returned. It runs on Linux, on x86-64 (with x87, AVX and AVX-512 state) and AArch64 (with SVE state).

    make
    python3 scan.py ADAPTER.so[:ARG]... [--only REGEX] [--inputs classes.py] [--accept FILE] [--cold]

Each call runs in a fork of one process, on a fresh stack, with the same public inputs and another secret: one member of every class of [inputs.py](../inputs.py) and the complement of the first. After a call, all registers, all writable memory and the mappings of no file are compared with what the first call left. This is repeated with the public inputs of each [case and relation](../README.md#adapters).

| report | meaning |
|---|---|
| registers, vectors | a general register, the flags, a vector, mask or floating-point status register differs |
| stack, heap, data, memory, input | so does a byte of the stack, of a heap block (freed or not), of a loaded file's data, of another mapping, or a public byte of the input |
| unsteady-PLACE | two calls on equal inputs differ, so the adapter has a source of randomness that is not an input |
| changed | a register of the caller, MXCSR, FPCR or DIT is not restored, or the count of public bytes follows the secret |
| allocation | the sizes of heap or mappings follow the secret |
| empty | too few calls were compared, random inputs were refused, or no secret reached the output; cannot be accepted |
| few | too few calls were compared for a case or relation |

The file of `--accept` has one regular expression per line, searched in `lib set op: report` for every register or symbol of the report.

The comparison leaves out the output, the secret inputs, the status and unsteady bytes, along with calls whose status or allocation differs from the first call's. The bytes that a call passes to `ct_public` are replaced by those the first call passed, so that all calls follow one path, and earlier copies of such bytes (eight or more in a row) are not counted. The heap never reuses a block.

The test sees the secrets it tries, and misses a leftover equal for all of them. One call precedes all the others, so what only that call leaves, like a key kept at first use, also goes unnoticed. `--cold` leaves that call out. The test does not look at signal frames, other threads, memory that the call unmaps or AMX tiles.

`selftest.sh` runs the calls of [plants.c](plants.c), which leave a secret in each place or only seem to.
