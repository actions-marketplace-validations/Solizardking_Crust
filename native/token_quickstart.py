"""Build native CTC1 and replay one transfer and one stale-nonce failure locally."""
import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import struct

from compiler.sbpf_token import compile_token
from crust_token import Cell, CLASSICAL

ROOT = Path(__file__).resolve().parents[1]


def demo(*, external_instruction=None):
    from solders import __version__
    from solders.account import Account
    from solders.instruction import AccountMeta, Instruction
    from solders.keypair import Keypair
    from solders.litesvm import LiteSVM
    from solders.pubkey import Pubkey
    from solders.transaction import Transaction
    from solders.transaction_metadata import TransactionMetadata

    if __version__ != "0.29.0":
        raise RuntimeError("Install native/requirements-replay.txt")
    elf = compile_token((ROOT / "stdlib/token.crust").read_text(encoding="utf-8"))
    vm = LiteSVM()
    pid = Pubkey.from_bytes(bytes([41]) * 32)
    keys = [Keypair.from_seed(bytes([i]) * 32) for i in (1, 2, 3)]
    src, dst, payer = keys
    vm.add_program(pid, elf)
    if not isinstance(vm.airdrop(payer.pubkey(), 1_000_000_000), TransactionMetadata):
        raise RuntimeError("Fixture funding failed")
    lamports = vm.minimum_balance_for_rent_exemption(96) + 1
    a = Cell(bytes([77]) * 32, bytes(src.pubkey()), 100, 0, 1, CLASSICAL)
    b = Cell(a.mint, bytes(dst.pubkey()), 50, 0, 1, CLASSICAL)
    for signer, cell in ((src, a), (dst, b)):
        vm.set_account(signer.pubkey(), Account(lamports, cell.encode(), pid))

    def get():
        return tuple(vm.get_account(k.pubkey()) for k in (src, dst))

    def summarize(accounts):
        left, right = [Cell.decode(k.data) for k in accounts]
        return dict(source_balance=left.balance, destination_balance=right.balance,
                    source_nonce=left.nonce)

    def send():
        vm.expire_blockhash()
        if external_instruction is None:
            raw = struct.pack("<QQQ", 30, 0, 1)
            metas = [AccountMeta(src.pubkey(), True, True), AccountMeta(dst.pubkey(), False, True)]
        else:
            wire = external_instruction(str(pid), str(src.pubkey()), str(dst.pubkey()), before[0].data)
            if wire["programId"] != str(pid):
                raise RuntimeError("Client changed the program ID")
            raw = bytes.fromhex(wire["data"])
            metas = [AccountMeta(Pubkey.from_string(k["pubkey"]), k["isSigner"], k["isWritable"])
                     for k in wire["keys"]]
        ix = Instruction(pid, raw, metas)
        tx = Transaction.new_signed_with_payer(
            [ix], payer.pubkey(), [payer, src], vm.latest_blockhash())
        return vm.send_transaction(tx)

    before = get()
    success = send()
    after = get()
    expected = (Account(lamports, replace(a, balance=70, nonce=1).encode(), pid),
                Account(lamports, replace(b, balance=80).encode(), pid))
    if not isinstance(success, TransactionMetadata) or after != expected:
        raise RuntimeError("Transfer did not match the complete expected account state")
    replay = send()  # new blockhash, same transfer nonce: tests the program, not signature dedupe
    if isinstance(replay, TransactionMetadata) or "Custom(1)" not in str(replay.err()) or get() != after:
        raise RuntimeError("Stale nonce was not rejected atomically")

    return elf, {
        "schema": "crust/ctc1-quickstart/v1",
        "scope": "local native CTC1 transfer and stale nonce replay; no RPC",
        "runtime": "LiteSVM/Solders " + __version__,
        "elf_bytes": len(elf), "elf_sha256": hashlib.sha256(elf).hexdigest(),
        "transfer": {"before": summarize(before), "after": summarize(after),
                     "accepted": True, "cu": success.compute_units_consumed()},
        "stale_nonce": {"accepted": False, "accounts_unchanged": True,
                        "cu": replay.meta().compute_units_consumed()},
        "proof_scope": "runtime replay only; separate scoped transfer theorem in PR #55",
        "deployed": False, "native_pq": False,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out-dir", required=True, type=Path, help="new directory, refuses overwrites")
    args = p.parse_args()
    elf, receipt = demo()
    args.out_dir.mkdir()
    (args.out_dir / "transfer.so").write_bytes(elf)
    data = json.dumps(receipt, indent=2) + "\n"
    (args.out_dir / "receipt.json").write_text(data, encoding="utf-8")
    print(data, end="")


if __name__ == "__main__":
    main()
