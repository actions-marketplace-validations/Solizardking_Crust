# `crust cu-report`: static sBPF CU profile

`crust cu-report` reads a compiled sBPF ELF and prints a static compute-unit
(CU) profile. It disassembles the text, counts instructions, walks the
control-flow graph from the entry, and flags spill, copy, division and call
sites. It does not execute the program. LiteSVM receipts remain the measured
CU; this report is the instruction count those receipts are counting.

On Solana each executed sBPF instruction costs 1 CU. Syscall extra cost, CPI
callee cost, and unbounded loops are dynamic and are marked that way.

The parser accepts:

- Crust lowerings (`sbpf-token`, `sbpf-wide-expr`, `sbpf-draft-amm`, and the
  other `sbpf-*` targets): compact ELF64, one executable `PT_LOAD`, code after
  the 120-byte header. `sbpf-hello` has a second read-only segment; the
  profiler uses the executable one.
- Rust-built Pinocchio, Anchor and Steel ELFs: section headers when present
  (`.text`), otherwise the executable program header, including
  `llvm-objcopy --strip-all` images whose text is not at offset 120.

## Usage

From the repository root:

```sh
python3 -m crustcli compile stdlib/token.crust --target sbpf-token --out /tmp/token.so
python3 -m crustcli cu-report /tmp/token.so
python3 -m crustcli cu-report /tmp/token.so --asm
python3 -m crustcli cu-report /tmp/token.so --json
```

`./crust cu-report …` is the same client.

Side-by-side comparison, for example a Crust CTC1 ELF against another build:

```sh
python3 -m crustcli compile native/examples/dot5.crust --target sbpf-wide-expr --out /tmp/dot.so
python3 -m crustcli cu-report /tmp/dot.so --compare /tmp/other.so
python3 -m crustcli cu-report /tmp/dot.so --compare /tmp/other.so --json
```

`--compare` reports right minus left: ELF bytes, `.text` bytes, instruction
count, static CU min/max, spills, redundant moves, div/mod sites, and calls.
A CU delta is omitted when either side's bound is not static. Path analysis
starts at the ELF entry point, which is not always slot 0.

Exit codes: **0** report written; **2** the file is not a usable sBPF ELF;
**3** the path cannot be read.

## What the report contains

| Field | Meaning |
|---|---|
| ELF bytes / `.text` bytes / instruction count | Static size. `lddw` is one instruction and two slots. |
| CU min / max | Shortest and longest terminating paths from the entry, 1 CU per instruction. |
| Instruction floor | The CU min, marked `static` when a terminating path exists. |
| Path breakdown | Listed when the DAG has at most 32 terminating paths; otherwise `many`. |
| Spills | `ldx*` / `stx*` / `st*` against `r10`, the frame pointer. |
| Redundant moves | Identity `mov64 rX, rX`, duplicate consecutive copies of the same width, dead copies in a straight-line block. `mov32 rX, rX` truncates and is not an identity. |
| Div/mod | Every `div` and `mod`, 32-bit and 64-bit. |
| Calls | sBPF v3/v4 internal calls (`src = 1`) and syscalls (`src = 0`); legacy calls resolved through ELF function symbols when present, otherwise marked unresolved. `callx` target register follows the ELF version: imm on v0/v1, src on v2, dst on v3/v4. |

`--json` emits schema `crust/cu-report/v1` (or `crust/cu-report-compare/v1`)
with sorted keys, so two runs on the same bytes match. `--asm` adds the
decoded listing.

A Clean Room run that has both a `.crust` sBPF ELF and a Pinocchio, Anchor,
or Rust reference ELF pins that compare receipt next to
`crust/replay-vectors/v1`. See [research/clean-room/README.md](../research/clean-room/README.md).
The compare is a static instruction count, not a LiteSVM measurement.

## How to read the bounds

- **Static** min/max: every reachable path terminates and there is no `callx`.
  The CTC1 token lowering is in this class: reject can exit in 4 instructions,
  the success path is 95, matching the 95 CU LiteSVM accept measurement of
  that ELF (instruction CU only; this program makes no syscalls).
- **Unbounded** max: a cycle is reachable. The draft AMM `muldiv` helper
  contains the Knuth digit-correction loop, so the maximum is not a finite
  static number. The minimum is still the shortest reject.
- **Dynamic** max: a `callx` target is unknown, a legacy `call` cannot be
  resolved, or a reachable branch exceeds the nested-call bound. The numeric
  value, when present, is not a proven upper bound. `--compare` leaves the
  CU max delta empty unless both sides are static.

A data-dependent kernel such as the checked dot product has a static min and
max over its branches (zero left factor skips a multiply check). The mean
41.876 kernel CU in [the dot-product note](dot-product-cu.md) is a measured
average over inputs, which this static report does not replace.

## Scope

This is a developer profiler for local ELFs. It is not a proof, not a fee
quote, and not a claim about a deployed program. Measured CU still comes from
LiteSVM replay (`native/dot_bench.py`, `native/token_replay.py`, and the
benchmark harnesses).
