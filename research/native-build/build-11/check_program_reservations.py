#!/usr/bin/env python3
"""Build and prove the BUILD-11 reservation catalog, and refuse a build that is not proved.

Usage, from the repository root:
    python3 research/native-build/build-11/check_program_reservations.py --part good
    python3 research/native-build/build-11/check_program_reservations.py --part good-2
    python3 research/native-build/build-11/check_program_reservations.py --part broken_zero_units
    ... one per broken variant ...
    python3 research/native-build/build-11/check_program_reservations.py --check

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
PARTS = HERE / "program" / "proof-reservation-parts"
GOOD = HERE / "program" / "reservation_catalog.crust"
BROKEN_DIR = HERE / "program" / "broken"

BROKEN = {
    # The rule each variant is expected to break first.
    "broken_unknown_equipment": "always equipment_id > 0",
    "broken_zero_units": "always units > 0 && units <= total_units",
    "broken_window": "always end_tick > start_tick && end_tick <= 4294967295",
    "broken_scale_zero": "always unit_scale > 0",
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


def check_all() -> int:
    needed = ["good", "good-2", *BROKEN]
    missing = [n for n in needed if not (PARTS / f"{n}.json").exists()]
    if missing:
        print(f"missing parts: {', '.join(missing)}; run each part first", file=sys.stderr)
        return 1
    records = {n: json.loads((PARTS / f"{n}.json").read_text()) for n in needed}

    problems = []
    good, good2 = records["good"], records["good-2"]
    if good["status"] != "proved":
        problems.append(f"good program status is {good['status']}, not proved")
    if good["rules_proved"] != good["rules_total"]:
        problems.append(f"good program proved {good['rules_proved']}/{good['rules_total']} rules")
    if good["elf_sha256"] != good2["elf_sha256"] or good["elf_bytes"] != good2["elf_bytes"]:
        problems.append("two builds do not agree on the ELF")
    if good["receipt"] != good2["receipt"]:
        problems.append("two builds do not agree on the receipt")
    for name, expected in BROKEN.items():
        rec = records[name]
        if rec["status"] == "proved":
            problems.append(f"{name} was proved; it must be refused")
            continue
        first = rec["failed_rules"][0] if rec["failed_rules"] else ""
        if not first.startswith(expected):
            problems.append(f"{name}: refused rule {first!r} is not the expected {expected!r}")

    if problems:
        for line in problems:
            print("PROBLEM:", line, file=sys.stderr)
        return 1
    print("check OK: good proved, two builds identical, four broken variants refused")
    for name in BROKEN:
        rec = records[name]
        print(f"  {name}: {rec['status']} -> {rec['failed_rules'][0][:80]}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--part", help="build and prove one part")
    parser.add_argument("--check", action="store_true", help="verify every part")
    args = parser.parse_args()
    if args.check:
        return check_all()
    if not args.part:
        parser.error("one of --part or --check is required")
    return run_part(args.part)


if __name__ == "__main__":
    sys.exit(main())
