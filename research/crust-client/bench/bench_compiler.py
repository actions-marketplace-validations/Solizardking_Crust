#!/usr/bin/env python3
"""Pinned compiler phase timings for fixed Crust program fixtures. Offline only.

Reports separately, per fixture:
  * setup: importing the compiler modules and reading the source;
  * lex: ``tokenize``;
  * parse: building the program AST;
  * typecheck: ``check_program`` on the parsed AST;
  * allocation + emission: lowering and writing the ELF (``compile_program``
    minus parse + typecheck, reported as one phase because the lowering does not
    expose a separate allocation boundary);
  * full compile: ``compile_program`` end to end;
  * proof: ``./crust program <fixture> --jobs N`` wall time, only with --proof.

Also records emitted ELF bytes and SHA-256, peak RSS, and a generic-path check
that compiling twice gives identical bytes. Timings depend on the machine;
non-timing outputs are digested. No network, signing or deployment.

usage: bench_compiler.py [--repeats N] [--proof FIXTURE ...] [--proof-jobs N] [--out FILE]
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import platform
import resource
import statistics
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]

FIXTURES = {
    "piggy_bank": {"path": "examples/programs/piggy_bank.crust", "optimize": False},
    "launchpad_round3": {"path": "examples/launchpad/launchpad.crust", "optimize": True},
}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def stats(samples):
    s = sorted(samples)
    return {
        "repeats": len(s),
        "median_ms": round(statistics.median(s) * 1000, 4),
        "min_ms": round(s[0] * 1000, 4),
        "max_ms": round(s[-1] * 1000, 4),
    }


def timed(fn, repeats):
    out, result = [], None
    for _ in range(repeats):
        t = time.perf_counter()
        result = fn()
        out.append(time.perf_counter() - t)
    return stats(out), result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repeats", type=int, default=10)
    ap.add_argument("--proof", nargs="*", default=[], choices=sorted(FIXTURES))
    ap.add_argument("--proof-jobs", type=int, default=4)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()

    t = time.perf_counter()
    sys.path.insert(0, str(ROOT))
    from compiler import program as P
    from compiler.lexer import tokenize
    from compiler.program_sbpf import compile_program
    setup_import = time.perf_counter() - t

    fixtures = {}
    for name, spec in FIXTURES.items():
        path = ROOT / spec["path"]
        t = time.perf_counter()
        source = path.read_text(encoding="utf-8")
        setup_read = time.perf_counter() - t
        optimize = spec["optimize"]

        lex, toks = timed(lambda: tokenize(source), args.repeats)
        parse, _ = timed(lambda: P._Parser(source).program(), args.repeats)

        def check_once():
            return P.check_program(P._Parser(source).program())
        parse_check, _ = timed(check_once, args.repeats)
        check_median = max(0.0, parse_check["median_ms"] - parse["median_ms"])

        full, build = timed(lambda: compile_program(source, "both", optimize), args.repeats)
        again = compile_program(source, "both", optimize)
        lowering = max(0.0, full["median_ms"] - parse_check["median_ms"])

        proof = {"status": "not run", "reason": "pass --proof " + name}
        if name in args.proof:
            t = time.perf_counter()
            proc = subprocess.run(
                [str(ROOT / "crust"), "program", spec["path"], "--jobs", str(args.proof_jobs)]
                + (["--optimize"] if optimize else []),
                cwd=ROOT, capture_output=True, check=False)
            wall = time.perf_counter() - t
            text = proc.stdout.decode() + proc.stderr.decode()
            proof = {
                "status": "passed" if proc.returncode == 0 and "NOT PROVED" not in text else "failed",
                "exit_code": proc.returncode,
                "jobs": args.proof_jobs,
                "wall_ms": round(wall * 1000, 1),
                "summary": text.strip().splitlines()[-1][:200] if text.strip() else "",
                "child_peak_rss_kib": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
            }

        fixtures[name] = {
            "source": spec["path"],
            "optimize": optimize,
            "timing_ms": {
                "setup_import_once": round(setup_import * 1000, 4),
                "setup_read_source": round(setup_read * 1000, 4),
                "lex": lex,
                "parse": parse,
                "parse_plus_typecheck": parse_check,
                "typecheck_median_derived": round(check_median, 4),
                "allocation_and_emission_median_derived": round(lowering, 4),
                "full_compile": full,
            },
            "proof": proof,
            "deterministic_outputs": {
                "source_sha256": sha(path.read_bytes()),
                "source_bytes": len(source.encode()),
                "tokens": len(toks),
                "elf_bytes": len(build.elf),
                "elf_sha256": sha(build.elf),
                "rebuild_byte_identical": again.elf == build.elf,
            },
        }

    result = {
        "schema": "crust-client/bench-compiler/v1",
        "scope": "compiler phase timings for fixed fixtures on this machine; not CU, not a proof, not a cross-machine comparison",
        "environment": {
            "python": platform.python_version(),
            "implementation": platform.python_implementation(),
            "system": platform.system(),
            "machine": platform.machine(),
        },
        "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "fixtures": fixtures,
    }
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    sys.stdout.write(text)


if __name__ == "__main__":
    main()
