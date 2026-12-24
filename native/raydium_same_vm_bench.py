#!/usr/bin/env python3
"""Same-VM LiteSVM CU benchmark: Crust vs Raydium cp-swap (3d69122) exact-in quote.

usage: python3 -m native.raydium_same_vm_bench --out-dir DIR [--cases 12000] [--write-receipt]

Compiles Crust's native/examples/raydium_exact_in.crust (sBPF v3) and minimal no_std
Rust sBPF v3 builds of Raydium's CurveCalculator::swap_base_input (commit 3d69122) plus
a stripped quote-only Rust u128 baseline, all sharing the exact same raw-entrypoint ABI
(1 writable 48-byte account, 80-byte instruction data, no Anchor or account-deserialization
overhead). Runs every ELF in the same LiteSVM instance over the exact 44,136-swap corpus
from docs/raydium-quote.md (+ 500 out-of-domain cases = 44,636 total) and verifies zero
output or refusal mismatches.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from compiler.sbpf_wide_expr import compile_wide_expr
from native.raydium_quote import (
    CRATE as HOST_REF_CRATE,
    QUOTE,
    RATE,
    RAYDIUM,
    U,
    edges,
    outside,
    randoms,
    with_minimums,
)
from native.wide_expr_bench import VM

ROOT = Path(__file__).resolve().parents[1]
SBF_CRATE = ROOT / "sdk/raydium-cpmm-sbf-bench"
RECEIPT_PATH = ROOT / "native/receipts/raydium-cp-swap-same-vm.json"


def summarize(values: list[int]) -> dict:
    if not values:
        return {"cases": 0}
    s = sorted(values)
    n = len(s)
    mid = n // 2
    median = s[mid] if n % 2 else round((s[mid - 1] + s[mid]) / 2, 1)
    p95 = s[min(n - 1, int(0.95 * (n - 1)))]
    return {
        "cases": n,
        "mean": round(sum(s) / n, 2),
        "median": median,
        "p95": p95,
        "min": s[0],
        "max": s[-1],
    }


def pct_reduction(crust_mean: float, other_mean: float) -> float:
    return round((1.0 - crust_mean / other_mean) * 100.0, 2)


def build_rust_sbf(out_dir: Path, name: str, feature: str, opt_level: str, overflow_checks: bool, arch: str = "v3") -> Path:
    dest = out_dir / name
    dest.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["CARGO_PROFILE_RELEASE_OPT_LEVEL"] = opt_level
    env["CARGO_PROFILE_RELEASE_OVERFLOW_CHECKS"] = "true" if overflow_checks else "false"
    cmd = [
        "cargo-build-sbf",
        "--skip-tools-install",
        "--arch", arch,
        "--sbf-out-dir", str(dest),
        "--",
        "--no-default-features",
        "--features", feature,
    ]
    subprocess.run(cmd, cwd=SBF_CRATE, env=env, check=True)
    elf_path = dest / "raydium_cpmm_sbf_bench.so"
    if not elf_path.exists():
        raise FileNotFoundError(f"expected compiled ELF at {elf_path}")
    return elf_path


def build_host_ref(target_dir: Path | None) -> Path:
    env = os.environ.copy()
    if target_dir is not None:
        env["CARGO_TARGET_DIR"] = str(target_dir)
    subprocess.run(
        ["cargo", "build", "--release", "--locked", "--quiet"],
        cwd=HOST_REF_CRATE,
        env=env,
        check=True,
    )
    base = target_dir if target_dir is not None else HOST_REF_CRATE / "target"
    return base / "release/raydium-cpmm-reference"


def toolchain_versions() -> dict:
    sbf_out = subprocess.run(["cargo-build-sbf", "--version"], capture_output=True, text=True, check=True).stdout.strip()
    lines = [l.strip() for l in sbf_out.splitlines() if l.strip()]
    return {
        "cargo_build_sbf": lines[0] if lines else sbf_out,
        "platform_tools": lines[1] if len(lines) > 1 else "",
        "sbf_rustc": lines[2] if len(lines) > 2 else "",
        "target_arch": "sBPF v3",
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out-dir", type=Path, required=True)
    p.add_argument("--cases", type=int, default=12000, help="random swaps before minimum-output variants (12000 -> 44,136 swaps)")
    p.add_argument("--write-receipt", action="store_true", help="write native/receipts/raydium-cp-swap-same-vm.json")
    a = p.parse_args()

    missing = [t for t in ("cargo", "cargo-build-sbf") if not shutil.which(t)]
    try:
        from solders import __version__ as solders_version
    except ImportError as e:
        missing.append(str(e.name))
    if missing:
        sys.exit("missing: " + ", ".join(missing))

    a.out_dir.mkdir(parents=True, exist_ok=True)
    target_dir = Path(os.environ["CARGO_TARGET_DIR"]) if "CARGO_TARGET_DIR" in os.environ else None

    print("1/4 Building host reference (raydium-cp-swap@3d69122)...")
    host_bin = build_host_ref(target_dir)
    cases, answers = with_minimums(host_bin, [*edges(), *randoms(a.cases, 2026)])
    out_cases = list(outside(500, 11))
    print(f"    Corpus: {len(cases)} in-domain swaps + {len(out_cases)} out-of-domain = {len(cases) + len(out_cases)} total")

    print("2/4 Compiling Crust and Rust sBPF v3 ELFs...")
    crust_source = QUOTE.read_text(encoding="utf-8")
    crust_bytes = compile_wide_expr(crust_source)
    (a.out_dir / "raydium_exact_in.so").write_bytes(crust_bytes)

    variants = [
        {
            "key": "crust",
            "label": "Crust native exact-in quote (sbpf-wide-expr, sBPF v3)",
            "scope": "quote-only pricing + domain/minimum checks",
            "build_flags": "compile_wide_expr (sBPF v3)",
            "bytes": crust_bytes,
        },
        {
            "key": "raydium_cp_swap_verbatim_release",
            "label": "raydium-cp-swap CurveCalculator::swap_base_input (Raydium release profile)",
            "scope": "verbatim CurveCalculator::swap_base_input (includes protocol/fund/creator fee splits and post-swap vault accounting) + same raw ABI & domain/minimum checks",
            "build_flags": "cargo-build-sbf --arch v3, feature=verbatim, opt-level=3, overflow-checks=true, lto=fat, codegen-units=1, panic=abort, strip=true",
            "bytes": build_rust_sbf(a.out_dir, "verbatim-release", "verbatim", "3", True).read_bytes(),
        },
        {
            "key": "raydium_cp_swap_verbatim_opt_z",
            "label": "raydium-cp-swap CurveCalculator::swap_base_input (best-CU Rust flags: opt-level=z, overflow-checks=false)",
            "scope": "verbatim CurveCalculator::swap_base_input + same raw ABI & domain/minimum checks",
            "build_flags": "cargo-build-sbf --arch v3, feature=verbatim, opt-level=z, overflow-checks=false, lto=fat, codegen-units=1, panic=abort, strip=true",
            "bytes": build_rust_sbf(a.out_dir, "verbatim-opt-z", "verbatim", "z", False).read_bytes(),
        },
        {
            "key": "rust_quote_only",
            "label": "Stripped quote-only Rust u128 baseline (same quote-only scope as Crust)",
            "scope": "quote-only pricing (no protocol/fund/creator fee splits or vault accounting) + same raw ABI & domain/minimum checks",
            "build_flags": "cargo-build-sbf --arch v3, feature=quote-only, opt-level=3, overflow-checks=false, lto=fat, codegen-units=1, panic=abort, strip=true",
            "bytes": build_rust_sbf(a.out_dir, "quote-only", "quote-only", "3", False).read_bytes(),
        },
    ]

    for v in variants:
        print(f"    {v['key']:34s}: {len(v['bytes']):5d} bytes  sha256={hashlib.sha256(v['bytes']).hexdigest()[:16]}...")

    print("3/4 Running all ELFs in LiteSVM...")
    vm = VM()
    pids = {v["key"]: vm.deploy(v["bytes"]) for v in variants}

    buckets = ("all_accepted", "everyday", "wide", "refused_in_domain", "refused_outside_domain", "all_cases")
    cu_data = {v["key"]: {b: [] for b in buckets} for v in variants}
    tally: dict[str, int] = {"accepted": 0}
    vs = {
        v["key"]: {
            "accepted": {"lower": 0, "equal": 0, "higher": 0},
            "all_cases": {"lower": 0, "equal": 0, "higher": 0},
        }
        for v in variants
        if v["key"] != "crust"
    }

    for idx, (case, answer) in enumerate(zip(cases, answers)):
        x, y, gross, trade, creator, protocol, fund, on_input, minimum = case
        words = [x, y, gross, trade, creator, on_input, minimum, protocol, fund]
        ok = isinstance(answer, list)
        want = answer[0] if ok else None
        is_everyday = ok and gross * max(y, RATE) <= U and x > 0 and y > 0 and gross > 0

        key_name = "accepted" if ok else "refused: " + answer
        tally[key_name] = tally.get(key_name, 0) + 1

        step_cu = {}
        for v in variants:
            k = v["key"]
            got, cu = vm.run(pids[k], words)
            if got != want:
                raise AssertionError(f"MISMATCH on in-domain case #{idx} {case}: want={want}, {k}={got}")
            step_cu[k] = cu
            cu_data[k]["all_cases"].append(cu)
            if ok:
                cu_data[k]["all_accepted"].append(cu)
                cu_data[k]["everyday" if is_everyday else "wide"].append(cu)
            else:
                cu_data[k]["refused_in_domain"].append(cu)

        c_cu = step_cu["crust"]
        for k, cmp_dict in vs.items():
            o_cu = step_cu[k]
            slot = "lower" if c_cu < o_cu else "equal" if c_cu == o_cu else "higher"
            cmp_dict["all_cases"][slot] += 1
            if ok:
                cmp_dict["accepted"][slot] += 1

    for idx, case in enumerate(out_cases):
        x, y, gross, trade, creator, protocol, fund, on_input, minimum = case
        words = [x, y, gross, trade, creator, on_input, minimum, protocol, fund]
        tally["refused: outside the domain"] = tally.get("refused: outside the domain", 0) + 1
        step_cu = {}
        for v in variants:
            k = v["key"]
            got, cu = vm.run(pids[k], words)
            if got is not None:
                raise AssertionError(f"OUTSIDE case #{idx} {case} accepted by {k}: {got}")
            step_cu[k] = cu
            cu_data[k]["all_cases"].append(cu)
            cu_data[k]["refused_outside_domain"].append(cu)
        c_cu = step_cu["crust"]
        for k, cmp_dict in vs.items():
            o_cu = step_cu[k]
            slot = "lower" if c_cu < o_cu else "equal" if c_cu == o_cu else "higher"
            cmp_dict["all_cases"][slot] += 1

    print("4/4 Summarizing results (0 mismatches across all cases)...")
    programs_out = {}
    for v in variants:
        k = v["key"]
        programs_out[k] = {
            "label": v["label"],
            "scope": v["scope"],
            "build_flags": v["build_flags"],
            "elf_bytes": len(v["bytes"]),
            "elf_sha256": hashlib.sha256(v["bytes"]).hexdigest(),
            "mismatches": 0,
            "compute_units": {b: summarize(cu_data[k][b]) for b in buckets},
        }

    crust_cu = programs_out["crust"]["compute_units"]
    crust_against = {}
    for k, cmp_dict in vs.items():
        other_cu = programs_out[k]["compute_units"]
        crust_against[k] = {
            **cmp_dict,
            "cu_reduction_pct": {
                "everyday": pct_reduction(crust_cu["everyday"]["mean"], other_cu["everyday"]["mean"]),
                "wide": pct_reduction(crust_cu["wide"]["mean"], other_cu["wide"]["mean"]),
                "all_accepted": pct_reduction(crust_cu["all_accepted"]["mean"], other_cu["all_accepted"]["mean"]),
                "all_cases": pct_reduction(crust_cu["all_cases"]["mean"], other_cu["all_cases"]["mean"]),
            },
            "speedup_ratio": {
                "everyday": round(other_cu["everyday"]["mean"] / crust_cu["everyday"]["mean"], 2),
                "wide": round(other_cu["wide"]["mean"] / crust_cu["wide"]["mean"], 2),
                "all_accepted": round(other_cu["all_accepted"]["mean"] / crust_cu["all_accepted"]["mean"], 2),
            },
            "elf_size_ratio": round(programs_out[k]["elf_bytes"] / programs_out["crust"]["elf_bytes"], 2),
        }

    receipt = {
        "schema": "crust/raydium-same-vm-cu/v1",
        "protocol": "Raydium cp-swap exact-in quote (same-VM CU comparison)",
        "vm": f"LiteSVM (solders {solders_version})",
        "toolchains": toolchain_versions(),
        "reference": {
            **RAYDIUM,
            "host_oracle": "sdk/raydium-cpmm-reference (CurveCalculator::swap_base_input + zero-output and minimum-output checks)",
            "sbf_crate": "sdk/raydium-cpmm-sbf-bench",
        },
        "corpus": {
            "in_domain_swaps": len(cases),
            "outside_domain_cases": len(out_cases),
            "total_cases": len(cases) + len(out_cases),
            "outcomes": dict(sorted(tally.items())),
            "mismatches": 0,
        },
        "programs": programs_out,
        "crust_against": crust_against,
        "methodology": [
            "All ELFs target sBPF v3 and run inside the same LiteSVM instance on the exact same 80-byte instruction payloads and 48-byte writable output account.",
            "Every program uses the same minimal raw entrypoint ABI (1 account, writable, 48 data bytes, 80 ix bytes, owner == program_id) with zero Anchor, solana-program, or token-account deserialization overhead.",
            "Both Raydium's verbatim CurveCalculator::swap_base_input (under Raydium's own Cargo.toml release profile and under best-CU opt-level=z flags) and a stripped quote-only Rust u128 baseline (matching Crust's quote-only scope) are measured so the fee-splitting scope difference is transparent.",
        ],
        "not_covered": [
            "Raydium's full deployed Anchor program (account deserialization, pool status/open-time checks, SPL/Token-2022 CPI transfers)",
            "exact-out swaps and Token-2022 transfer fees",
            "hand-written inline-assembly or custom u64-fast-path Rust rewrites of __udivti3",
        ],
        "not_claimed": [
            "a security audit",
            "review or endorsement by Raydium",
            "a whole-instruction comparison including SPL Token CPIs",
        ],
    }

    out_receipt = a.out_dir / "raydium-cp-swap-same-vm.json"
    out_receipt.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    if a.write_receipt:
        RECEIPT_PATH.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote committed receipt: {RECEIPT_PATH}")
    print(f"Wrote receipt: {out_receipt}\n")

    for k, pdata in programs_out.items():
        ev = pdata["compute_units"]["everyday"]
        wd = pdata["compute_units"]["wide"]
        ac = pdata["compute_units"]["all_accepted"]
        print(
            f"{k:34s} | {pdata['elf_bytes']:5d} B | "
            f"everyday mean={ev['mean']:7.2f} p95={ev['p95']:4d} max={ev['max']:4d} | "
            f"wide mean={wd['mean']:7.2f} p95={wd['p95']:4d} max={wd['max']:4d} | "
            f"all_acc mean={ac['mean']:7.2f}"
        )


if __name__ == "__main__":
    main()
