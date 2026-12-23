#!/usr/bin/env python3
"""Could the launchpad run on Solana EdgeNet? Read-only: no key, no transaction, no deployment.

    python3 -m native.launchpad_edgenet [--out PATH]

Refuses any network whose genesis hash is not the pinned one, then compares what the two programs rely on
with what the cluster has now. EdgeNet is a short-lived test network, so a result is only good for its slot.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
from pathlib import Path

from compiler.program import SIZES, SYSTEM_SIZES, TOKEN_PROGRAM
from compiler.program_sbpf import compile_program
from crustcli.solana_ops import network_identity, rpc_call

from .launchpad_replay import SOURCE, Failed

SBPF_V3 = "5cC3foj77CWun58pC51ebHFUWavHWKarWyR5UUik7dnC"
TRANSACTION_V1 = "txv1aq4pp281K9um3tnPgkfX8UqtFT6wcVW3hNezGLL"


def run():
    identity = network_identity("edgenet")
    if not identity["verified"]:
        raise Failed(f"not EdgeNet: {identity['status']} {identity.get('reason')}")
    get = lambda key: rpc_call("edgenet", "getAccountInfo", [key, {"encoding": "base64"}])
    slot = get("1" * 32)["context"]["slot"]
    raw = lambda key: base64.b64decode(((get(key) or {}).get("value") or {"data": [""]})["data"][0])
    active = lambda key: raw(key)[:1] == b"\1"
    build = compile_program(SOURCE.read_text(encoding="utf-8"))
    rent = {t.name: (t.reserve, rpc_call("edgenet", "getMinimumBalanceForRentExemption", [t.size]))
            for t in build.program.accounts.values() if not t.owner}
    checks = {
        "sBPF v3 programs can be deployed and run": active(SBPF_V3),
        "the SPL Token program has the size the compiler relies on": len(raw(TOKEN_PROGRAM)) == SIZES["token_program"],
        "the system program has a size the compiler knows": len(raw("1" * 32)) in SYSTEM_SIZES,
        "the reserve the program keeps covers the cluster's rent": all(keeps >= needs for keeps, needs in rent.values()),
    }
    return {"schema": "crust/launchpad-edgenet-preflight/v1", "network": "solana-edgenet", "read_only": True, "deployed": False,
            "genesis": identity["observed_genesis"], "slot": slot, "version": rpc_call("edgenet", "getVersion")["solana-core"],
            "elf_sha256": hashlib.sha256(build.elf).hexdigest(), "ready": all(checks.values()), "checks": checks,
            "transaction_v1_active": active(TRANSACTION_V1),
            "rent": {n: {"program_keeps": k, "cluster_needs": c} for n, (k, c) in rent.items()}}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out")
    args = ap.parse_args()
    text = json.dumps(run(), indent=2) + "\n"
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text, end="")


if __name__ == "__main__":
    main()
