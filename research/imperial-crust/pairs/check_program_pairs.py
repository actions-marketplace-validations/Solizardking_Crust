#!/usr/bin/env python3
"""Build and prove the IMP-07 pairs catalog, and refuse a build that is not proved.

Each proof is one part, so the whole set can be run one part per shell invocation. Parts are
written under `program/proof-pairs-parts/` and `--check` verifies the whole set.

Usage, from the repository root:
    python3 research/imperial-crust/pairs/check_program_pairs.py --part good
    python3 research/imperial-crust/pairs/check_program_pairs.py --part good-2
    python3 research/imperial-crust/pairs/check_program_pairs.py --part broken_same_asset
    ... one per broken variant ...
    python3 research/imperial-crust/pairs/check_program_pairs.py --check

The good program must be PROVED and its two independent builds must agree byte for byte (ELF,
and every rule verdict), ignoring only the wall-clock `seconds` field. Every broken variant
must come back refused, with the rule that was expected to break. A variant that proves is a
failure of this check, not a success.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PARTS = HERE / "program" / "proof-pairs-parts"
GOOD = HERE / "program" / "pairs_catalog.crust"
BROKEN_DIR = HERE / "program" / "broken"

BROKEN = {
    # The rule each variant is expected to break first.
    "broken_same_asset": "always base_id != quote_id",
    "broken_tick_zero": "always tick > 0 && lot > 0",
    "broken_uncapped_display": "ensure pair.last_shown <= 4294967295",
    "broken_scale_zero": "always price_scale > 0 && size_scale > 0",
}


def crust() -> str:
    return str(ROOT / "crust")


def strip_seconds(receipt: dict) -> dict:
    out = json.loads(json.dumps(receipt))
    out.pop("seconds", None)
    return out


def run_part(name: str) -> int:
    PARTS.mkdir(parents=True, exist_ok=True)
    if name in ("good", "good-2"):
        source = GOOD
    elif name in BROKEN:
        source = BROKEN_DIR / f"{name}.crust"
    else:
        print(f"unknown part {name}", file=sys.stderr)
        return 2
    out_dir = PARTS / name
    if out_dir.exists():
        shutil.rmtree(out_dir)
    proc = subprocess.run(
        [crust(), "program", str(source), "--out-dir", str(out_dir), "--json"],
        capture_output=True, text=True,
    )
    receipts = sorted(out_dir.glob("*.proof.json"))
    if not receipts:
        print(f"{name}: no receipt written\n{proc.stdout[-800:]}\n{proc.stderr[-800:]}", file=sys.stderr)
        return 1
    receipt = json.loads(receipts[0].read_text())
    record = {
        "part": name,
        "source": str(source.relative_to(ROOT)),
        "status": receipt["status"],
        "rules_total": len(receipt["rules"]),
        "rules_proved": sum(1 for r in receipt["rules"] if r.get("status") == "proved"),
        "failed_rules": [r["rule"] for r in receipt["rules"] if r.get("status") != "proved"],
        "first_failed": next((r for r in receipt["rules"] if r.get("status") != "proved"), None),
        "elf_sha256": receipt["elf_sha256"],
        "elf_bytes": receipt["elf_bytes"],
        "source_sha256": receipt["source_sha256"],
        "bytes_status": receipt.get("bytes", {}).get("status"),
        "bytes_reason": receipt.get("bytes", {}).get("reason"),
        "exit_code": proc.returncode,
        "receipt": strip_seconds(receipt),
    }
    (PARTS / f"{name}.json").write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")
    print(f"{name}: {record['status']} {record['rules_proved']}/{record['rules_total']} rules, "
          f"ELF {record['elf_bytes']} bytes {record['elf_sha256'][:16]}")
    if record["failed_rules"]:
        print(f"  first refused rule: {record['failed_rules'][0][:110]}")
    return 0


def check() -> int:
    needed = ["good", "good-2"] + list(BROKEN)
    missing = [n for n in needed if not (PARTS / f"{n}.json").exists()]
    if missing:
        print(f"missing parts: {missing}", file=sys.stderr)
        return 1
    parts = {n: json.loads((PARTS / f"{n}.json").read_text()) for n in needed}
    problems = []
    good = parts["good"]
    if good["status"] != "proved":
        problems.append(f"good build is {good['status']}, not proved")
    if good["rules_proved"] != good["rules_total"]:
        problems.append(f"good build proved {good['rules_proved']} of {good['rules_total']} rules")
    second = parts["good-2"]
    if second["elf_sha256"] != good["elf_sha256"] or second["elf_bytes"] != good["elf_bytes"]:
        problems.append("the two good builds produced different ELF bytes")
    if second["receipt"] != good["receipt"]:
        problems.append("the two good builds produced different receipts (ignoring seconds)")
    for name, expected in BROKEN.items():
        part = parts[name]
        if part["status"] == "proved":
            problems.append(f"{name} proved; a broken variant must be refused")
            continue
        if not part["failed_rules"]:
            problems.append(f"{name} was refused without naming a broken rule")
            continue
        if expected not in part["failed_rules"][0]:
            problems.append(f"{name} broke a different rule than expected: {part['failed_rules'][0][:90]}")
    summary = {
        "schema": "imperial-crust/pairs-program-check/v1",
        "good": {k: good[k] for k in ("status", "rules_total", "rules_proved", "elf_sha256",
                                      "elf_bytes", "source_sha256", "bytes_status")},
        "determinism": {"identical_elf": parts["good"]["elf_sha256"] == second["elf_sha256"],
                        "identical_receipt": parts["good"]["receipt"] == second["receipt"]},
        "broken": {n: {"status": parts[n]["status"], "first_refused_rule": parts[n]["failed_rules"][0][:160]}
                   for n in BROKEN},
        "problems": problems,
        "ok": not problems,
    }
    (HERE / "proof_results_pairs.json").write_text(json.dumps(summary, indent=1, sort_keys=True) + "\n")
    print(json.dumps(summary["good"], indent=1))
    print("determinism:", summary["determinism"])
    for name, info in summary["broken"].items():
        print(f"  {name}: {info['status']} -> {info['first_refused_rule'][:80]}")
    if problems:
        for p in problems:
            print("PROBLEM:", p, file=sys.stderr)
        return 1
    print("check OK: good proved, two builds identical, four broken variants refused")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--part")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.part:
        return run_part(args.part)
    if args.check:
        return check()
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
