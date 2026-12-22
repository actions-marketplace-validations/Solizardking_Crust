#!/usr/bin/env python3
"""Summarize a same-VM run of the Crust, Rootbit and Rattle AMM binaries.

usage: same_vm.py REPLAY_CHECKOUT RUN_DIR

RUN_DIR/elf holds crust.so, rootbit.so and rattle.so. RUN_DIR/csv holds
NAME-RESERVE.csv files written by 0sumTX's draft-compare runner. Every trade
and CU reading must equal the published rows; binaries must match the pins.
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path

PINS = {
    "crust": "c30498e7d726846a1e931466e968a7621089cec0ffe44e4b5df8890a5612f56c",
    "rootbit": "d031f1c1a87e5b41a365336b13504605223bce8bf974c7f686e95996278da88c",
    "rattle": "a9c70c3d7cd6a5db223ca3cbb9ca2eeaa387a72ca694c6f35c875b52aa663652",
}
SIZES = [500_000 * 10**i for i in range(8)]
BOUNDARY = [4_294_967_295, 4_294_967_296]
TRADE = ("direction", "amount_in", "min_out", "reserve_x", "reserve_y")


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def main() -> None:
    replay, run = Path(sys.argv[1]), Path(sys.argv[2])
    elfs = {n: (run / "elf" / f"{n}.so").read_bytes() for n in PINS}
    for name, data in elfs.items():
        if hashlib.sha256(data).hexdigest() != PINS[name]:
            raise SystemExit(f"{name}.so does not match its pin")
    cu: dict[str, dict[tuple[int, int], int]] = {n: {} for n in PINS}
    trades: dict[str, dict[tuple[int, int], tuple]] = {n: {} for n in PINS}
    for name in PINS:
        for size in SIZES + BOUNDARY:
            # Only the first swap of each asymmetric pool is in the test set.
            for r in rows(run / "csv" / f"{name}-{size}.csv")[: 100 if size in SIZES else 1]:
                k = (size, int(r["swap"]))
                cu[name][k] = int(r["candidate_cu"])
                trades[name][k] = tuple(r[t] for t in TRADE)

    published = {(int(r["start_y"]), int(r["swap"])): r
                 for r in rows(replay / "results/crust-124/swaps.csv")}
    rattle = {(int(r["start_each_side"]), int(r["swap"])): r
              for r in rows(replay / "results/pool-sizes.csv")}
    if len(published) != 802 or len(rattle) != 800:
        raise SystemExit("unexpected published row count")
    for name in PINS:
        if cu[name].keys() != published.keys():
            raise SystemExit(f"{name} covers different swaps")
    for k, r in published.items():
        want = tuple(r[t] for t in TRADE)
        if any(trades[n][k] != want for n in PINS):
            raise SystemExit(f"trade differs on {k}")
        if cu["crust"][k] != int(r["crust_124_cu"]) or cu["rootbit"][k] != int(r["rootbit_cu"]):
            raise SystemExit(f"CU differs from the published reading on {k}")
        if k in rattle and cu["rattle"][k] != int(rattle[k]["rattle_cu"]):
            raise SystemExit(f"Rattle CU differs from the published reading on {k}")

    keys = list(published)
    receipt = {
        "schema": "crust/draft-amm-same-vm/v1",
        "vm": "LiteSVM 0.13.1",
        "runner": "0sumTX draft-compare e3e333b, Rattle AMM as the reference program",
        "swaps": len(keys),
        "matches_published_cu": True,
        "programs": {
            n: {"elf_sha256": PINS[n], "elf_bytes": len(elfs[n]),
                "mean_cu": round(sum(cu[n].values()) / len(keys), 2),
                "max_cu": max(cu[n].values()),
                "boundary_cu": [cu[n][(y, 1)] for y in BOUNDARY]}
            for n in PINS
        },
        "crust_against": {
            n: {"lower": sum(cu["crust"][k] < cu[n][k] for k in keys),
                "equal": sum(cu["crust"][k] == cu[n][k] for k in keys),
                "higher": sum(cu["crust"][k] > cu[n][k] for k in keys)}
            for n in ("rootbit", "rattle")
        },
        "compilers_with_identical_output": {
            "rootbit": ["ac9dcdf0", "ec5fd4d5"], "rattle": ["f8f0eee5 (v0.4.0)", "eee9c6d"],
        },
    }
    text = json.dumps(receipt, indent=2) + "\n"
    (run / "same-vm.json").write_text(text, encoding="utf-8")
    print(text, end="")


if __name__ == "__main__":
    main()
