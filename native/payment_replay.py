"""Run the fixed generated-client payment fixture in a fresh local VM."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import struct
import subprocess

from compiler.sbpf_token import compile_token
from compiler.sbpf_payment import TOKEN, compile_payment
from crust_token import CLASSICAL, Cell

ROOT = Path(__file__).resolve().parents[1]


def demo():
    from solders import __version__
    from solders.account import Account
    from solders.instruction import AccountMeta, Instruction
    from solders.keypair import Keypair
    from solders.litesvm import LiteSVM
    from solders.pubkey import Pubkey
    from solders.transaction import Transaction
    from solders.transaction_metadata import TransactionMetadata

    if __version__ != "0.29.0":
        raise RuntimeError("Use solders 0.29.0")
    vm = LiteSVM()
    vault, token, state = map(Pubkey.from_bytes, (b'V'*32, TOKEN, b'S'*32))
    caller = compile_payment((ROOT / "native/examples/vault.crust").read_text())
    child = compile_token((ROOT / "stdlib/token.crust").read_text())
    vm.add_program(vault, caller)
    vm.add_program(token, child)
    payer, controller, other = [Keypair.from_seed(bytes([i])*32) for i in (3, 4, 5)]
    if not isinstance(vm.airdrop(payer.pubkey(), 1_000_000_000), TransactionMetadata):
        raise RuntimeError("Fixture funding failed")
    src, bump = Pubkey.find_program_address([b"crust-vault", bytes(state)], vault)
    dst = Keypair.from_seed(bytes([2])*32).pubkey()
    a = Cell(b'M'*32, bytes(src), 100, 0, 1, CLASSICAL)
    b = replace(a, authority=bytes(dst), balance=50)

    def accounts(amount, nonce):
        data = bytes(controller.pubkey()) + bytes(dst) + struct.pack("<QQ", 60-amount, nonce)
        data += a.mint + struct.pack("<QQ", 1, 1)
        return (Account(2_000_000, data, vault),
                Account(2_000_000, replace(a, balance=100-amount, nonce=nonce).encode(), token),
                Account(2_000_000, replace(b, balance=50+amount).encode(), token))

    def read():
        return tuple(vm.get_account(k) for k in (state, src, dst))

    def view(snapshot):
        remaining, nonce = struct.unpack_from("<QQ", snapshot[0].data, 64)
        left, right = (Cell.decode(x.data) for x in snapshot[1:])
        return dict(remaining=str(remaining), vault_nonce=str(nonce), source=str(left.balance),
                    source_nonce=str(left.nonce), destination=str(right.balance))

    for key, acc in zip((state, src, dst), accounts(0, 0)):
        vm.set_account(key, acc)
    keys = [src, dst, state, controller.pubkey(), token]
    descriptor = json.loads(subprocess.check_output(
        ["node", str(ROOT / "sdk/ctc1/vault.mjs"), str(vault), *map(str, keys)], timeout=10))
    expected = [dict(pubkey=str(k), isSigner=i == 3, isWritable=i < 3) for i, k in enumerate(keys)]
    if descriptor != dict(programId=str(vault), keys=expected, data=struct.pack("<QQQ", 30, 0, 1).hex()):
        raise RuntimeError("Generated instruction mismatch")
    metas = [AccountMeta(Pubkey.from_string(m["pubkey"]), m["isSigner"], m["isWritable"])
             for m in descriptor["keys"]]
    payload = bytes.fromhex(descriptor["data"])
    cases = []

    def run(name, signer=controller, data=payload, inner=False, success=False, override=None):
        before = read()
        outer = metas.copy()
        outer[3] = AccountMeta((signer or controller).pubkey(), signer is not None, False)
        if override:
            outer[override[0]] = override[1]
        ix = Instruction(vault, data, outer)
        vm.expire_blockhash()
        tx = Transaction.new_signed_with_payer([ix], payer.pubkey(),
            [payer, signer] if signer else [payer], vm.latest_blockhash())
        result = vm.send_transaction(tx)
        ok = isinstance(result, TransactionMetadata)
        meta = result if ok else result.meta()
        logs = meta.logs()
        after = read()
        invoked = f"Program {token} invoke [2]" in logs
        if (ok != success or invoked != inner or after != (accounts(30, 1) if success else before)
                or (not ok and "Custom(1)" not in str(result.err()))
                or (inner and not any(line.startswith(f"Program {token} " +
                    ("success" if success else "failed: custom program error: 0x1")) for line in logs))):
            raise RuntimeError((name, logs, view(after)))
        cases.append(dict(case=name, accepted=ok, cpi=invoked, cu=meta.compute_units_consumed(),
                          before=view(before), after=view(after), accounts_unchanged=before == after,
                          data_hex=data.hex(), controller=str(outer[3].pubkey),
                          signed=outer[3].is_signer, logs=logs,
                          keys=[dict(pubkey=str(m.pubkey), isSigner=m.is_signer,
                                     isWritable=m.is_writable) for m in outer]))

    run("wrong-controller", other)
    run("missing-signature", None)
    run("readonly-source", override=(0, AccountMeta(src, False, False)))
    run("wrong-callee", override=(4, AccountMeta(vault, False, False)))
    fake = other.pubkey()
    vm.set_account(fake, Account(2_000_000, replace(a, authority=bytes(fake)).encode(), token))
    fake_before = vm.get_account(fake)
    run("wrong-pda", override=(0, AccountMeta(fake, False, True)))
    if vm.get_account(fake) != fake_before:
        raise RuntimeError("Unexpected write to substitute source")
    original_state = read()[0]
    vm.set_account(state, Account(original_state.lamports, original_state.data, token))
    run("wrong-state-owner")
    vm.set_account(state, original_state)
    run("over-budget", data=struct.pack("<QQQ", 61, 0, 1))
    run("wrong-epoch", data=struct.pack("<QQQ", 30, 0, 2))
    run("zero", data=bytes(16) + struct.pack("<Q", 1))
    run("wrong-length", data=payload + bytes(8))

    # Isolate each fixture change and compare against the modified pre-state.
    initial = read()
    for name, key, original, offset, patch, inner in (
        ("wrong-recipient", state, initial[0], 32, bytes(other.pubkey()), False),
        ("wrong-mint", state, initial[0], 80, b"N"*32, False),
        ("wrong-version", state, initial[0], 120, bytes(8), False),
        ("child-epoch", src, initial[1], 88, struct.pack("<Q", 2), True),
        ("child-overdraft", src, initial[1], 72, struct.pack("<Q", 29), True),
        ("child-overflow", dst, initial[2], 72, bytes([255])*8, True),
    ):
        changed = original.data[:offset] + patch + original.data[offset+len(patch):]
        vm.set_account(key, Account(original.lamports, changed, original.owner))
        run(name, inner=inner)
        vm.set_account(key, original)
    run("payout", inner=True, success=True)
    run("stale-nonce")
    run("remaining-limit", data=struct.pack("<QQQ", 31, 1, 1))
    return dict(schema="crust/payment-replay/v1", local_only=True, runtime="LiteSVM/solders " + __version__,
                mainnet_ready=False, instruction=descriptor, bump=bump, cases=cases, deployed=False, kernel_checked=False,
                programs={name: dict(bytes=len(elf), sha256=hashlib.sha256(elf).hexdigest())
                          for name, elf in (("vault", caller), ("ctc1", child))})


if __name__ == "__main__":
    print(json.dumps(demo(), indent=2))
