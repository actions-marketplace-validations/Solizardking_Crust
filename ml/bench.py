"""Time Crust ML against Boros's own workloads and controls on this host.

Usage::

    python3 -m ml.bench OUT.json [--rounds 18] [--cpu 1]
        [--native-c BIN] [--candle BIN] [--numpy] [--torch]

Every implementation runs the Boros benchmark protocol on one pinned logical
CPU; the order rotates and alternates direction each round, as in Boros
``benchmark/compare.py``.  Crust output must equal the ordered binary64
reference bit for bit; other frameworks are checked with the Boros
tolerances (rel 1e-10, abs 1e-11).  The receipt keeps every sample.

Boros itself is not rebuilt here (its pinned Rattle bootstrap needs hours and
32 GiB).  Its published medians are compared two ways: raw microseconds, and
relative to an anchor that ran on both hosts (the same Candle source and
version, and the same C control), so the host's clock speed cancels.
"""
import argparse
import json
import math
import os
import platform
import statistics
import struct
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from ml import build as crust_build
from ml.reference import BATCHES, RATE, SHAPES, STEPS, inputs, references

REL, ABS = 1e-10, 1e-11
# Boros 8a1a3046 benchmark/results.json: medians over 18 rounds, Intel Core
# i5-14400, one thread (microseconds).  Keys are the Boros result names.
BOROS_REV = "8a1a3046e514e5c82c04922dce43e2f266b74713"
BOROS = {
    "boros_kernel": {"matmul_13x17x11": 0.3014, "matmul_32x32x32": 1.8045, "matmul_64x64x64": 14.2626},
    "boros_checked": {"matmul_13x17x11": 0.3466, "matmul_32x32x32": 2.0595, "matmul_64x64x64": 15.2034,
                      "training_4x3x2": 2.9828, "training_32x16x8": 15.1273,
                      "autodiff_4x3x2": 11.165, "autodiff_32x16x8": 45.0548},
    "candle": {"matmul_13x17x11": 0.5321, "matmul_32x32x32": 1.5359, "matmul_64x64x64": 10.0723,
               "training_4x3x2": 41.5573, "training_32x16x8": 65.9746,
               "autodiff_4x3x2": 138.9376, "autodiff_32x16x8": 191.1554},
    "numpy": {"matmul_13x17x11": 1.0552, "matmul_32x32x32": 2.5495, "matmul_64x64x64": 11.8586,
              "training_4x3x2": 124.8997, "training_32x16x8": 153.8289},
    "pytorch": {"matmul_13x17x11": 1.3396, "matmul_32x32x32": 2.3316, "matmul_64x64x64": 9.7775,
                "training_4x3x2": 300.8788, "training_32x16x8": 307.1607,
                "autodiff_4x3x2": 885.8612, "autodiff_32x16x8": 904.1614},
    "native_c": {"matmul_13x17x11": 0.3234, "matmul_32x32x32": 6.1258, "matmul_64x64x64": 48.1202},
}
TAG = {"MAT": "matmul", "API_MAT": "checked_matmul", "TRAIN": "training", "AUTO": "autodiff"}


def same(a, b, exact):
    if exact:
        return struct.pack("<d", a) == struct.pack("<d", b)
    return math.isfinite(a) and math.isclose(a, b, rel_tol=REL, abs_tol=ABS)


def check(label, name, got, want, exact):
    if len(got) != len(want) or not all(same(a, b, exact) for a, b in zip(got, want)):
        bad = next((i for i, (a, b) in enumerate(zip(got, want)) if not same(a, b, exact)), None)
        raise AssertionError(f"{label} {name}: output differs from the reference at {bad}")


def native(label, binary, refs, reverse, exact):
    lines = subprocess.check_output([binary] + (["--reverse"] if reverse else []), text=True,
                                    timeout=600).splitlines()
    out, at = {}, 0
    while at < len(lines):
        tag, m, k, n, reps, ns = lines[at].split()
        m, k, n, reps, ns = map(int, (m, k, n, reps, ns))
        if ns < 50_000_000:
            raise AssertionError(f"{label}: block under 50 ms")
        count = m * n if "MAT" in tag else k * n + n
        values = [float(v) for v in lines[at + 1: at + 1 + count]]
        at += 1 + count
        name = f"{TAG[tag]}_{m}x{k}x{n}"
        check(label, name, values, refs[name.replace("checked_", "")], exact)
        out[name] = ns / reps / 1000
    return out


