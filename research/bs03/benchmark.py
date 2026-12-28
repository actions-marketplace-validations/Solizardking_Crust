"""BS-03 matched benchmark methodology, with raw samples.

Method, stated so another machine can repeat it and compare honestly:

- Same fictional inputs, same limit, same per-step semantics for every
  variant (see summary.py). Exact trace equality is checked before any
  timing is reported; a variant that disagrees is never timed.
- Setup is measured separately from the workload: fixture generation,
  Crust module load, and execution of the already-generated Python
  source (the generated source itself is produced at import time in
  summary.py, so ``generated_python_setup_ns`` measures executing that
  source to build the backend, not generating it) are reported on
  their own and are not inside the timed samples.
- Timing groups are sequential, not interleaved: for each size the
  variants are timed one after another in the order reference,
  crust-generated-python, crust-interp, so slow drift in machine load
  across a size group is not cancelled out.
- Each sample runs the whole workload ``repeats`` times, chosen so a
  sample covers roughly 20,000 steps (at least one full run). Three
  warmup runs precede nine timed samples per variant and size.
- Raw sample nanoseconds are printed in full. Medians are derived from
  those samples, never the other way round.
- These are local microbenchmark numbers for this fictional workload
  only. They are not a live epoch update, not on-chain compute units,
  and must not be compared to either.
"""
import json
import platform
import statistics
import sys
import time

from .summary import (
    SIZES,
    crust_trace,
    fictional_weights,
    generated,
    limit_for,
    native,
    reference_trace,
)

WARMUPS = 3
SAMPLES = 9
TARGET_STEPS_PER_SAMPLE = 20000


def _time_setup():
    start = time.perf_counter_ns()
    fixtures = {size: fictional_weights(size) for size in SIZES}
    fixture_ns = time.perf_counter_ns() - start

    start = time.perf_counter_ns()
    from compiler.interp import load_module

    from .summary import SOURCE

    load_module(SOURCE)
    module_load_ns = time.perf_counter_ns() - start

    start = time.perf_counter_ns()
    generated()
    codegen_ns = time.perf_counter_ns() - start
    return fixtures, {
        "fixture_generation_ns": fixture_ns,
        "crust_module_load_ns": module_load_ns,
        "generated_python_setup_ns": codegen_ns,
    }


def _sample(run_once, repeats):
    for _ in range(WARMUPS):
        run_once()
    samples = []
    for _ in range(SAMPLES):
        start = time.perf_counter_ns()
        for _ in range(repeats):
            run_once()
        samples.append(time.perf_counter_ns() - start)
    return samples


def benchmark():
    fixtures, setup = _time_setup()
    backend = generated()
    variants = {
        "reference": lambda w, limit: reference_trace(w, limit),
        "crust-generated-python": lambda w, limit: crust_trace(w, limit, backend),
        "crust-interp": lambda w, limit: crust_trace(w, limit, native),
    }
    results = {}
    for size in SIZES:
        weights = fixtures[size]
        limit = limit_for(size)
        expected = reference_trace(weights, limit)
        repeats = max(1, TARGET_STEPS_PER_SAMPLE // max(size, 1))
        results[str(size)] = {"limit": limit, "repeats_per_sample": repeats, "variants": {}}
        for name, run in variants.items():
            if run(weights, limit) != expected:
                raise ValueError(f"variant {name} disagrees at size {size}")
            samples = _sample(lambda run=run: run(weights, limit), repeats)
            median = statistics.median(samples)
            steps = max(size, 1) * repeats
            results[str(size)]["variants"][name] = {
                "raw_sample_ns": samples,
                "median_sample_ns": median,
                "median_ns_per_step": median / steps,
            }
    return {
        "slot": "BS-03",
        "method": {
            "warmups": WARMUPS,
            "samples": SAMPLES,
            "target_steps_per_sample": TARGET_STEPS_PER_SAMPLE,
            "setup_measured_separately": True,
            "exact_trace_checked_before_timing": True,
        },
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "machine": platform.machine(),
        },
        "setup_ns": setup,
        "sizes": results,
        "local_cu": "not-run: this function-module benchmark uses Python backends only; no ELF/sBPF build, Solana toolchain, or deployment was used for it",
    }


if __name__ == "__main__":
    print(json.dumps(benchmark(), sort_keys=True, indent=2))
