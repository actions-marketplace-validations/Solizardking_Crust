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

from crust_sdk import LocalVm, build as compile_build, prove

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


def prove_once():
    """Compile and prove the fixed fixture. This is the Z3 path."""
    return prove(SOURCE)


def replay_vm(build, proof_status, rules_proved):
    """Replay the fixed fixture on a compiled build. Does not invoke the prover."""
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
                      "data_sha256": digest(vm.data(account)),
                      "compute_units": result.units})
        saved = expected_saved
    return {"schema": "crust-client/local-replay/v1",
            "scope": "fixed synthetic accounting fixture",
            "source_sha256": digest(SOURCE.read_bytes()),
            "elf_sha256": build.sha256, "elf_bytes": len(build.elf),
            "proof_status": proof_status,
            "rules_proved": rules_proved,
            "steps": steps, "reference_agreement": len(steps),
            "final_account": {"cap": CAP, "saved": saved},
            "limitations": ["local LiteSVM only", "signature verification disabled in SDK test VM",
                            "not a ledger replay, consensus implementation, network client or validator",
                            "no real funds, wallet, RPC, network connection or mainnet deployment"]}


def replay():
    proved = prove_once()
    observed = replay_vm(proved, proved.receipt["status"],
                         sum(r["status"] == "proved" for r in proved.receipt["rules"]))
    for step in observed["steps"]:
        step.pop("compute_units")
    return observed


def replay_pinned(receipt_path=None):
    """Compile, check the ELF against the receipt pin, then replay without Z3.

    This measures verification and VM replay separately from prover startup.
    ``check`` still calls ``replay()``, which proves again.
    """
    receipt_path = Path(receipt_path) if receipt_path else Path(__file__).with_name("receipt.json")
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    compiled = compile_build(SOURCE)
    if compiled.sha256 != receipt["elf_sha256"] or len(compiled.elf) != receipt["elf_bytes"]:
        raise RuntimeError("compiled ELF does not match the pinned receipt")
    observed = replay_vm(compiled, receipt["proof_status"], receipt["rules_proved"])
    for step in observed["steps"]:
        step.pop("compute_units")
    if observed["elf_sha256"] != receipt["elf_sha256"]:
        raise RuntimeError("pinned replay produced a different ELF digest")
    return observed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["replay", "check", "replay-pinned"])
    parser.add_argument("--receipt", type=Path, default=Path(__file__).with_name("receipt.json"))
    args = parser.parse_args()
    if args.command == "replay-pinned":
        observed = replay_pinned(args.receipt)
        print(json.dumps(observed, indent=2, sort_keys=True))
        return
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