def python_runner(label, torch=None):
    import numpy as np
    arr = (lambda v, shape: torch.tensor(v, dtype=torch.float64).reshape(shape)) if torch else \
          (lambda v, shape: np.array(v, dtype=np.float64).reshape(shape))

    def timed(op):
        for _ in range(10):
            result = op()
        reps = 20
        while True:
            t0 = time.perf_counter_ns()
            for _ in range(reps):
                result = op()
            ns = time.perf_counter_ns() - t0
            if ns >= 50_000_000:
                return ns / reps / 1000, result
            reps *= 2

    def flat(result):
        parts = result if isinstance(result, tuple) else (result,)
        return [float(v) for p in parts for v in (p.detach() if torch else p).reshape(-1).tolist()]

    def run(refs, reverse):
        jobs = []
        for m, k, n in SHAPES:
            a, b = inputs(m, k, n)
            A, B = arr(a, (m, k)), arr(b, (k, n))
            jobs.append((f"matmul_{m}x{k}x{n}", lambda A=A, B=B: A @ B))
        for shape, (x, y, w, b) in BATCHES.items():
            m, k, n = shape
            X, Y = arr(x, (m, k)), arr(y, (m, n))

            def manual(X=X, Y=Y, w=w, b=b, k=k, n=n):
                W, Bv = arr(w, (k, n)), arr(b, (1, n))
                for _ in range(STEPS):
                    e = X @ W + Bv - Y
                    db = e.sum(dim=0, keepdim=True) if torch else e.sum(axis=0, keepdims=True)
                    W = W - RATE * (2 * (X.T @ e))
                    Bv = Bv - RATE * (2 * db)
                return W, Bv
            tag = "x".join(map(str, shape))
            jobs.append((f"training_{tag}", manual))
            if torch:
                def auto(X=X, Y=Y, w=w, b=b, k=k, n=n):
                    W, Bv = arr(w, (k, n)).requires_grad_(), arr(b, (1, n)).requires_grad_()
                    for _ in range(STEPS):
                        loss = ((X @ W + Bv - Y) ** 2).sum()
                        dw, db = torch.autograd.grad(loss, (W, Bv))
                        with torch.no_grad():
                            W = (W - RATE * dw).requires_grad_()
                            Bv = (Bv - RATE * db).requires_grad_()
                    return W, Bv
                jobs.append((f"autodiff_{tag}", auto))
        out = {}
        for name, op in (reversed(jobs) if reverse else jobs):
            us, result = timed(op)
            check(label, name, flat(result), refs[name], False)
            out[name] = us
        return out
    return run


def host_flags():
    try:
        with open("/proc/cpuinfo") as f:
            return set(next(l for l in f if l.startswith("flags")).split(":", 1)[1].split())
    except (OSError, StopIteration):
        return set()


