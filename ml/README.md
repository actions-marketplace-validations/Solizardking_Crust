# Crust ML: lane-proved binary64 kernels

Crust ML generates matrix-product and Linear-training kernels for fixed
shapes, checks them before compiling, and measures them on the workloads the
[Boros](https://github.com/Solizardking/boros) framework publishes.

## What it is

- `ml/kernels.py` builds a **schedule** for each shape: for every tile of
  outputs, the register operations of one step. The C is printed from that
  schedule; none of the kernel body is written by hand.
- `verify/lanes.py` executes the same schedule symbolically and checks every
  output lane against the scalar loop `acc = acc + a[i,t] * b[t,j]`, in index
  order. An edit that reorders the sum, uses the wrong operand, drops a step
  or fuses the multiply-add is rejected before anything is compiled.
- `ml/build.py` emits a benchmark program that speaks the Boros native
  protocol, so the same references check it.
- `ml/reference.py` holds the ordered binary64 references. Their SHA-256
  digests equal the ones Boros recorded for its own run.

Three lanes are built:

| Lane | Instructions | Accumulation | Output check |
| --- | --- | --- | --- |
| `crust` | AVX2, no FMA | separate multiply and add | bit for bit |
| `crust_avx512` | AVX-512, no FMA | separate multiply and add | bit for bit |
| `crust_fused` | AVX-512 with FMA | fused multiply-add | rel 1e-10, abs 1e-11 |

`crust` uses the instruction set of the Boros reference machine. The fused
lane computes matrix products only and is not bit-identical to the scalar
loop; it is held to the tolerance Boros applies to PyTorch, NumPy and Candle.

## Results

[Receipt](receipts/boros-comparison.json): 18 rounds on one pinned CPU of an
Intel Xeon at 2.1 GHz, GCC 13.3, order rotated and reversed between rounds,
every sample kept. Median microseconds; lower is faster.

**Same machine.** The fastest Crust lane against each framework:

| Workload | Crust | Lane | Candle | NumPy | PyTorch |
| --- | ---: | --- | ---: | ---: | ---: |
| Product 13 × 17 × 11 | **0.26** | exact, AVX2 | 0.91 | 1.23 | 1.75 |
| Product 32 × 32 × 32 | **0.87** | fused | 2.46 | 1.98 | 2.63 |
| Product 64 × 64 × 64 | **6.46** | fused | 14.57 | 7.93 | 8.17 |
| 20 SGD steps, 4 × 3 × 2 | **0.78** | exact, AVX-512 | 70.42 | 168.06 | 459.86 |
| 20 SGD steps, 32 × 16 × 8 | **6.82** | exact, AVX-512 | 104.10 | 209.71 | 485.82 |
| Reverse mode, 4 × 3 × 2 | **0.83** | exact, AVX-512 | 252.22 | n/a | 1557.34 |
| Reverse mode, 32 × 16 × 8 | **12.20** | exact, AVX-512 | 338.28 | n/a | 1549.01 |

Crust is fastest on all seven. With exact lanes only, Crust is still fastest
on five; the bit-exact 32 × 32 × 32 product (1.54) beats all three, and the
bit-exact 64 × 64 × 64 product (12.10) is slower than NumPy and PyTorch,
whose BLAS uses fused multiply-add.

**Against Boros.** Boros was not rebuilt here: its pinned Rattle compiler
bootstrap needs several hours and 32 GiB. These are its published medians
(commit 8a1a3046, Intel Core i5-14400), next to Crust's exact lanes.

| Boros row | Crust AVX2 | Crust best exact | Boros published |
| --- | ---: | ---: | ---: |
| Product 13 × 17 × 11, kernel | 0.26 | 0.26 | 0.30 |
| Product 13 × 17 × 11, checked | 0.33 | 0.33 | 0.35 |
| Product 32 × 32 × 32, kernel | 2.09 | 1.54 | 1.80 |
| Product 32 × 32 × 32, checked | 2.55 | 1.76 | 2.06 |
| Product 64 × 64 × 64, kernel | 16.44 | 12.10 | 14.26 |
| Product 64 × 64 × 64, checked | 18.51 | 13.51 | 15.20 |
| Training, 4 × 3 × 2 | 0.81 | 0.78 | 2.98 |
| Training, 32 × 16 × 8 | 12.42 | 6.82 | 15.13 |
| Reverse mode, 4 × 3 × 2 | 0.88 | 0.83 | 11.17 |
| Reverse mode, 32 × 16 × 8 | 16.75 | 12.20 | 45.05 |

How to read it:

- The two machines differ. The same plain C loop takes 111.8 µs here and
  48.1 µs on the Boros machine for the 64 × 64 × 64 product, so this machine
  is about 2.3 times slower on scalar code.
- **Raw time, best exact lane:** Crust is ahead on all ten rows. Five of
  those use AVX-512, which the Boros machine does not have.
- **Raw time, AVX2 only:** Crust is ahead on six rows and behind on the four
  larger products, on the slower machine.
- **Relative to a control that ran on both machines** (the same Candle source
  and the same C loop), AVX2-only Crust is ahead on all ten rows. For the
  checked 64 × 64 × 64 product, Crust takes 0.17 of the C control's time and
  Boros 0.32.

## What is and is not shown

- The lane check covers the schedule the C is printed from. GCC and the
  intrinsics are trusted; `test_ml` compiles the kernels and compares output
  bits with the ordered reference on fixtures, random values and edge values
  (signed zero, subnormals, cancellation, large magnitudes).
- Training and reverse mode use the proved products; their element-wise
  steps are plain C checked by bit-exact output only. Reverse mode records a
  five-node tape each step and walks it backwards.
- Timings are one machine and one compiler. They are not a proof about speed.
- Not matched yet: Boros's ReLU networks, momentum state, signed handoff,
  threads and the Optdigits classifier.

## Reproduce

```sh
python3 -m ml.build out                 # lane-check, emit and compile all three lanes
python3 -m unittest tests.test_ml
gcc -O3 -ffp-contract=off -std=c11 BOROS/benchmark/native.c -o native_c
python3 -m ml.bench out.json --native-c ./native_c --candle ./boros-candle-bench --numpy --torch
```

`BOROS` is a checkout of Boros at 8a1a3046; the Candle binary is built from
its `benchmark/candle`. Needs GCC and an x86-64 CPU with AVX2 (AVX-512 for
two of the lanes).
