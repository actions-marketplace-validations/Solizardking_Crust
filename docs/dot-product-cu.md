# The dot product in Crust, measured on sBPF

The usual way to optimize a CPU dot product has four steps. Fix the machine. Count the work. Know the hardware ceiling. Then measure each version and read what the compiler emitted. This page applies the same four steps to Crust on Solana's sBPF VM, where the measuring stick is compute units (CU), not GFLOP/s.

```sh
python3 native/dot_bench.py          # JSON receipt: CU per variant, floors, pins
python3 native/dot_bench.py --asm    # the emitted kernel, disassembled
python3 -m crustcli compile native/examples/dot5.crust --target sbpf-wide-expr --out /tmp/dot.so
python3 -m crustcli cu-report /tmp/dot.so --asm   # static ELF size, path CU, spills
python3 -m unittest tests.test_native_dot  # parity with the interpreter, and the floor, in LiteSVM
```

Everything runs locally in LiteSVM (solders 0.29.0). Nothing touches a cluster, a wallet or an RPC.

## 1. The machine

| CPU study | Crust on sBPF |
|---|---|
| Pin to one P-core with `taskset` because clocks and cores vary | One executed instruction costs 1 CU, deterministically. Nothing needs pinning and there is no noise to average out. |
| AVX2 gives 8 f32 lanes; FMA | No SIMD and no float unit. Every register is a 64-bit scalar. |
| Pin the compiler and flags | Pin the toolchain: the Crust commit, Python and LiteSVM versions, recorded in the receipt's `pins`. A different patch version can change a digest even when the program doesn't change. |

## 2. Count the work

The source is [`native/examples/dot5.crust`](../native/examples/dot5.crust):

```rust
fn dot5(a0: u64, b0: u64, a1: u64, b1: u64, a2: u64, b2: u64,
        a3: u64, b3: u64, a4: u64, b4: u64) -> u64 {
    a0 * b0 + a1 * b1 + a2 * b2 + a3 * b3 + a4 * b4
}
```

The vectors are u64 because sBPF has no floats. The `sbpf-wide-expr` ABI carries ten instruction words, so n = 5. Each pair is 16 bytes in, one multiply and one add. The whole call is 80 bytes and 2n − 1 = 9 operations.

**The floor.** Each element must be loaded (2 instructions), multiplied (1) and accumulated (1, except the first). That gives an unchecked floor of 4n − 1 = 19 instructions. Crust arithmetic is checked, though, so a native program has to reject exactly where the interpreter traps:

- a multiply's overflow test is `b > MAX / a` when `a ≠ 0`: 4 instructions (`jeq`, `mov`, `div`, `jgt`), or 1 when `a = 0`;
- an add wraps iff the sum is below an operand: 1 `jgt`.

For n = 5 with no zero factors, the checked floor is 19 + 20 + 4 = 43 CU. The ABI guards, the result store and `exit` add a fixed 23 CU. We measure that overhead with a one-load program and subtract it.

## 3. Measure, one change at a time

There are 2,000 inputs (seed `0xD07`): 1,716 accepted and 284 overflow cases. Each variant is compiled from Crust source and checked word for word against the interpreter, including every rejection.

| Variant | What changed | Mean CU | Kernel CU | Kernel ÷ floor | ELF bytes |
|---|---|---:|---:|---:|---:|
| v0 frame copies | All ten parameters copied to the stack, each product spilled to a `let` | 94.876 | 71.876 | 1.716 | 904 |
| v1 direct params | Parameters read from the instruction where they are used | 74.876 | 51.876 | 1.239 | 744 |
| v2 one expression | One expression, so operands stay in registers r2–r9 | **64.876** | **41.876** | **1.000** | **664** |
| fixed point 1e9 | `muldiv(a, b, 1e9)` per term (Q9, 128-bit products) | 303.639 | 280.639 | – | 2,248 |

The mean floor is 41.876 rather than 43 because zero left factors take the 1-instruction path. v2 runs at the floor on every accepted input, and `test_native_dot` asserts this per input. The differences are exact: dropping the ten parameter load/store pairs saves 20 CU, and dropping five product spills saves 10 CU. The size also falls because the 131-instruction `muldiv` helper is now emitted only when something calls it.

## 4. Read the asm

`--asm` prints the kernel. One element, from the end of v2:

```
54  ldxdw  r3, [r1+10464]    ; a4
55  ldxdw  r4, [r1+10472]    ; b4
56  jeq    r3, 0, +3         ; a4 = 0: product is 0, skip the check
57  mov    r0, -1
58  div    r0, r3            ; MAX / a4
59  jgt    r4, r0, reject    ; b4 > MAX / a4: overflow
60  mul    r3, r4
61  add    r2, r3
62  jgt    r3, r2, reject    ; the sum wrapped
63  stxdw  [r1+96], r2       ; the result
```

There is nothing left to remove inside the kernel without dropping a check. The remaining cost is the 23 CU of fixed ABI checks (account count, writability, data length, instruction length, and the owner compared in four words), which this profile shares with every finance program.

## What carries over to our other work

- **Count the floor before optimizing.** For a checked sBPF kernel, the floor is loads + ALU + one test per check. The finance and percolator lanes can report "kernel ÷ floor" the same way.
- **Keep values in registers; spill only across calls.** The new lowering spills a left operand only when its right-hand side calls `muldiv`, because the call clobbers r0–r8.
- **Fixed point is where the cost is.** At 303.6 CU, the 128-bit `muldiv` is about 56 CU per term, more than the whole integer dot product. The obvious next step is a `muldiv` path specialized for a constant divisor. It is not done here.
- **Pin, then compare.** CU need no core pinning, but digests do depend on the toolchain. That is the same lesson as the Python patch version in the Rootbit joint replay.

## Scope

`sbpf-wide-expr` remains an experimental profile. It handles straight-line u64 functions with at most ten arguments and no control flow, and expressions up to eight registers deep (deeper ones fail at compile time). These numbers describe this ABI and these inputs only, and are not a claim about any deployed program.
