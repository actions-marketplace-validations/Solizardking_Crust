"""Offline replay of the candidate ELF. Token cells are injected, never provisioned."""
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from solders import __version__
from solders.account import Account
from solders.instruction import AccountMeta, Instruction
from solders.keypair import Keypair
from solders.litesvm import LiteSVM
from solders.pubkey import Pubkey
from solders.transaction import Transaction
from solders.transaction_metadata import TransactionMetadata

from compiler.sbpf_token import compile_token
from crust_token import Cell, CLASSICAL
from native.build_vault_candidate import PIN
from native.vault_replay import require

ROOT = Path(__file__).resolve().parents[1]


def replay(pinned=False):
    require(__version__ == "0.29.0", "Use pinned Solders")
    # Public deterministic fixtures; never fund or deploy these addresses.
    def fixture(role):
        return Keypair.from_seed(hashlib.sha256(("vault-candidate:" + role).encode()).digest())

    ctrl, ctr, payer, other = (fixture(role) for role in ("controller", "counter", "payer", "other"))
    pid, tpid, dest = (fixture(role).pubkey() for role in ("vault", "token", "destination"))
    source, bump = Pubkey.find_program_address([b"ctc1-vault"], pid)
    with tempfile.TemporaryDirectory() as tmp:
        elf = Path(tmp) / "vault.so"
        raw = subprocess.check_output([sys.executable, "-m", "native.build_vault_candidate",
            "--controller", str(ctrl.pubkey()), "--token-program", str(tpid),
            "--counter", str(ctr.pubkey()), "--out", str(elf),
            *(["--program-id", str(pid)] if pinned else [])], cwd=ROOT)
        build = json.loads(raw)
        vault = elf.read_bytes()
    token = compile_token((ROOT / "stdlib/token.crust").read_text())
    require(hashlib.sha256(token).hexdigest() == PIN, "CTC1 ELF drift")
    vm = LiteSVM()
    vm.add_program(pid, vault)
    vm.add_program(tpid, token)
    require(isinstance(vm.airdrop(payer.pubkey(), 1_000_000_000), TransactionMetadata), "airdrop")
    for key, data, owner in (
        (ctr.pubkey(), bytes(8), pid),
        (source, Cell(b"m"*32, bytes(source), 100, 0, 1, CLASSICAL).encode(), tpid),
        (dest, Cell(b"m"*32, bytes(dest), 50, 0, 1, CLASSICAL).encode(), tpid),
    ):
        vm.set_account(key, Account(vm.minimum_balance_for_rent_exemption(len(data)), data, owner))

    def accounts():
        return tuple(vm.get_account(k) for k in (ctr.pubkey(), source, dest))

    def state(values):
        counter, source_cell, recipient_cell = (x.data for x in values)
        s, d = Cell.decode(source_cell), Cell.decode(recipient_cell)
        return dict(counter=int.from_bytes(counter, "little"), source=s.balance,
                    recipient=d.balance, nonce=s.nonce)

    cases = []
    def run(name, ins, signers, expect_success, expect_cpi=False, outcome=None):
        before = accounts()
        vm.expire_blockhash()
        tx = Transaction.new_signed_with_payer([ins], payer.pubkey(), [payer, *signers],
                                               vm.latest_blockhash())
        result = vm.send_transaction(tx)
        ok = isinstance(result, TransactionMetadata)
        md = result if ok else result.meta()
        nested = f"Program {tpid} invoke [2]" in md.logs()
        require(ok == expect_success and nested == expect_cpi, (name, result))
        require(ok or "Custom(1)" in str(result.err()), (name, result))
        after = accounts()
        require(state(after) == outcome if ok else after == before, (name, state(after)))
        if ok:
            n = outcome
            raw = (struct.pack("<Q", n["counter"]),
                   Cell(b"m"*32, bytes(source), n["source"], n["nonce"], 1, CLASSICAL).encode(),
                   Cell(b"m"*32, bytes(dest), n["recipient"], 0, 1, CLASSICAL).encode())
            require(after == tuple(Account(a.lamports, data, a.owner, a.executable, a.rent_epoch)
                                   for a, data in zip(before, raw)), (name, "unexpected account writes"))
        cases.append(dict(name=name, accepted=ok, cpi_invoked=nested, before=state(before),
                          after=state(after), compute_units=md.compute_units_consumed()))

    def init(signer=ctrl, counter_signed=True):
        return Instruction(pid, b"", [AccountMeta(signer.pubkey(), True, False),
                                      AccountMeta(ctr.pubkey(), counter_signed, True)])

    def pay(amount=30, nonce=0, extra=b"", signer=ctrl, counter=ctr.pubkey(), callee=tpid):
        return Instruction(pid, struct.pack("<QQQ", amount, nonce, 1) + extra,
            [AccountMeta(signer.pubkey(), True, False), AccountMeta(counter, False, True),
             AccountMeta(source, False, True), AccountMeta(dest, False, True),
             AccountMeta(callee, False, False)])

    run("before-init", pay(), [ctrl], False)
    run("wrong-init-controller", init(other), [other, ctr], False)
    run("unsigned-counter-init", init(counter_signed=False), [ctrl], False)
    run("initialize", init(), [ctrl, ctr], True, outcome=dict(counter=1, source=100, recipient=50, nonce=0))
    run("duplicate-init", init(), [ctrl, ctr], False)
    run("wrong-controller", pay(signer=other), [other], False)
    vm.set_account(other.pubkey(), Account(vm.minimum_balance_for_rent_exemption(8), bytes(8), pid))
    run("wrong-counter", pay(counter=other.pubkey()), [ctrl], False)
    wrong_callee = fixture("wrong-callee").pubkey()
    vm.add_program(wrong_callee, token)
    run("wrong-callee", pay(callee=wrong_callee), [ctrl], False)
    run("fixture-flag-not-accepted", pay(extra=bytes(8)), [ctrl], False)
    run("payout", pay(), [ctrl], True, True, dict(counter=2, source=70, recipient=80, nonce=1))
    run("stale-nonce", pay(), [ctrl], False, True)
    run("overdraft", pay(amount=71, nonce=1), [ctrl], False, True)
    return dict(schema="crust/ctc1-vault-candidate-replay/v1", local_only=True,
                token_cell_provisioning="synthetic fixtures", canonical_bump=bump,
                build=build, cases=cases)


if __name__ == "__main__":
    print(json.dumps(replay("--pinned" in sys.argv[1:]), indent=2))
