# Matched binary64 kernel lane

The candidate is native C, not Crust-generated or a verified executable.
Each lane walks the shared reduction axis in scalar order. SIMD groups
independent output columns (16/8/4/2 plus scalar tail). Compile with
contraction and fast-math disabled. Matmul uses prevalidated inputs and
caller-allocated outputs; do not compare its time to allocations and
validation in an API lane without labeling the difference. The training
lane includes copying the starting parameters, transposition, and 20
explicit full-batch SGD steps; workspace is preallocated on the stack.

```sh
out=$(mktemp -d)
cc -O3 -std=c11 -ffp-contract=off -fno-fast-math -march=native \
  alpha/f64.c alpha/f64_bench.c -o "$out/crust-alpha-f64"
python3 -m alpha.bench_f64 "$out/crust-alpha-f64" --rounds 18
```

To compare on the same machine, build the optimized benchmark from
[Boros at 8a1a3046](https://github.com/Solizardking/boros/tree/8a1a3046e514e5c82c04922dce43e2f266b74713)
with its pinned source checkout and bootstrapped compiler:
```sh
(cd /path/to/pinned/boros && BOROS_STRICT_TOOLCHAIN=1 \
  sh benchmark/build.sh /path/to/pinned/rattle "$out/boros-opt" optimized)
python3 -m alpha.bench_f64 "$out/crust-alpha-f64" --boros "$out/boros-opt" --rounds 18
```

Both runners are proof-disabled. Each timing block lasts at least 50 ms,
with 10 warmups per workload. The harness runs one CPU on Linux and
alternates binary order. Every output must match the ordered binary64
reference bit for bit. The three product shapes are 13×17×11, 32×32×32,
and 64×64×64; the two fits are 4×3×2 and 32×16×8. These are only the
kernel-product and explicit-linear-fit lanes, not reverse mode, the
digit classifier, signing, or full verified execution.

The committed candidate receipt is a single-host baseline from GCC 14.2
on an AMD EPYC 9V74 (Linux, one logical CPU, nine rounds, flags above).
The pinned optimized Boros executable was not run locally. Its published
Intel times are not a head-to-head result.
