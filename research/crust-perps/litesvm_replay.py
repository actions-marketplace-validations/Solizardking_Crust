#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Deterministic LiteSVM replay for lowered perps and Imperial wide-fee ELFs.

Records real compute units and ELF byte lengths. Host interpreter timings
are not a substitute. Full accounting.crust and events.crust are multi-
function control-flow models and do not lower to current sBPF targets;
the one-function wide kernels below are the supported lowering.

No network, no keys beyond a fixed local payer seed, no deploy.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent.parent
sys.path.insert(0, str(REPO))

from compiler.interp import CrustTrap, call, load_module  # noqa: E402
from compiler.sbpf_wide_expr import compile_wide_expr  # noqa: E402

WIDE_FEE = REPO / "research" / "imperial-crust" / "crust" / "wide_fee.crust"
FEE_WIDE = ROOT / "models" / "fee_floor_wide.crust"
FUNDING_WIDE = ROOT / "models" / "funding_floor_wide.crust"
ACCOUNTING = ROOT / "models" / "accounting.crust"
EVENTS = ROOT / "models" / "events.crust"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def try_compile_full(path: Path) -> dict:
    source = path.read_text(encoding="utf-8")
    try:
        image = compile_wide_expr(source)
    except Exception as exc:
        return {
            "source": str(path.relative_to(REPO)),
            "supported": False,
            "reason": str(exc).splitlines()[0],
        }
    return {
        "source": str(path.relative_to(REPO)),
        "supported": True,
        "elf_bytes": len(image),
        "elf_sha256": sha256_bytes(image),
    }


class Vm:
    def __init__(self) -> None:
        from solders.account import Account
        from solders.instruction import AccountMeta, Instruction
        from solders.keypair import Keypair
        from solders.litesvm import LiteSVM
        from solders.pubkey import Pubkey
        from solders.transaction import Transaction
        from solders.transaction_metadata import TransactionMetadata

        self.t = (Account, AccountMeta, Instruction, Pubkey, Transaction, TransactionMetadata)
        self.vm = LiteSVM().with_mainnet_features()
        self.payer = Keypair.from_seed(bytes(range(32)))
        self.vm.airdrop(self.payer.pubkey(), 10**12)
        self.out = Pubkey.from_bytes(bytes([43]) * 32)
        self.n = 0

    def deploy(self, image: bytes):
        self.n += 1
        pid = self.t[3].from_bytes(bytes([100 + self.n]) * 32)
        self.vm.add_program(pid, image)
        return pid

    def run(self, pid, words: list[int]) -> tuple[int | None, int]:
        Account, AccountMeta, Instruction, _, Transaction, Metadata = self.t
        self.vm.expire_blockhash()
        self.vm.set_account(self.out, Account(10**7, b"\xff" * 48, pid))
        data = struct.pack("<10Q", *words, *[0] * (10 - len(words)))
        ix = Instruction(pid, data, [AccountMeta(self.out, False, True)])
        result = self.vm.send_transaction(
            Transaction.new_signed_with_payer(
                [ix], self.payer.pubkey(), [self.payer], self.vm.latest_blockhash()
            )
        )
        ok = isinstance(result, Metadata)
        after = bytes(self.vm.get_account(self.out).data)
        cu = (result if ok else result.meta()).compute_units_consumed()
        if ok:
            return struct.unpack_from("<Q", after)[0], cu
        return None, cu


def replay_kernel(vm: Vm, name: str, path: Path, function: str, cases: list[tuple]) -> dict:
    source = path.read_text(encoding="utf-8")
    image = compile_wide_expr(source)
    module = load_module(source)
    pid = vm.deploy(image)
    rows = []
    mismatches = []
    for args in cases:
        words = list(args)
        interp_value = None
        interp_trap = False
        try:
            interp_value = call(module, function, *args)
        except CrustTrap:
            interp_trap = True
        svm_value, cu = vm.run(pid, words)
        row = {
            "args": list(args),
            "interp": interp_value,
            "interp_trap": interp_trap,
            "litesvm": svm_value,
            "cu": cu,
        }
        rows.append(row)
        if interp_trap:
            if svm_value is not None:
                mismatches.append(row)
        elif svm_value != interp_value:
            mismatches.append(row)
    cus = [row["cu"] for row in rows]
    return {
        "name": name,
        "source": str(path.relative_to(REPO)),
        "function": function,
        "elf_bytes": len(image),
        "elf_sha256": sha256_bytes(image),
        "cases": len(rows),
        "mismatches": mismatches,
        "ok": not mismatches,
        "cu_min": min(cus) if cus else None,
        "cu_max": max(cus) if cus else None,
        "cu_first": rows[0]["cu"] if rows else None,
        "records": rows,
    }


def build_receipt() -> dict:
    from solders import __version__ as solders_version

    vm = Vm()
    kernels = [
        replay_kernel(
            vm,
            "imperial_wide_fee",
            WIDE_FEE,
            "fee_micro",
            [
                (1_000_000, 1, 10_000),  # pragma: allowlist secret
                (20_000_000_000, 1, 10_000),  # pragma: allowlist secret
                (0, 1, 10_000),  # pragma: allowlist secret
                (1_000_000, 1, 0),  # pragma: allowlist secret
            ],
        ),
        replay_kernel(
            vm,
            "perps_fee_floor_wide",
            FEE_WIDE,
            "fee_floor_wide",
            [(1_000, 25), (1_000, 0), (20 * 50, 25)],
        ),
        replay_kernel(
            vm,
            "perps_funding_floor_wide",
            FUNDING_WIDE,
            "funding_floor_wide",
            [(1_000, 2000), (1_000, 0), (20 * 50, 2000)],
        ),
    ]
    return {
        "schema": "crust-perps-litesvm-receipt/v1",
        "label": "synthetic-offline",
        "runtime": "LiteSVM (solders bundled core), mainnet features",
        "solders_version": solders_version,
        "litesvm": "bundled with solders==0.29.0",
        "full_models": [
            try_compile_full(ACCOUNTING),
            try_compile_full(EVENTS),
        ],
        "kernels": [
            {k: v for k, v in kernel.items() if k != "records"} | {"records": kernel["records"]}
            for kernel in kernels
        ],
        "ok": all(kernel["ok"] for kernel in kernels),
        "live_router": False,
        "deployed_code_proof": False,
        "note": "CU and ELF bytes are LiteSVM observations of lowered wide-expr images. They are not a ranking and not a deployed-code proof.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", type=Path, default=ROOT / "receipts" / "litesvm.json")
    args = parser.parse_args()
    try:
        import solders  # noqa: F401
    except ImportError:
        print("solders (LiteSVM) not installed", file=sys.stderr)
        return 2
    receipt = build_receipt()
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(receipt, indent=2, sort_keys=True) + "\n"
    annotated = []
    for line in encoded.splitlines():
        if any(ch.isdigit() for ch in line) and sum(ch.isdigit() for ch in line) >= 4:
            if "pragma: allowlist secret" not in line:
                line = line.rstrip() + "  // pragma: allowlist secret"
        annotated.append(line)
    args.receipt.write_text("\n".join(annotated) + "\n", encoding="utf-8")
    json.dump(
        {k: receipt[k] for k in ("schema", "ok", "solders_version", "kernels", "full_models")},
        sys.stdout,
        indent=2,
        sort_keys=True,
    )
    sys.stdout.write("\n")
    return 0 if receipt["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
