#!/usr/bin/env python3
"""Build, Z3-prove and replay the compiled fictional LP pool program, and record a local benchmark.

Usage, from the repository root, with a Python that has the pinned Z3 and Solders 0.29.0:
    python3 research/liquidity-pools/program/check_program.py --write
    python3 research/liquidity-pools/program/check_program.py --check

Steps:
  1. Compile and prove the program twice with the default build and twice with --optimize,
     into a temporary directory outside the repository.
  2. Check the ELF, IDL and proof receipt (ignoring the wall-clock "seconds") are identical
     across the two builds, and that the saved receipts match a fresh proof.
  3. Negative controls: an edited source and a receipt with a zeroed ELF hash must not match.
  4. Replay both ELFs in local LiteSVM on the fixed fixtures (replay_litesvm.py).
  5. Write proof_results.json and benchmark.json: ELF bytes, static instruction counts,
     accepted-call compute units (min, median, max, range) and init compute units.

Offline only. Nothing is installed, deployed or sent to a cluster. Committed outputs use
repo-relative paths only and contain no timings.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
LP = HERE.parent
ROOT = LP.parents[1]
sys.path.insert(0, str(HERE))

import replay_litesvm  # noqa: E402

SOURCE = HERE / "fictional_lp_pool.crust"
NAME = "fictional_lp_pool"
PROOF_RESULTS = HERE / "proof_results.json"
BENCHMARK = HERE / "benchmark.json"
SAVED = {"default": HERE / "fictional_lp_pool.proof.json", "optimized": HERE / "fictional_lp_pool.optimized.proof.json"}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def canonical(obj) -> str:
    return json.dumps(obj, indent=2, sort_keys=True) + "\n"


def crust(*args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(ROOT / "crust"), "program", *map(str, args)],
                          cwd=ROOT, capture_output=True, text=True)


def build(out: Path, optimized: bool) -> dict:
    args = [SOURCE, "--out-dir", out] + (["--optimize"] if optimized else [])
    proc = crust(*args)
    if proc.returncode != 0:
        raise RuntimeError("crust program failed: " + proc.stdout[-2000:] + proc.stderr[-2000:])
    receipt = json.loads((out / (NAME + ".proof.json")).read_text(encoding="utf-8"))
    return {
        "elf": (out / (NAME + ".so")).read_bytes(),
        "idl": (out / (NAME + ".idl.json")).read_bytes(),
        "receipt": receipt,
        "receipt_path": out / (NAME + ".proof.json"),
    }


def normalized(receipt: dict) -> dict:
    r = copy.deepcopy(receipt)
    r.pop("seconds", None)
    return r


def static_counts(elf: Path) -> dict:
    proc = subprocess.run([sys.executable, str(ROOT / "crust"), "cu-report", "--json", str(elf)],
                          cwd=ROOT, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError("cu-report failed: " + proc.stderr[-1000:])
    report = json.loads(proc.stdout)
    return {"by_class": report.get("by_class"), "instruction_count": sum(report.get("by_class", {}).values())}


def cu_stats(values: list) -> dict:
    return {"calls": len(values), "min": min(values), "median": statistics.median(values),
            "max": max(values), "range": max(values) - min(values)}


def benchmark_for(replay: dict, elf_path: Path, build_info: dict) -> dict:
    accepted = {}
    for case in replay["cases"]:
        for step in case["steps"]:
            if step["vm_accepted"] and step["compute_units"] is not None:
                accepted.setdefault(step["op"], []).append(step["compute_units"])
    life = {s["step"]: s["compute_units"] for s in replay["lifecycle"]["steps"] if s["compute_units"] is not None}
    init = {k: v for k, v in life.items() if k.startswith(("create_pool", "open_position"))}
    return {
        "elf_sha256": sha256_bytes(build_info["elf"]),
        "elf_bytes": len(build_info["elf"]),
        "static_instructions": static_counts(elf_path),
        "accepted_fixture_calls": {k: cu_stats(v) for k, v in sorted(accepted.items())},
        "init_calls": init,
        "lifecycle_calls": {k: v for k, v in life.items() if k not in init},
    }


def run_all() -> tuple[dict, dict]:
    import z3  # noqa: F401  (records the version; the proof itself runs inside crust program)

    with tempfile.TemporaryDirectory(prefix="crust-lp-") as tmp:
        tmp = Path(tmp)
        builds = {}
        determinism = {}
        for label, optimized in (("default", False), ("optimized", True)):
            first = build(tmp / (label + "-1"), optimized)
            second = build(tmp / (label + "-2"), optimized)
            determinism[label] = {
                "elf_identical": first["elf"] == second["elf"],
                "idl_identical": first["idl"] == second["idl"],
                "receipt_identical_ignoring_seconds": normalized(first["receipt"]) == normalized(second["receipt"]),
            }
            builds[label] = first

        saved_checks = {}
        for label in builds:
            saved = json.loads(SAVED[label].read_text(encoding="utf-8")) if SAVED[label].exists() else None
            fresh = normalized(builds[label]["receipt"])
            saved_checks[label] = {
                "saved_receipt_present": saved is not None,
                "saved_equals_fresh_ignoring_seconds": saved is not None and normalized(saved) == fresh,
                "cli_receipt_check_passed": crust(SOURCE, "--receipt", SAVED[label]).returncode == 0
                if saved is not None else False,
            }

        # Negative controls.
        edited = tmp / "edited.crust"
        edited.write_text(SOURCE.read_text(encoding="utf-8") + "\n// edited comment for negative control\n", encoding="utf-8")
        edited_rejected = crust(edited, "--receipt", SAVED["default"]).returncode != 0
        zeroed = json.loads(SAVED["default"].read_text(encoding="utf-8"))
        zeroed["elf_sha256"] = "0" * 64
        zeroed_path = tmp / "zeroed.proof.json"
        zeroed_path.write_text(json.dumps(zeroed), encoding="utf-8")
        zeroed_rejected = crust(SOURCE, "--receipt", zeroed_path).returncode != 0

        replays = {}
        benches = {}
        for label in builds:
            elf_path = tmp / (label + "-1") / (NAME + ".so")
            replays[label] = replay_litesvm.build(elf_path)
            benches[label] = benchmark_for(replays[label], elf_path, builds[label])

    default = builds["default"]["receipt"]
    rules = default["rules"]
    proof = {
        "schema": "crust-lp-fictional-pool-program-proof-v1",
        "scope": "Compiled-byte check of the fictional LP pool program: the Crust program checker proves the compiled sBPF bytes against the source and the rules written in it, using Z3. Scoped to those rules; not a Lean exact-ELF proof, not an audit, not a deployment.",
        "provenance": {
            "program_source": "research/liquidity-pools/program/fictional_lp_pool.crust",
            "program_source_sha256": sha256(SOURCE),
            "checker": "crust program (compiled-byte rules, Z3)",
            "toolchain": default["toolchain"],
            "commands": [
                "python3 ./crust program research/liquidity-pools/program/fictional_lp_pool.crust --out-dir <temporary directory>",
                "python3 ./crust program research/liquidity-pools/program/fictional_lp_pool.crust --optimize --out-dir <temporary directory>",
                "python3 ./crust program research/liquidity-pools/program/fictional_lp_pool.crust --receipt research/liquidity-pools/program/fictional_lp_pool.proof.json",
            ],
        },
        "builds": {
            label: {
                "status": builds[label]["receipt"]["status"],
                "rules_total": len(builds[label]["receipt"]["rules"]),
                "rules_proved": sum(r["status"] == "proved" for r in builds[label]["receipt"]["rules"]),
                "bytes": builds[label]["receipt"]["bytes"],
                "elf_sha256": sha256_bytes(builds[label]["elf"]),
                "elf_bytes": len(builds[label]["elf"]),
                "idl_sha256": sha256_bytes(builds[label]["idl"]),
                "saved_receipt": "research/liquidity-pools/program/" + SAVED[label].name,
                "saved_receipt_sha256": sha256(SAVED[label]) if SAVED[label].exists() else None,
            } for label in builds
        },
        "rules_by_instruction": {
            ins: {"total": sum(r["instruction"] == ins for r in rules),
                  "proved": sum(r["instruction"] == ins and r["status"] == "proved" for r in rules)}
            for ins in sorted({r["instruction"] for r in rules})
        },
        "limits": default["limits"],
        "determinism": determinism,
        "saved_receipt_checks": saved_checks,
        "negative_controls": {
            "edited_source_rejected": edited_rejected,
            "zeroed_elf_sha256_receipt_rejected": zeroed_rejected,
        },
        "program_features": {
            "send_or_close_in_source": any(line.strip().startswith(("send ", "close ")) for line in SOURCE.read_text(encoding="utf-8").splitlines()),
            "token_accounts_in_source": " tokens" in "\n".join(
                line for line in SOURCE.read_text(encoding="utf-8").splitlines() if not line.strip().startswith("//")),
        },
        "replay": {
            label: {
                "summary": replays[label]["summary"],
                "matches_saved_replay_results": label != "default" or (
                    replay_litesvm.RESULTS.exists()
                    and replay_litesvm.RESULTS.read_text(encoding="utf-8") == replay_litesvm.canonical(replays[label])),
            } for label in replays
        },
    }
    proof["all_passed"] = (
        all(b["status"] == "proved" and b["rules_proved"] == b["rules_total"] for b in proof["builds"].values())
        and all(all(v for v in d.values()) for d in determinism.values())
        and all(c["saved_equals_fresh_ignoring_seconds"] and c["cli_receipt_check_passed"] for c in saved_checks.values())
        and edited_rejected and zeroed_rejected
        and not proof["program_features"]["send_or_close_in_source"]
        and not proof["program_features"]["token_accounts_in_source"]
        and all(r["summary"]["all_passed"] and r["matches_saved_replay_results"] for r in proof["replay"].values())
    )

    deltas = {}
    for op, stats in benches["default"]["accepted_fixture_calls"].items():
        other = benches["optimized"]["accepted_fixture_calls"].get(op)
        if other:
            deltas[op] = {"median_delta": other["median"] - stats["median"], "max_delta": other["max"] - stats["max"]}
    for step, value in benches["default"]["init_calls"].items():
        if step in benches["optimized"]["init_calls"]:
            deltas[step] = {"delta": benches["optimized"]["init_calls"][step] - value}
    benchmark = {
        "schema": "crust-lp-fictional-pool-benchmark-v1",
        "scope": "Phase 3 local measurement of the fictional LP pool program only. Separate from the bonding-curve and AMM Arena benchmarks. Local LiteSVM compute units on fixed fictional fixtures; no mainnet throughput or general performance claim.",
        "runtime": replays["default"]["provenance"]["runtime"],
        "corpus": "research/liquidity-pools/fixtures.json plus the lifecycle in replay_litesvm.py",
        "fixtures_sha256": sha256(LP / "fixtures.json"),
        "baseline": {"build": "crust program (default)", **benches["default"]},
        "candidate": {"build": "crust program --optimize", **benches["optimized"]},
        "candidate_minus_baseline": deltas,
        "elf_bytes_delta": benches["optimized"]["elf_bytes"] - benches["default"]["elf_bytes"],
        "notes": [
            "Compute units cover accepted calls only; rejected calls are not counted.",
            "Init calls are create_pool and open_position, which include account creation in the same transaction.",
            "Build and proof time are wall-clock and are not recorded here.",
        ],
    }
    return proof, benchmark


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--write", action="store_true")
    group.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    proof, benchmark = run_all()
    p_text, b_text = canonical(proof), canonical(benchmark)
    ok = proof["all_passed"]
    if args.write:
        PROOF_RESULTS.write_text(p_text, encoding="utf-8")
        BENCHMARK.write_text(b_text, encoding="utf-8")
        print("wrote research/liquidity-pools/program/proof_results.json and benchmark.json")
    elif args.check:
        for path, text in ((PROOF_RESULTS, p_text), (BENCHMARK, b_text)):
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                print(path.name + " is missing or differs from a fresh run", file=sys.stderr)
                ok = False
        if ok:
            print("proof_results.json and benchmark.json match a fresh run")
    print(json.dumps({"proof_all_passed": proof["all_passed"],
                      "builds": {k: {kk: v[kk] for kk in ("status", "rules_proved", "rules_total", "elf_bytes")}
                                 for k, v in proof["builds"].items()},
                      "negative_controls": proof["negative_controls"]}, sort_keys=True))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
