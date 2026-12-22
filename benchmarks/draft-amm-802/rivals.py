#!/usr/bin/env python3
"""Join a local 802-swap Crust run to 0sumTX's published per-swap CU.

Run replay.py first, then pass the same output directory. Two pinned CSVs are
downloaded and refused on any other digest. The script checks that every
trade matches, that local Crust CU equals 0sumTX's own Crust measurement on
LiteSVM 0.13.1, and counts swaps against Rootbit and Rattle.

Rootbit and Rattle CU are published readings. No rival ELF is loaded here.
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

BASE = "https://raw.githubusercontent.com/0sumTX/rootbit-amm-replay/"
SOURCES = {
    # Rattle v0.4.0 and Rootbit v3.5 candidate, 800 swaps.
    "pool_sizes": (
        "443a66affb037ba8a357e188c9227373f999d4f2/results/pool-sizes.csv",
        "40485a1682336b670f146a7f7a2799d0cbf75b9a9ea56c514036e21c8bc1c869",
    ),
    # Crust #124 and Rootbit v3.5 candidate on one VM, 802 swaps.
    "same_vm_rerun": (
        "91c95356170d6fafbc7906500ddc2c6a6076b370/results/crust-124/swaps.csv",
        "a3a7e5bd05a6690e152a0c35b874cb2800b8596b7db13ddfeeda1a783d1a46b0",
    ),
}
TRADE = ("direction", "amount_in", "min_out", "reserve_x", "reserve_y")


def fetch(name: str) -> list[dict[str, str]]:
    path, want = SOURCES[name]
    with urllib.request.urlopen(BASE + path, timeout=30) as response:
        data = response.read()
    got = hashlib.sha256(data).hexdigest()
    if got != want:
        raise SystemExit(f"{name} SHA-256 {got} != {want}")
    return list(csv.DictReader(data.decode().splitlines()))


def key(row: dict[str, str]) -> tuple[int, int, int]:
    return int(row["start_x"]), int(row["start_y"]), int(row["swap"])


def compare(crust: list[int], rival: list[int]) -> dict[str, object]:
    return {
        "mean_cu": round(sum(rival) / len(rival), 2),
        "max_cu": max(rival),
        "crust_lower": sum(a < b for a, b in zip(crust, rival)),
        "equal": sum(a == b for a, b in zip(crust, rival)),
        "crust_higher": sum(a > b for a, b in zip(crust, rival)),
    }


def join(local, pool_sizes, rerun) -> dict[str, object]:
    ours = {key(r): int(r["local_cu"]) for r in local}
    same_vm = {key(r): r for r in rerun}
    if len(ours) != 802 or ours.keys() != same_vm.keys():
        raise SystemExit("local run and same-VM rerun cover different swaps")
    moved = [k for k in ours if ours[k] != int(same_vm[k]["crust_124_cu"])]
    if moved:
        raise SystemExit(f"Crust CU differs between VMs on {len(moved)} swaps")

    published = {}
    for row in pool_sizes:
        size = int(row["start_each_side"])
        k = (size, size, int(row["swap"]))
        if k in published or k not in same_vm:
            raise SystemExit(f"unexpected swap {k}")
        other = same_vm[k]
        if any(row[f] != other[f] for f in TRADE) or row["rootbit_cu"] != other["rootbit_cu"]:
            raise SystemExit(f"trade or Rootbit CU differs on {k}")
        published[k] = row
    if len(published) != 800:
        raise SystemExit("expected 800 pool-size swaps")

    def summary(keys):
        mine = [ours[k] for k in keys]
        return {
            "swaps": len(keys),
            "crust": {"mean_cu": round(sum(mine) / len(mine), 2), "max_cu": max(mine)},
            "rootbit": compare(mine, [int(published[k]["rootbit_cu"]) for k in keys]),
            "rattle": compare(mine, [int(published[k]["rattle_cu"]) for k in keys]),
        }

    return {
        "schema": "crust/draft-amm-rivals/v1",
        "sources": {n: {"path": p, "sha256": d} for n, (p, d) in SOURCES.items()},
        "crust_cu_equal_across_vms": len(ours),
        "rivals_measured_by": "0sumTX, LiteSVM 0.13.1",
        "rootbit": "v3.5 candidate ac9dcdf0, default build",
        "rattle": "rattlec v0.4.0 (f8f0eee5), AMM patched by 0sumTX for the Anchor client",
        "rival_elfs_loaded_here": False,
        "pools": [
            {"size": size, **summary([k for k in published if k[0] == size])}
            for size in sorted({k[0] for k in published})
        ],
        "all_pools": summary(list(published)),
    }


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/tmp/draft-amm-802")
    with (out / "results.csv").open(newline="") as handle:
        local = list(csv.DictReader(handle))
    result = join(local, fetch("pool_sizes"), fetch("same_vm_rerun"))
    (out / "rivals.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    total = result["all_pools"]
    print("Crust CU equal on both VMs:", result["crust_cu_equal_across_vms"], "of 802")
    for name in ("rootbit", "rattle"):
        r = total[name]
        print(f"{name}: {r['crust_lower']} lower, {r['equal']} equal, {r['crust_higher']} higher")


if __name__ == "__main__":
    main()