def lane_supported(isa, flags):
    need = {"avx2": {"avx2"}, "avx512": {"avx2", "avx512f"}}[isa]
    return need <= flags


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("out", type=Path)
    p.add_argument("--rounds", type=int, default=18)
    p.add_argument("--cpu", type=int, default=1)
    p.add_argument("--native-c", type=Path)
    p.add_argument("--candle", type=Path)
    p.add_argument("--numpy", action="store_true")
    p.add_argument("--torch", action="store_true")
    a = p.parse_args()
    for var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS", "BLIS_NUM_THREADS", "RAYON_NUM_THREADS"):
        os.environ[var] = "1"
    os.sched_setaffinity(0, {a.cpu})
    refs = references()
    work_dir = Path(tempfile.mkdtemp(prefix="crust-ml-"))
    flags = host_flags()
    skipped = {v: f"host CPU lacks {isa}" for v, (isa, _) in crust_build.VARIANTS.items()
               if not lane_supported(isa, flags)}
    if "crust" in skipped:
        raise SystemExit("the baseline crust lane needs AVX2, which this CPU does not report")
    for v, why in skipped.items():
        print(f"skipping lane {v}: {why}", flush=True)
    built = {v: crust_build.build(work_dir, v) for v in crust_build.VARIANTS if v not in skipped}
    runners = {v: (lambda rev, v=v: native(v, built[v]["binary"], refs, rev, built[v]["mode"] == "exact"))
               for v in built}
    if a.native_c:
        runners["native_c"] = lambda rev: native("C", str(a.native_c.resolve()), refs, rev, False)
    if a.candle:
        runners["candle"] = lambda rev: native("Candle", str(a.candle.resolve()), refs, rev, False)
    versions = {}
    if a.numpy:
        import numpy
        versions["numpy"] = numpy.__version__
        runners["numpy"] = lambda rev, r=python_runner("NumPy"): r(refs, rev)
    if a.torch:
        import torch
        torch.set_num_threads(1)
        torch.set_num_interop_threads(1)
        versions["pytorch"] = torch.__version__
        runners["pytorch"] = lambda rev, r=python_runner("PyTorch", torch): r(refs, rev)
    names, samples, order = list(runners), {n: {} for n in runners}, []
    for rnd in range(a.rounds):
        rot = names[rnd % len(names):] + names[:rnd % len(names)]
        order.append(dict(frameworks=rot, reverse=bool(rnd % 2)))
        for name in rot:
            for work, us in runners[name](bool(rnd % 2)).items():
                samples[name].setdefault(work, []).append(us)
    med = {n: {w: statistics.median(v) for w, v in s.items()} for n, s in samples.items()}
    best = {n: {w: min(v) for w, v in s.items()} for n, s in samples.items()}
    # Same host: the fastest Crust lane against every other implementation.
    here = {}
    for work in sorted({w for m in med.values() for w in m if not w.startswith("checked_")}):
        lanes = {v: med[v][work] for v in built if work in med[v]}
        lane = min(lanes, key=lanes.get)
        others = {n: med[n][work] for n in med if n not in built and work in med[n]}
        here[work] = dict(crust_lane=lane, crust_us=lanes[lane], exact=built[lane]["mode"] == "exact",
                          exact_lanes={v: t for v, t in lanes.items() if built[v]["mode"] == "exact"},
                          others=others, fastest=all(lanes[lane] < t for t in others.values()))
    compare = {}
    for work in sorted({w for m in med.values() for w in m}):
        crust = med["crust"].get(work)
        boros_key = "boros_checked" if work.startswith(("checked_", "training", "autodiff")) else "boros_kernel"
        boros = BOROS[boros_key].get(work.replace("checked_", ""))
        if crust is None or boros is None:
            continue
        exact = {v: med[v][work] for v in built if built[v]["mode"] == "exact" and work in med[v]}
        lane = min(exact, key=exact.get)
        row = dict(crust_us=crust, boros_us=boros, boros_series=boros_key, raw_faster=crust < boros,
                   best_exact_lane=lane, best_exact_us=exact[lane], best_exact_raw_faster=exact[lane] < boros)
        base = work.replace("checked_", "")
        for anchor in ("candle", "native_c"):
            local, there = med.get(anchor, {}).get(base), BOROS[anchor].get(base)
            if local and there:
                row[f"vs_{anchor}"] = dict(crust_ratio=crust / local, boros_ratio=boros / there,
                                           crust_faster=crust / local < boros / there)
        compare[work] = row
    result = dict(
        schema="crust/ml-boros-comparison/v1",
        recorded_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        host=dict(cpu=open("/proc/cpuinfo").read().split("model name")[1].split("\n")[0].strip(": \t"),
                  platform=platform.platform(), python=platform.python_version(), cpu_affinity=a.cpu,
                  **versions),
        rounds=a.rounds, units="microseconds per call (matmul) or per complete 20-step run (training)",
        skipped_lanes=skipped,
        crust_builds={v: {k: x for k, x in b.items() if k not in ("source", "binary")} for v, b in built.items()},
        exactness="exact lanes (crust, crust_avx512) equal the ordered binary64 reference bit for bit in "
                  "every sample, and the references match the digests recorded by Boros; crust_fused and "
                  "the other frameworks are checked with rel 1e-10 / abs 1e-11",
        boros_reference=dict(revision=BOROS_REV, host="Intel Core i5-14400", medians=BOROS,
                             note="published medians, not re-run here"),
        medians=med, minimums=best, boros_comparison=compare, same_host=here, samples=samples, order=order,
    )
    a.out.write_text(json.dumps(result, indent=2) + "\n")
    for work, row in here.items():
        print(f"{work:28s} {row['crust_lane']:13s} {row['crust_us']:9.3f}  " +
              " ".join(f"{n}:{t:.3f}" for n, t in row["others"].items()) +
              ("  FASTEST" if row["fastest"] else "  not fastest"))
    for work, row in compare.items():
        anchors = " ".join(f"{k}:{'WIN' if v['crust_faster'] else 'loss'}({v['crust_ratio']:.3f} vs {v['boros_ratio']:.3f})"
                           for k, v in row.items() if k.startswith("vs_"))
        print(f"{work:28s} crust {row['crust_us']:9.3f}  boros {row['boros_us']:9.3f}  "
              f"raw:{'WIN' if row['raw_faster'] else 'loss'}  "
              f"best-exact({row['best_exact_lane']} {row['best_exact_us']:.3f}):"
              f"{'WIN' if row['best_exact_raw_faster'] else 'loss'}  {anchors}")


if __name__ == "__main__":
    main()
