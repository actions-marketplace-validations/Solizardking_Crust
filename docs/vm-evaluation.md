# Crust VM evaluation roadmap

## What exists today

Crust compiles supported source to sBPF, has a source-level interpreter, a scoped exact-byte Lean model (native/ExactCanary.lean), and runtime replay using LiteSVM. native/reference_differential.py exercises 1,230 cases across six argument layouts. native/agave_replay.py exercises 141 vectors on a local validator. native/bench_loop.py measures compiler output and checks oracle agreement. These are not a general sBPF VM correctness theorem.

Rattlesnake is an independent sBPF interpreter proved against its own specification; Fang is an experimental compilation engine with a much narrower proof boundary. See https://github.com/BastianMIllan/rattlesnake/tree/b556657b3357f003ce9a5c0ee8f778c0951da656. Its published throughput uses a different machine and measurement boundary from Crust's transaction benchmarks.

## First control

Run from the repository root in the existing pinned local replay environment:

    python -m native.runtime_canary

The control uses one compiler-emitted canary, fixed synthetic inputs, one warmup and seven timed rounds. It records the executable hash, input hash, raw times and CU. Simulation boundaries include runtime and Python binding overhead, so its timings cannot be compared with VM-only benchmarks. No network or live accounts are used.

## Milestones

1. Shared ordinary synthetic fixtures and expected results for checked debit, arithmetic, counter and pure quote functions. Freeze ELF, inputs, runtime versions and measurement scope before timing.
2. Replay matching outputs and compute accounting against independent runtimes in isolated local environments; report unsupported cases separately. Keep the independent exact-byte proof boundary visible.
3. Measure median and variation across repeated same-host runs, keeping compilation and initialization outside the timed region for both sides. Compare transaction replay separately from interpreter-only execution.
4. Expand the readable formal execution model and independently check supported instruction families, explicitly stating the assumptions. Coverage claims must name the subset and version.
5. Only optimize after profiling and preserve correctness and resource accounting. Require fresh validation and independent review before any broader claims.

The target is a proof-oriented toolchain with measurable local execution and explicit evidence, not a claim to have beaten Rattlesnake or replaced Solana's validator.
