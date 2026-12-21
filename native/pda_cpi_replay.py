"""Offline LiteSVM verification of the narrow PDA signer CPI probe."""
import argparse
import hashlib
import json
from pathlib import Path

from compiler.sbpf_pda_cpi import CALLEE, compile_pda_cpi, compile_probe_callee


def run(image, seed):
    from solders import __version__
    from solders.account import Account
    from solders.instruction import AccountMeta, Instruction
    from solders.keypair import Keypair
    from solders.litesvm import LiteSVM
    from solders.pubkey import Pubkey
    from solders.transaction import Transaction
    from solders.transaction_metadata import TransactionMetadata

    if __version__ != "0.29.0":
        raise SystemExit("Expected Solders 0.29.0")
    vm = LiteSVM()
    payer = Keypair.from_seed(bytes(range(32)))
    assert isinstance(vm.airdrop(payer.pubkey(), 1_000_000_000), TransactionMetadata)
    program = Pubkey.from_bytes(b"P" * 32)
    callee = Pubkey.from_bytes(CALLEE)
    other = Pubkey.from_bytes(b"O" * 32)
    vm.add_program(program, image)
    for key in (callee, other):
        vm.add_program(key, compile_probe_callee())
    pda, bump = Pubkey.find_program_address([seed], program)
    wrong, _ = Pubkey.find_program_address([b"wrong"], program)
    data_pda, _ = Pubkey.find_program_address([b"nonempty"], program)
    for key, data in ((pda, b""), (wrong,b""), (data_pda,b"x")):
        vm.set_account(key, Account(2_000_000, data, Pubkey.default()))
    def meta(key, writable=False):
        return AccountMeta(key, False, writable)
    def play(program_id, accounts, data=b""):
        vm.expire_blockhash()
        tx = Transaction.new_signed_with_payer([Instruction(program_id, data, accounts)],
                                              payer.pubkey(), [payer], vm.latest_blockhash())
        return vm.send_transaction(tx)
    cases = [
        ("canonical_pda", program, [meta(pda),meta(callee)], b"", True),
        ("wrong_pda", program, [meta(wrong),meta(callee)], b"", False),
        ("wrong_callee", program, [meta(pda),meta(other)], b"", False),
        ("writable_pda", program, [meta(pda,True),meta(callee)], b"", False),
        ("nonempty_pda", program, [meta(data_pda),meta(callee)], b"", False),
        ("bad_data", program, [meta(pda),meta(callee)], b"x", False),
        ("missing_account", program, [meta(pda)], b"", False),
        ("extra_account", program, [meta(pda),meta(callee),meta(other)], b"", False),
        ("duplicate_accounts", program, [meta(pda),meta(pda)], b"", False),
        ("unsigned_direct_call", callee, [meta(pda)], b"", False),
    ]
    out=[]
    for label, program_id, accounts, data, should_pass in cases:
        before = [vm.get_account(key) for key in (pda, wrong, data_pda)]
        result = play(program_id, accounts, data)
        ok = isinstance(result, TransactionMetadata)
        meta_result = result if ok else result.meta()
        logs = meta_result.logs()
        if ok != should_pass:
            raise AssertionError(f"{label}: {result}")
        if not ok and "Custom(1)" not in str(result.err()):
            raise AssertionError(f"{label} wrong rejection: {result}")
        if [vm.get_account(key) for key in (pda, wrong, data_pda)] != before:
            raise AssertionError(f"{label} changed account state")
        if should_pass and not any(f"Program {callee} invoke [2]" in line for line in logs):
            raise AssertionError("nested invocation missing")
        if not should_pass and any("invoke [2]" in line for line in logs):
            raise AssertionError(f"{label} reached nested invocation")
        out.append({"case":label,"accepted":ok,"compute_units":meta_result.compute_units_consumed(),
                    "logs":logs})
    return {"scope":"local LiteSVM; no RPC, broadcast, or compiler proof",
            "solders":__version__, "elf_bytes":len(image), "elf_sha256":hashlib.sha256(image).hexdigest(),
            "callee_sha256":hashlib.sha256(compile_probe_callee()).hexdigest(), "bump":bump,
            "cases":out}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("elf", type=Path)
    p.add_argument("--seed", default="crust-cpi")
    a = p.parse_args()
    if not 1 <= len(a.seed.encode()) <= 32 or not a.seed.isascii() or not a.seed.replace("-", "").isalnum():
        p.error("replay supports 1–32 ASCII alphanumeric/hyphen bytes")
    image = a.elf.read_bytes()
    source = f'fn pda_seed() -> str {{ "{a.seed}" }}'
    if image != compile_pda_cpi(source):
        p.error("ELF does not match rebuilt probe")
    print(json.dumps(run(image, a.seed.encode()), indent=2))


if __name__ == "__main__":
    main()
