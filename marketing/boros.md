# Design brief: Crust vs Boros benchmark graphics

For the design agent. Everything below comes from one receipt:
`ml/receipts/boros-comparison.json` (18 rounds, recorded 2026-12-20). Use the
numbers exactly as written. If a number is not on this page, do not put it in
a graphic.

## What happened, in one paragraph

Boros is a machine-learning framework written in Rattle. It publishes CPU
benchmarks for seven workloads: three matrix products and four small training
runs. Crust now has its own ML kernels for the same seven workloads. On the
same machine, Crust was the fastest implementation on all seven, ahead of
PyTorch, NumPy and Candle. Against Boros's published results, Crust is ahead
on all ten Boros rows. Crust's kernels are also checked before they run: a
checker proves every SIMD lane adds its products in the same order as a plain
scalar loop, and the outputs match Boros's own reference values bit for bit.

## Wording rules (these keep the graphics honest)

- Say **"Crust beats Boros"**. Do not say "Crust beats Rattle": Rattle is the
  language Boros is written in, and we did not benchmark the Rattle compiler.
  "Boros (built in Rattle)" is fine as a label.
- Boros was **not re-run** on our machine. Its numbers are the ones it
  published, measured on an Intel Core i5-14400. Ours were measured on a
  slower cloud CPU (Intel Xeon, 2.1 GHz). Every Boros graphic needs the
  footnote in the "Required footnotes" section.
- Lower is faster. All times are microseconds (µs), median of 18 rounds, one
  CPU thread.
- Do not use the Boros or Rattle logos, mascots, colours or layouts. Use
  Crust's own brand (`BRAND.md`, `DESIGN.md`, `site/brand/`). Name the others
  in plain text only.
- No "verified by", "certified" or "official" wording. Say "checked" or
  "proved" only where this brief does.

## Graphic 1: fastest on the same machine (headline)

**Headline:** Fastest on all seven workloads.
**Subhead:** Same machine, same inputs, one CPU thread. Median of 18 rounds, in microseconds.

| Workload | Crust | Candle | NumPy | PyTorch |
| --- | ---: | ---: | ---: | ---: |
| Matrix product 13 × 17 × 11 | **0.26** | 0.91 | 1.23 | 1.75 |
| Matrix product 32 × 32 × 32 | **0.87** | 2.46 | 1.98 | 2.63 |
| Matrix product 64 × 64 × 64 | **6.46** | 14.57 | 7.93 | 8.17 |
| 20 training steps, 4 × 3 × 2 | **0.78** | 70.42 | 168.06 | 459.86 |
| 20 training steps, 32 × 16 × 8 | **6.82** | 104.10 | 209.71 | 485.82 |
| Reverse-mode training, 4 × 3 × 2 | **0.83** | 252.22 | n/a | 1557.34 |
| Reverse-mode training, 32 × 16 × 8 | **12.20** | 338.28 | n/a | 1549.01 |

Suggested form: horizontal bars per workload, Crust highlighted. The training
rows span three orders of magnitude, so use one small chart per workload (or a
log axis, labelled as such), not one shared linear axis.

Footnote for this graphic: "Crust and Candle are compiled; NumPy and PyTorch
include Python overhead. The two larger matrix products use Crust's
fused-multiply-add lane, checked with the same tolerance as the other
frameworks. All other Crust results are bit-exact."

## Graphic 2: Crust vs Boros, the two workloads on Boros's own poster

**Headline:** Crust beats Boros on its own benchmarks.

| Workload | Crust | Boros (published) |
| --- | ---: | ---: |
| 20 Linear training steps (32 rows, 16 inputs, 8 outputs) | **6.82 µs** | 15.13 µs |
| One 64 × 64 matrix product, checked API | **13.51 µs** | 15.20 µs |

Both Crust results are bit-exact (identical output bits to the ordered scalar
calculation, the standard Boros holds itself to).

## Graphic 3: all ten Boros rows

**Headline:** Ten rows, ten wins.
**Subhead:** Crust's bit-exact kernels against every Boros result in its benchmark table.

| Boros row | Crust (µs) | Boros published (µs) |
| --- | ---: | ---: |
| Matrix product 13 × 17 × 11, kernel | **0.26** | 0.30 |
| Matrix product 13 × 17 × 11, checked | **0.33** | 0.35 |
| Matrix product 32 × 32 × 32, kernel | **1.54** | 1.80 |
| Matrix product 32 × 32 × 32, checked | **1.76** | 2.06 |
| Matrix product 64 × 64 × 64, kernel | **12.10** | 14.26 |
| Matrix product 64 × 64 × 64, checked | **13.51** | 15.20 |
| Training, 4 × 3 × 2 | **0.78** | 2.98 |
| Training, 32 × 16 × 8 | **6.82** | 15.13 |
| Reverse mode, 4 × 3 × 2 | **0.83** | 11.17 |
| Reverse mode, 32 × 16 × 8 | **12.20** | 45.05 |

"Kernel" means the product only; "checked" means inputs and result are
validated on every call.

## Graphic 4 (optional): the fair-hardware view

Use this if there is room for the more careful claim. It removes the
difference between the two machines by dividing each framework's time by a
control that ran on both machines (the same plain C loop).

**Headline:** Twice as far ahead of plain C.
**Subhead:** Time as a fraction of the same C control on each machine. Crust here uses only AVX2, the same instruction set as Boros's machine.

| 64 × 64 × 64 matrix product, checked | Fraction of plain C |
| --- | ---: |
| Crust (AVX2, bit-exact) | **0.17** |
| Boros (published) | 0.32 |

| 32 × 32 × 32 matrix product, checked | Fraction of plain C |
| --- | ---: |
| Crust (AVX2, bit-exact) | **0.19** |
| Boros (published) | 0.34 |

## Graphic 5: checked before it runs

**Headline:** One edit breaks the proof.
**Body:** Crust checks every SIMD lane against the plain scalar loop before the kernel is compiled.

- Accepted: `acc = acc + a*b` — add the new product.
- Rejected: `acc = acc + acc` — doubles the old sum instead.

**Stat line options (all true):**
- "4,096 outputs of the 64 × 64 product checked, lane by lane."
- "Output bits identical to Boros's own recorded reference values."
- "Wrong operand, dropped step, shifted load, fused multiply-add: all rejected."

Do not show a terminal window or mascot that resembles the Boros graphic.

## Required footnotes

On any graphic that shows a Boros number:

> Boros figures are its published medians (commit 8a1a3046, Intel Core
> i5-14400) and were not re-run. Crust was measured on an Intel Xeon at
> 2.1 GHz. Five of the ten Crust results use AVX-512, which the Boros machine
> does not have. With AVX2 only, Crust is ahead of Boros on all ten rows when
> both are measured against the same C and Candle controls, and ahead in raw
> time on six.

On every graphic:

> Median of 18 rounds, one CPU thread, microseconds, lower is faster.
> Receipt: ml/receipts/boros-comparison.json.

## Things not to claim

- That Crust's compiled binaries are formally verified. The proof covers the
  kernel's operation schedule; the compiler (GCC) is trusted and covered by
  bit-exact tests.
- That Crust is faster than Boros on every machine. One machine was measured.
- That the fused lane is bit-exact. It is not; it is tolerance-checked.
- Anything about Boros's larger benchmarks (handwritten digits, threads,
  signed handoff). Crust has not matched those workloads yet.
- Any Rootbit number on these graphics. That is a separate comparison with
  its own graphics in this folder.
