"""Replay the Schedule B fee kernel in LiteSVM against the integer oracle."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from compiler.sbpf_schedule_b import compile_schedule_b
import native.schedule_b_reference as ref

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "examples/schedule_b.crust"
PROGRAM_ID = "11111111111111111111111111111111"

CASES = (
    0, 1, 49, 50, 99, 100, 149, 150, 199, 200, 999, 1000,  # pragma: allowlist secret
    10_000, 10_001, 1_000_000, 2**32 - 1, 2**32, 2**63, (1 << 64) - 1,
)


def _custom_code(failed):
    try:
        err = failed.err()
    except TypeError:
        err = failed.err
    match = re.search(r"Custom\((\d+)\)", str(err))
    return int(match.group(1)) if match else None


def _units(meta):
    units = meta.compute_units_consumed
    return units() if callable(units) else units


def compile_image(source: str | None = None) -> bytes:
    text = SOURCE.read_text(encoding="utf-8") if source is None else source
    return compile_schedule_b(text)


def run_replay(image: bytes | None = None) -> tuple[dict, list[str]]:
    from solders.account import Account
    from solders.instruction import AccountMeta, Instruction
    from solders.keypair import Keypair
    from solders.litesvm import LiteSVM
    from solders.pubkey import Pubkey
    from solders.transaction import Transaction
    from solders.transaction_metadata import TransactionMetadata
    from solders import __version__

    elf = compile_image() if image is None else image
    sha = hashlib.sha256(elf).hexdigest()
    vm = LiteSVM()
    payer = Keypair.from_seed(bytes(range(32)))
    vm.airdrop(payer.pubkey(), 10**12)
    pid = Pubkey.from_string(PROGRAM_ID)
    key = Pubkey.from_bytes(bytes([9]) * 32)
    vm.add_program(pid, elf)

    def set_quote(data: bytes):
        vm.set_account(key, Account(10_000_000, data, pid))

    def send(ix_bytes: bytes):
        vm.expire_blockhash()
        ix = Instruction(pid, ix_bytes, [AccountMeta(key, False, True)])
        result = vm.send_transaction(
            Transaction.new_signed_with_payer([ix], payer.pubkey(), [payer], vm.latest_blockhash()))
        data = bytes(vm.get_account(key).data)
        if isinstance(result, TransactionMetadata):
            return True, None, data, _units(result)
        meta = result.meta() if callable(result.meta) else result.meta
        return False, _custom_code(result), data, _units(meta)

    blank = bytes(ref.ACCOUNT_LEN)
    rows = []
    failures = []
    accepted_cu = []
    rejected_cu = []

    for gross in CASES:
        set_quote(blank)
        start = bytes(vm.get_account(key).data)
        ok, code, data, cu = send(ref.pack_ix(gross))
        want = ref.process(blank, ref.pack_ix(gross))
        passed = ok and data == want
        total, creator, protocol = ref.fees(gross)
        rows.append({
            "gross": gross, "ok": ok, "custom": code, "cu": cu,
            "total": total, "creator": creator, "protocol": protocol,
            "pass": passed,
        })
        if ok:
            accepted_cu.append(cu)
        else:
            rejected_cu.append(cu)
        if not passed:
            failures.append(f"gross {gross}: ok={ok} code={code} data={data.hex()} want={want.hex()}")

    # Unknown discriminator must reject and leave the account unchanged.
    set_quote(blank)
    start = bytes(vm.get_account(key).data)
    ok, code, data, cu = send(ref.pack_ix(1000, tag=0))  # pragma: allowlist secret
    rejected_cu.append(cu)
    unknown_pass = (not ok) and code == ref.ERR_UNKNOWN and data == start
    if not unknown_pass:
        failures.append(f"unknown discriminator: ok={ok} code={code}")

    def stats(xs):
        if not xs:
            return {}
        ordered = sorted(xs)
        n = len(ordered)
        return {
            "count": n,
            "mean": round(sum(ordered) / n, 4),
            "min": ordered[0],
            "p95": ordered[min(n - 1, int(round(0.95 * (n - 1))))],
            "max": ordered[-1],
        }

    receipt = {
        "schema": "crust/schedule-b-replay/v1",
        "scope": "local LiteSVM replay of the Curve v2 Schedule B fee kernel; synthetic fixtures; no deploy",
        "solders_version": __version__,
        "elf_bytes": len(elf),
        "elf_sha256": sha,
        "formula": {
            "total": "floor(G * 100 / 10000)",  # pragma: allowlist secret
            "creator": "floor(G * 50 / 10000)",  # pragma: allowlist secret
            "protocol": "total - creator",
        },
        "discriminators": ref.name_tags(),
        "cases": rows,
        "unknown_discriminator_rejected": unknown_pass,
        "accepted_cu": stats(accepted_cu),
        "rejected_cu": stats(rejected_cu),
        "all_pass": not failures,
    }
    return receipt, failures


def main():
    receipt, failures = run_replay()
    print(json.dumps(receipt, indent=2))
    for item in failures:
        print("FAIL:", item)
    raise SystemExit(1 if failures else 0)


if __name__ == "__main__":
    main()
