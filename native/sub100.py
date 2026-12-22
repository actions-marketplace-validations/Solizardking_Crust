"""Score a program in the Sub-100 CU Challenge (benchmarks/SUB-100-CHALLENGE.md).

    python -m native.sub100 finance ENTRY.so              the frozen workload, all 8 shards
    python -m native.sub100 finance ENTRY.so --seed N     a fresh workload, the same for both sides
    python -m native.sub100 finance ENTRY.so --shards 1   a quick look at the first shard

Tracks: finance, draft-amm. Crust is compiled here and runs on the same inputs in the same local
LiteSVM. Every result, accepted or refused, is checked against the reference. Exit 0 means the
entry had no wrong result and a lower mean than Crust; a full frozen run and a fresh seed are both
needed to win. The entry runs only inside LiteSVM. Nothing here uses a network or a key with funds.
"""
import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from native import bench_loop as loop
from native import finance_full_score

TRACKS = {"finance": "finance-full", "draft-amm": "draft-amm"}
FROZEN_SEED, SHARDS, PER_SHARD = 20261222, 8, 62_500


def shard(job):
    """One lane of one shard, seeded exactly as ``bench_loop.load`` seeds it, with an exact CU sum."""
    elf, lane, seed, index, count = job
    lane_seed = int(loop.sha(f"{seed}:{index}:{lane}".encode())[:15], 16)
    exact, stats = [], finance_full_score.stats

    def summed(values):
        values = list(values)
        exact.append(sum(values))
        return stats(values)
    finance_full_score.stats = summed           # its report keeps only rounded means
    try:
        row = loop.LOADS[lane](elf, lane_seed, count)
    finally:
        finance_full_score.stats = stats
    return {**row, "cu_sum": sum(exact) if lane == "finance-full" else row["cu_sum"]}


def score(elf, lane, seed=FROZEN_SEED, shards=SHARDS, count=PER_SHARD, pool=None):
    rows = list((pool.map if pool else map)(shard, [(elf, lane, seed, i, count) for i in range(shards)]))
    add = lambda key: sum(r[key] for r in rows)
    return {"elf_bytes": len(elf), "elf_sha256": loop.sha(elf), "transactions": add("transactions"),
            "accepted": add("accepted"), "rejected": add("rejected"), "wrong_results": add("mismatches"),
            "cu_sum": add("cu_sum"), "cu_mean": round(add("cu_sum") / add("accepted"), 4) if add("accepted") else None,
            "cu_max": max((r["cu_max"] for r in rows if r["cu_max"] is not None), default=None),
            "results_sha256": hashlib.sha256("".join(r["results_sha256"] for r in rows).encode()).hexdigest()}


def verdict(entry, crust):
    """An entry must give every result Crust gives, so the accepted counts and digests are equal too."""
    if entry["wrong_results"] or entry["results_sha256"] != crust["results_sha256"]:
        return "not valid: results differ from the reference"
    if entry["cu_sum"] < crust["cu_sum"]:
        return "lower mean than Crust on this workload"
    return "same mean as Crust on this workload" if entry["cu_sum"] == crust["cu_sum"] else "Crust has the lower mean"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("track", choices=TRACKS)
    ap.add_argument("entry", type=Path)
    ap.add_argument("--seed", type=int, default=FROZEN_SEED)
    ap.add_argument("--shards", type=int, choices=range(1, SHARDS + 1), default=SHARDS)
    a = ap.parse_args(argv)
    lane = TRACKS[a.track]
    with ProcessPoolExecutor() as pool:
        crust = score(loop.compile_target(lane), lane, a.seed, a.shards, pool=pool)
        entry = score(a.entry.read_bytes(), lane, a.seed, a.shards, pool=pool)
    if crust["wrong_results"]:
        raise SystemExit("Crust itself gave a wrong result here; please report it")
    result = verdict(entry, crust)
    print(json.dumps({"schema": "crust/sub-100-challenge/v1", "track": a.track, "seed": a.seed, "shards": a.shards,
                      "frozen_workload": (a.seed, a.shards) == (FROZEN_SEED, SHARDS),
                      "crust": crust, "entry": entry, "result": result}, indent=2))
    return 0 if result.startswith("lower") else 1


if __name__ == "__main__":
    raise SystemExit(main())
