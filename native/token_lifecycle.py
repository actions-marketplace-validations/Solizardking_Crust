"""Offline build and transaction-only replay of the native CTC1 lifecycle."""
import argparse
import hashlib
import json
from pathlib import Path
from struct import pack

from compiler.sbpf_lifecycle import compile_lifecycle

ROOT = Path(__file__).resolve().parents[1]


def build():
    return compile_lifecycle((ROOT / "stdlib/token.crust").read_text(),
                             (ROOT / "stdlib/token_supply.crust").read_text())


def replay(elf, *, session=None):
    from solders import __version__
    from solders.instruction import Instruction, AccountMeta
    from solders.keypair import Keypair
    from solders.litesvm import LiteSVM
    from solders.system_program import create_account, CreateAccountParams
    from solders.transaction import Transaction
    from solders.transaction_metadata import TransactionMetadata
    from crust_token import Cell

    def require(ok, what):
        if not ok:
            raise AssertionError(what)

    require(__version__ == "0.29.0", "use pinned Solders 0.29.0")
    payer, mint, alice, bob, alternate, attacker, temp = [
        Keypair.from_seed(hashlib.sha256(("ctc1-lifecycle:test-only:" + key).encode()).digest())
        for key in ("payer", "mint", "alice", "bob", "alternate", "attacker", "temp")
    ]
    pid = Keypair.from_seed(bytes([254])*32).pubkey()
    if session is None:
        vm = LiteSVM()
        vm.add_program(pid, elf)
        require(isinstance(vm.airdrop(payer.pubkey(), 1_000_000_000), TransactionMetadata), "airdrop")
    else:
        vm, pid, payer = session
    def allocate(key):
        return create_account(CreateAccountParams(from_pubkey=payer.pubkey(), to_pubkey=key.pubkey(),
            lamports=vm.minimum_balance_for_rent_exemption(96), space=96, owner=pid))

    def ix(payload, *metas):
        return Instruction(pid, payload, [AccountMeta(k.pubkey(), s, w) for k,s,w in metas])

    def snapshot():
        return tuple(vm.get_account(k.pubkey()) for k in (mint, alice, bob, alternate, temp))

    def state():
        m, a, b, _, _ = snapshot()
        return dict(supply=int.from_bytes(m.data[72:80], "little"),
                    cap=int.from_bytes(m.data[88:96], "little"),
                    mint_nonce=int.from_bytes(m.data[80:88], "little"),
                    balances=[Cell.decode(x.data).balance for x in (a,b)],
                    nonces=[Cell.decode(x.data).nonce for x in (a,b)])

    cases = []
    def send(name, ins, signers, ok=True):
        before = snapshot()
        vm.expire_blockhash()
        tx = Transaction.new_signed_with_payer(ins, payer.pubkey(), [payer, *signers],
                                               vm.latest_blockhash())
        result = vm.send_transaction(tx)
        if session is None:
            accepted = isinstance(result, TransactionMetadata)
            custom_one = not accepted and "Custom(1)" in str(result.err())
        else:
            err = result["err"]
            accepted = err is None
            custom_one = isinstance(err, dict) and err.get("InstructionError") in (
                [0, {"Custom": 1}], [1, {"Custom": 1}])
        require(accepted == ok, (name, result))
        if not ok:
            require(custom_one, (name, result))
            require(before == snapshot(), (name, "rejection changed accounts"))
        cases.append(dict(case=name, accepted=accepted))

    def init_mint(k, cap, signed=True):
        return ix(pack("<Q", cap), (k,signed,True))

    def init_cell(k, m=mint, signed=True):
        return ix(b"", (k,signed,True), (m,False,False))

    def supply(a,b,amount,nonce,op,signed=True):
        return ix(pack("<QQQ",amount,nonce,op),(a,signed,True),(b,False,True))

    send("initialize-mint", [allocate(mint), init_mint(mint, 100)], [mint])
    send("zero-cap-atomic-reject", [allocate(temp), init_mint(temp, 0)], [temp], False)
    send("initialize-first-cell", [allocate(alice), init_cell(alice)], [alice])
    send("initialize-second-cell", [allocate(bob), init_cell(bob)], [bob])
    require(state() == dict(supply=0,cap=100,mint_nonce=0,balances=[0,0],nonces=[0,0]), state())
    m, left, right, _, absent = snapshot()
    require(absent is None, "rejected init allocated an account")
    require(m.data == (b"CTM1" + bytes(4) + bytes(mint.pubkey()) * 2 + pack("<QQQ",0,0,100)),
            "mint layout")
    for key, account in ((alice,left),(bob,right)):
        decoded = Cell.decode(account.data)
        require(decoded.mint == bytes(mint.pubkey()) and decoded.authority == bytes(key.pubkey()),
                "cell identity or authority")
    send("reinitialize-mint-refused", [init_mint(mint, 100)], [mint], False)
    send("reinitialize-cell-refused", [init_cell(alice)], [alice], False)
    send("mint", [supply(mint,alice,75,0,1)], [mint])
    send("missing-mint-authority", [supply(mint,alice,1,1,1,False)], [], False)
    send("over-cap", [supply(mint,alice,26,1,1)], [mint], False)
    send("transfer", [supply(alice,bob,30,0,1)], [alice])
    send("replayed-transfer", [supply(alice,bob,30,0,1)], [alice], False)
    send("burn", [supply(bob,mint,10,0,2)], [bob])
    send("live-mint-shape-required", [allocate(temp), init_cell(temp,alice)], [temp], False)
    send("second-mint-isolated", [allocate(alternate), init_mint(alternate, 100)], [alternate])
    send("cross-mint-burn-refused", [supply(bob,alternate,1,1,2)], [bob], False)
    final = state()
    require(final == dict(supply=65,cap=100,mint_nonce=1,balances=[45,20],nonces=[1,1]), final)
    require(sum(final["balances"]) == final["supply"], final)
    require(alternate.pubkey() == type(pid).from_bytes(vm.get_account(alternate.pubkey()).data[8:40]),
            "mint identity")
    require(all(x.owner == pid for x in snapshot()[:4]), "account owner")
    if session:
        return dict(final=final, cases=cases)
    return dict(schema="crust/ctc1-lifecycle-replay/v1", local_only=True, network_writes=False,
                runtime=f"LiteSVM/Solders {__version__}", elf_bytes=len(elf),
                elf_sha256=hashlib.sha256(elf).hexdigest(), token_accounts_injected=False,
                executable_refinement_proved=False, final=final, cases=cases)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="Write a fresh ELF file; omit to replay")
    args = parser.parse_args()
    elf = build()
    if args.out:
        with args.out.open("xb") as f:
            f.write(elf)
        print(json.dumps(dict(elf_bytes=len(elf), elf_sha256=hashlib.sha256(elf).hexdigest())))
    else:
        print(json.dumps(replay(elf), indent=2))


if __name__ == "__main__":
    main()
