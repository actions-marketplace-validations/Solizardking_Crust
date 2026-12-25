#!/usr/bin/env python3
"""Pinned Rust-vs-Crust differential replay runner for CA-07 (rust-lang/log).

Compiles and runs diff_harness.rs with rustc (overflow-checks=yes) and replays
every emitted (function, args) vector against generated/log_core.crust via
Crust's real parser, typechecker, and reference interpreter (compiler.interp).

Usage (from repository root):
  PYTHONPATH=. python3 research/crust-anything/ca07-log/run_diff.py
  PYTHONPATH=. python3 research/crust-anything/ca07-log/run_diff.py --rust-docker-image rust:1.85-slim
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from compiler.interp import CrustTrap, call, load_module

HERE = Path(__file__).resolve().parent
HARNESS_RS = HERE / "diff_harness.rs"
CRUST_FILE = HERE / "generated" / "log_core.crust"
OUT_JSON = HERE / "diff_results.json"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_rust_harness(docker_image: str | None) -> tuple[str, list[dict]]:
    if docker_image:
        ver_proc = subprocess.run(
            ["docker", "run", "--rm", docker_image, "rustc", "--version"],
            check=True,
            capture_output=True,
            text=True,
        )
        rustc_version = ver_proc.stdout.strip()
        cmd = [
            "docker",
            "run",
            "--rm",
            "-v",
            f"{HERE}:/work:ro",
            docker_image,
            "sh",
            "-c",
            "rustc --edition 2021 -C overflow-checks=yes /work/diff_harness.rs -o /tmp/ca07_diff && /tmp/ca07_diff",
        ]
        run_proc = subprocess.run(cmd, check=True, capture_output=True, text=True)
    else:
        rustc = shutil.which("rustc")
        if not rustc:
            raise SystemExit("rustc not found; pass --rust-docker-image rust:1.85-slim")
        ver_proc = subprocess.run([rustc, "--version"], check=True, capture_output=True, text=True)
        rustc_version = ver_proc.stdout.strip()
        with tempfile.TemporaryDirectory() as tmp:
            bin_path = Path(tmp) / "ca07_diff"
            subprocess.run(
                [rustc, "--edition", "2021", "-C", "overflow-checks=yes", str(HARNESS_RS), "-o", str(bin_path)],
                check=True,
            )
            run_proc = subprocess.run([str(bin_path)], check=True, capture_output=True, text=True)

    rows = [json.loads(line) for line in run_proc.stdout.splitlines() if line.strip()]
    return rustc_version, rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rust-docker-image", default=None)
    parser.add_argument("--write", action="store_true", help="Write diff_results.json")
    args = parser.parse_args()

    docker_image = args.rust_docker_image
    if docker_image is None and shutil.which("rustc") is None and shutil.which("docker") is not None:
        docker_image = "rust:1.85-slim"

    rustc_version, rust_rows = run_rust_harness(docker_image)
    module = load_module(CRUST_FILE.read_text(encoding="utf-8"))

    mismatches = []
    covered_fns: set[str] = set()
    trap_cases = 0
    ok_cases = 0
    vectors = []

    for row in rust_rows:
        fn = row["fn"]
        call_args = row["args"]
        covered_fns.add(fn)
        try:
            crust_val = call(module, fn, *call_args)
            crust_out = {"status": "ok", "value": crust_val}
        except CrustTrap as exc:
            crust_out = {"status": "trap", "kind": "panic", "message": str(exc)}

        if row["status"] == "ok":
            ok_cases += 1
            matched = crust_out["status"] == "ok" and crust_out["value"] == row["value"]
        else:
            trap_cases += 1
            matched = crust_out["status"] == "trap"

        entry = {
            "fn": fn,
            "args": call_args,
            "rust": row,
            "crust": crust_out,
            "match": matched,
        }
        vectors.append(entry)
        if not matched:
            mismatches.append(entry)

    result = {
        "schema": "crust-anything/ca07-diff/v1",
        "source_repo": "https://github.com/rust-lang/log",
        "source_revision": "38d4dd42bac93ebca745e1d5e935205275ae8861",
        "rustc_version": rustc_version,
        "rust_compiler_flags": "--edition 2021 -C overflow-checks=yes",
        "rust_execution_env": docker_image or "host",
        "comparison_semantics": {
            "value_equality": "exact (u64 == u64, bool == bool, str == str)",
            "trap_equality": "Rust panic (unwrap/bounds/overflow) == CrustTrap",
            "abi_encodings": {
                "Level": "Error=1, Warn=2, Info=3, Debug=4, Trace=5",
                "LevelFilter": "Off=0, Error=1, Warn=2, Info=3, Debug=4, Trace=5",
                "Option<Level>": "0=None, 1..=5=Some(Level)",
                "Option<LevelFilter>": "18446744073709551615=None, 0..=5=Some(LevelFilter)",
                "cmp::Ordering": "0=Less, 1=Equal, 2=Greater",
            },
            "scope_note": "All 16 automatically lowered functions checked against pinned rustc; source-scan denominator remains 277 non-test bodies (69 test excluded, 261 blocked).",
        },
        "artifact_sha256": {
            "diff_harness.rs": sha256_file(HARNESS_RS),
            "generated/log_core.crust": sha256_file(CRUST_FILE),
        },
        "summary": {
            "functions_covered": len(covered_fns),
            "functions_list": sorted(covered_fns),
            "total_vectors": len(vectors),
            "ok_vectors": ok_cases,
            "trap_vectors": trap_cases,
            "matched": len(vectors) - len(mismatches),
            "mismatched": len(mismatches),
        },
        "vectors": vectors,
    }

    if args.write:
        OUT_JSON.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(result["summary"], indent=2))
    if mismatches:
        print("MISMATCHES:", json.dumps(mismatches, indent=2), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
