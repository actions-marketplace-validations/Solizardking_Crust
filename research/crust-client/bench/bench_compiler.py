#!/usr/bin/env python3
"""Pinned compiler phase timings for fixed Crust program fixtures. Offline only.

Reports separately, per fixture:
  * setup: importing the compiler modules and reading the source;
  * lex: ``tokenize``;
  * parse: building the program AST;
  * typecheck: ``check_program`` on the parsed AST;
  * allocation + emission: lowering and writing the ELF (``compile_program``
    minus parse + typecheck), plus hooked attribution of ``versions`` /
    ``settle`` / ``Order.run`` / emission when the compiler collector is on;
  * full compile: ``compile_program`` end to end;
  * proof: ``./crust program <fixture> --jobs N`` wall time, only with --proof;
  * optional ``--cu``: deterministic LiteSVM compute units per instruction,
    alongside ELF bytes, for ``optimize`` and ``network`` variants.

Also records emitted ELF bytes and SHA-256, peak RSS, and a generic-path check
that compiling twice gives identical bytes. Timings depend on the machine;
non-timing outputs are digested. No network, signing or deployment.

usage: bench_compiler.py [--repeats N] [--proof FIXTURE ...] [--proof-jobs N] [--cu] [--out FILE]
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

CU_VARIANTS = (
    {"optimize": False, "network": "both"},
    {"optimize": True, "network": "both"},
    {"optimize": False, "network": "mainnet"},
    {"optimize": True, "network": "mainnet"},
)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def stats(samples):
    s = sorted(samples)
    return {
        "repeats": len(s),
        "median_ms": round(statistics.median(s) * (10 ** 3), 4),
        "min_ms": round(s[0] * (10 ** 3), 4),
        "max_ms": round(s[-1] * (10 ** 3), 4),
    }


def timed(fn, repeats):
    out, result = [], None
    for _ in range(repeats):
        t = time.perf_counter()
        result = fn()
        out.append(time.perf_counter() - t)
    return stats(out), result


def hooked_phases(compile_program, source, optimize):
    from compiler import phase_timing
    totals = phase_timing.Totals()
    previous = phase_timing.set_hook(totals)
    try:
        build = compile_program(source, "both", optimize)
    finally:
        phase_timing.set_hook(previous)
    return build, totals.as_ms()


def sdk_build(source, network, optimize):
    from compiler.program import idl
    from compiler.program_sbpf import compile_program
    from crust_sdk.programs import Build
    made = compile_program(source, network, optimize)
    return made, Build(made.program.name, source, made.elf, idl(made.program), network)


def piggy_cu(source, network, optimize):
    sys.path[:0] = [str(ROOT / "sdk/python"), str(ROOT / "research/crust-client")]
    from crust_sdk import LocalVm
    import client
    made, build = sdk_build(source, network, optimize)
    vm = LocalVm(build)
    app = vm.app
    payer = vm.wallet("client-payer")
    account = vm.address("client-piggy")
    opened = vm.send(app.create("Piggy", account, payer),
                     app.instruction("open", {"piggy": account}, {"cap": client.CAP}))
    rows = [{"instruction": "open", "accepted": opened.ok, "compute_units": opened.units}]
    for amount in client.AMOUNTS:
        result = vm.send(app.instruction("save", {"piggy": account}, {"amount": amount}))
        rows.append({"instruction": "save", "amount": str(amount),
                     "accepted": result.ok, "compute_units": result.units})
    return made, rows


def launchpad_cu(source, network, optimize):
    sys.path.insert(0, str(ROOT))
    from native.launchpad_replay import SUPPLY, Crust, Vm, seed
    made, _ = sdk_build(source, network, optimize)
    vm = Vm({"crust": made.elf})
    side = Crust(vm, made.program)
    state = {"sol": 0, "tokens": SUPPLY, "creator_fees": 0, "protocol_fees": 0, "held": 0}
    rows = []
    side.plant(state)
    who = bytes(vm.trader.pubkey())
    vm.put(who, b"", bytes(32), 10**16)
    paid = 1_000_000_000
    steps = [vm.transfer(side.curve, paid), side.trade("buy", paid, 0)]
    code, units = vm.send(steps, [vm.trader])
    rows.append({"instruction": "buy", "accepted": code == 0, "compute_units": units,
                 "note": "transaction CU including the SOL transfer that funds the buy"})
    after = side.read()
    sell_amount = max(1, after["held"] // 2)
    side.plant({**state, "sol": after["sol"], "tokens": after["tokens"],
                "creator_fees": after["creator_fees"], "protocol_fees": after["protocol_fees"],
                "held": after["held"]})
    vm.put(who, b"", bytes(32), 10**16)
    code, units = vm.send([side.trade("sell", sell_amount, 0)], [vm.trader])
    rows.append({"instruction": "sell", "accepted": code == 0, "compute_units": units})
    side.plant({**state, "creator_fees": 1_000_000, "protocol_fees": 1_000_000, "sol": 2_000_000})
    vm.put(seed("creator"), b"", bytes(32), 1)
    vm.put(seed("protocol"), b"", bytes(32), 1)
    code, units = vm.send([side.claim()])
    rows.append({"instruction": "claim_fees", "accepted": code == 0, "compute_units": units})
    return made, rows


def static_cu(elf):
    from verify.cu_report import analyze_elf
    report = analyze_elf(elf)
    return {
        "instruction_count": report["instruction_count"],
        "text_bytes": report["text_bytes"],
        "cu_min": report["cu"]["min"],
        "cu_max": report["cu"]["max"],
        "cu_min_kind": report["cu"]["min_kind"],
        "cu_max_kind": report["cu"]["max_kind"],
    }


def measure_cu(name, spec):
    source = (ROOT / spec["path"]).read_text(encoding="utf-8")
    variants = []
    runner = piggy_cu if name == "piggy_bank" else launchpad_cu
    for variant in CU_VARIANTS:
        made, rows = runner(source, variant["network"], variant["optimize"])
        variants.append({
            "optimize": variant["optimize"],
            "network": variant["network"],
            "elf_bytes": len(made.elf),
            "elf_sha256": sha(made.elf),
            "litesvm": rows,
            "static": static_cu(made.elf),
        })
    return variants


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repeats", type=int, default=10)
    ap.add_argument("--proof", nargs="*", default=[], choices=sorted(FIXTURES))
    ap.add_argument("--proof-jobs", type=int, default=4)
    ap.add_argument("--cu", action="store_true")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()

    t = time.perf_counter()
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "sdk/python"))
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
        hooked_build, phases = hooked_phases(compile_program, source, optimize)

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
                "wall_ms": round(wall * (10 ** 3), 1),
                "summary": text.strip().splitlines()[-1][:200] if text.strip() else "",
                "child_peak_rss_kib": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
            }

        fixtures[name] = {
            "source": spec["path"],
            "optimize": optimize,
            "timing_ms": {
                "setup_import_once": round(setup_import * (10 ** 3), 4),
                "setup_read_source": round(setup_read * (10 ** 3), 4),
                "lex": lex,
                "parse": parse,
                "parse_plus_typecheck": parse_check,
                "typecheck_median_derived": round(check_median, 4),
                "allocation_and_emission_median_derived": round(lowering, 4),
                "full_compile": full,
                "hooked_phases_ms": phases,
            },
            "proof": proof,
            "deterministic_outputs": {
                "source_sha256": sha(path.read_bytes()),
                "source_bytes": len(source.encode()),
                "tokens": len(toks),
                "elf_bytes": len(build.elf),
                "elf_sha256": sha(build.elf),
                "rebuild_byte_identical": again.elf == build.elf,
                "hooked_compile_byte_identical": hooked_build.elf == build.elf,
            },
        }
        if args.cu:
            fixtures[name]["cu"] = measure_cu(name, spec)

    result = {
        "schema": "crust-client/bench-compiler/v1",
        "scope": "compiler phase timings for fixed fixtures on this machine; LiteSVM CU only with --cu; not a proof, not a cross-machine comparison",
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
