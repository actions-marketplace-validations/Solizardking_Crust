#!/usr/bin/env python3
"""Replay the 802-swap draft-AMM comparison against the pinned 0sumTX CSV.

Compiles native/examples/draft_amm.crust, checks the in-repo 100-swap replay,
then runs two one-unit boundary swaps and the 800 pool-size swaps from
pool-sizes.csv. Rootbit CU values are read from that CSV; this script does
not load a Rootbit ELF.
"""
from __future__ import annotations

import csv
import hashlib
import json
import struct
import sys
import urllib.request
from itertools import groupby
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from compiler.sbpf_draft_amm import compile_draft_amm
from native.draft_amm_replay import run_replay

INPUT_URL = (
    "https://raw.githubusercontent.com/0sumTX/rootbit-amm-replay/"
    "443a66affb037ba8a357e188c9227373f999d4f2/results/pool-sizes.csv"
)
INPUT_SHA256 = "40485a1682336b670f146a7f7a2799d0cbf75b9a9ea56c514036e21c8bc1c869"
ELF_SHA256 = "84a104f9d3c280663248ad50f1b1323b0369049238468597965ee2dbaa5cde7a"
POOL_LABELS = {
    500_000: "500K",
    5_000_000: "5M",
    50_000_000: "50M",
    500_000_000: "500M",
    5_000_000_000: "5B",
    50_000_000_000: "50B",
    500_000_000_000: "500B",
    5_000_000_000_000: "5T",
}


def load_inputs(dest: Path) -> bytes:
    with urllib.request.urlopen(INPUT_URL, timeout=30) as response:
        data = response.read()
    digest = hashlib.sha256(data).hexdigest()
    if digest != INPUT_SHA256:
        raise SystemExit(f"pool-sizes.csv SHA-256 {digest} != {INPUT_SHA256}")
    dest.write_bytes(data)
    return data


def main() -> None:
    from solders import __version__
    from solders.account import Account
    from solders.instruction import AccountMeta, Instruction
    from solders.keypair import Keypair
    from solders.litesvm import LiteSVM
    from solders.pubkey import Pubkey
    from solders.transaction import Transaction
    from solders.transaction_metadata import TransactionMetadata

    if not __debug__ or __version__ != "0.29.0":
        raise SystemExit("Use solders 0.29.0 with Python assertions enabled")

    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/tmp/draft-amm-802")
    out.mkdir(parents=True, exist_ok=True)

    source = (ROOT / "native/examples/draft_amm.crust").read_text(encoding="utf-8")
    elf = compile_draft_amm(source)
    digest = hashlib.sha256(elf).hexdigest()
    (out / "amm.so").write_bytes(elf)
    if digest != ELF_SHA256 or len(elf) != 5216:
        raise SystemExit(f"unexpected ELF {digest} ({len(elf)} bytes)")

    receipt, failures = run_replay(out / "native-replay.json", out / "native-replay.csv")
    if failures or receipt["elf_sha256"] != digest:
        raise SystemExit("native 100-swap replay failed or measured a different binary")

    data = load_inputs(out / "inputs.csv")

    vm = LiteSVM()
    pid = Pubkey.from_string("FCuEXpfr8X3b4RukatCvYejbzgVGbKxFzwvV3rkRfAXy")
    pool, payer = Pubkey.new_unique(), Keypair()
    vm.add_program(pid, elf)
    vm.airdrop(payer.pubkey(), 10**9)
    rent = vm.minimum_balance_for_rent_exemption(24)

    def encode(name, a, b):
        return hashlib.sha256(name.encode()).digest()[:8] + struct.pack("<QQ", a, b)

    def send(name, a, b, x, y):
        vm.expire_blockhash()
        ix = Instruction(pid, encode("global:" + name, a, b), [AccountMeta(pool, False, True)])
        tx = Transaction.new_signed_with_payer([ix], payer.pubkey(), [payer], vm.latest_blockhash())
        result = vm.send_transaction(tx)
        if not isinstance(result, TransactionMetadata):
            raise AssertionError((name, a, b, result))
        if vm.get_account(pool) != Account(rent, encode("account:Pool", x, y), pid):
            raise AssertionError((name, a, b, x, y))
        if any(line.startswith(("Program log:", "Program data:")) for line in result.logs()):
            raise AssertionError("unexpected program log")
        return result.compute_units_consumed()

    def start(x, y):
        vm.set_account(pool, Account(rent, bytes(24), pid))
        send("init", x, y, x, y)

    boundary = []
    pools = []
    with (out / "results.csv").open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["start_x", "start_y", "swap", "crust_112_cu", "rootbit_cu", "local_cu"])
        for y, old in ((4294967295, 106), (4294967296, 139)):
            start(5_000_000_000, y)
            cu = send("swap_x_for_y", 454805675, 357116778, 5454805675, y - 357116778)
            print(f"Y {y} local {cu} Rootbit 118")
            writer.writerow([5_000_000_000, y, 1, old, 118, cu])
            boundary.append({
                "y": y,
                "label": "2^32-1" if y == 4294967295 else "2^32",
                "x": 5_000_000_000,
                "amount": 454805675,
                "min_out": 357116778,
                "crust_112_cu": old,
                "rootbit_cu": 118,
                "crust_main_cu": cu,
            })

        rows = csv.DictReader(data.decode().splitlines())
        baseline_means = {
            500_000: 109.50, 5_000_000: 109.50, 50_000_000: 109.50, 500_000_000: 109.50,
            5_000_000_000: 130.29, 50_000_000_000: 206.81, 500_000_000_000: 209.79,
            5_000_000_000_000: 211.68,
        }
        for size, group in groupby(rows, lambda row: int(row["start_each_side"])):
            start(size, size)
            total = root = wins = ties = 0
            old_total = 0
            for row in group:
                old, ref = int(row["crust_cu"]), int(row["rootbit_cu"])
                name = {"x_to_y": "swap_x_for_y", "y_to_x": "swap_y_for_x"}[row["direction"]]
                cu = send(name, int(row["amount_in"]), int(row["min_out"]),
                          int(row["reserve_x"]), int(row["reserve_y"]))
                writer.writerow([size, size, row["swap"], old, ref, cu])
                total += cu
                root += ref
                old_total += old
                wins += cu < ref
                ties += cu == ref
            mean = total / 100
            root_mean = root / 100
            print(size, "local", mean, "Rootbit", root_mean, "W/T/L", wins, ties, 100 - wins - ties)
            pools.append({
                "size": size,
                "label": POOL_LABELS[size],
                "swaps": 100,
                "crust_112_mean": baseline_means[size],
                "rootbit_mean": round(root_mean, 2),
                "crust_main_mean": round(mean, 2),
                "wins": wins,
                "ties": ties,
                "losses": 100 - wins - ties,
            })
            if round(old_total / 100, 2) != baseline_means[size]:
                raise SystemExit(f"CSV crust_cu mean drifted at {size}")

    summary = {
        "schema": "crust/draft-amm-802/v1",
        "elf_bytes": len(elf),
        "elf_sha256": digest,
        "solders_version": __version__,
        "boundary": boundary,
        "pools": pools,
        "swaps_passed": 802,
        "all_pass": True,
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print("Passed all 802 swaps. Results in", out)


if __name__ == "__main__":
    main()
