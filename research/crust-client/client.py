#!/usr/bin/env python3
"""Crust Solana research client: offline, fixed synthetic program replay."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "sdk/python")]

from crust_sdk import LocalVm, prove

SOURCE = ROOT / "examples/programs/piggy_bank.crust"
CAP = 100
U64_MAX = (1 << 64) - 1
# P0 deliberately exercises an accounting-only program, no real balances.
AMOUNTS = (60, 50, 40, 0, 1, U64_MAX)


def digest(value):
    return hashlib.sha256(value).hexdigest()


def model_step(saved, amount, cap):
    """Independent integer reference for the fixed fixture."""
    total = saved + amount
    return (True, total) if total <= cap and total <= U64_MAX else (False, saved)


def replay():
    build = prove(SOURCE)
    vm = LocalVm(build)
    app = vm.app
    payer = vm.wallet("client-payer")
    account = vm.address("client-piggy")
    created = vm.send(app.create("Piggy", account, payer),
                      app.instruction("open", {"piggy": account}, {"cap": CAP}))
    if not created.ok or vm.read("Piggy", account) != {"cap": CAP, "saved": 0}:
        raise RuntimeError("local initialization disagrees")
    saved, steps = 0, []
    for amount in AMOUNTS:
        previous = vm.data(account)
        expected_ok, expected_saved = model_step(saved, amount, CAP)
        result = vm.send(app.instruction("save", {"piggy": account}, {"amount": amount}))
        observed = vm.read("Piggy", account)
        if observed != {"cap": CAP, "saved": expected_saved} or result.ok != expected_ok:
            raise RuntimeError("local replay disagrees with reference")
        if not result.ok and previous != vm.data(account):
            raise RuntimeError("rejected local transition changed data")
        steps.append({"amount": str(amount), "accepted": result.ok,
                      "before": saved, "after": observed["saved"],
                      "data_sha256": digest(vm.data(account))})
        saved = expected_saved
    return {"schema": "crust-client/local-replay/v1",
            "scope": "fixed synthetic accounting fixture",
            "source_sha256": digest(SOURCE.read_bytes()),
            "elf_sha256": build.sha256, "elf_bytes": len(build.elf),
            "proof_status": build.receipt["status"],
            "rules_proved": sum(r["status"] == "proved" for r in build.receipt["rules"]),
            "steps": steps, "reference_agreement": len(steps),
            "final_account": {"cap": CAP, "saved": saved},
            "limitations": ["local LiteSVM only", "signature verification disabled in SDK test VM",
                            "not a ledger replay, consensus implementation, network client or validator",
                            "no real funds, wallet, RPC, network connection or mainnet deployment"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["replay", "check"])
    parser.add_argument("--receipt", type=Path, default=Path(__file__).with_name("receipt.json"))
    args = parser.parse_args()
    observed = replay()
    if args.command == "replay":
        print(json.dumps(observed, indent=2, sort_keys=True))
    else:
        expected = json.loads(args.receipt.read_text(encoding="utf-8"))
        if observed != expected:
            parser.exit(1, "receipt differs from a fresh local replay\n")
        print("PASS: the fixed local replay matches the receipt")


if __name__ == "__main__":
    main()
