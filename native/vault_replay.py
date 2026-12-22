"""Replay native CTC1 payout and transaction rollback using disposable fixtures."""
import hashlib
import json
from pathlib import Path
import struct

from compiler.sbpf_vault import CONTROLLER, PROGRAM, TOKEN, compile_vault
from compiler.sbpf_token import compile_token
from crust_token import Cell, CLASSICAL

ROOT = Path(__file__).resolve().parents[1]

def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


def replay(vault=None):
    """Replay the compiled vault, or a candidate ELF passed as ``vault``."""
    from solders import __version__
    from solders.account import Account
    from solders.instruction import Instruction, AccountMeta
    from solders.keypair import Keypair
    from solders.pubkey import Pubkey
    from solders.litesvm import LiteSVM
    from solders.transaction import Transaction
    from solders.transaction_metadata import TransactionMetadata

    if __version__ != "0.29.0":
        raise RuntimeError("Use pinned Solders 0.29.0")
    vault=vault or compile_vault((ROOT/"native/examples/token_vault.crust").read_text())
    token=compile_token((ROOT/"stdlib/token.crust").read_text())
    pid,tpid=(Pubkey.from_bytes(x) for x in (PROGRAM,TOKEN))
    key=lambda n: Keypair.from_seed(bytes([n])*32)
    ctrl,payer=key(1),key(2)
    require(bytes(ctrl.pubkey()) == CONTROLLER, "fixture controller mismatch")
    source,bump=Pubkey.find_program_address([b"ctc1-vault"],pid)
    counter,dest,other=map(lambda k:key(k).pubkey(),(3,4,5))
    token_hash=hashlib.sha256(token).hexdigest()
    require(token_hash=="3dcd429c04de41885be6747ee3b79aa0c55a5a2dd14e0aae2d3753dea1f20793", "CTC1 artifact changed")
    outcomes=[]
    for name,amount,flag,want_cpi,ok in (
        ("success",30,0,True,True),
        ("cpi_overdraft",101,0,True,False),
        ("post_cpi_rollback",30,1,True,False),
        ("missing_controller_signature",30,0,False,False),
        ("wrong_controller",30,0,False,False),
        ("wrong_pda",30,0,False,False),
        ("wrong_counter_owner",30,0,False,False),
    ):
        vm=LiteSVM()
        vm.add_program(pid,vault)
        vm.add_program(tpid,token)
        for k in (payer,ctrl,key(6)):
            if not isinstance(vm.airdrop(k.pubkey(),1_000_000_000),TransactionMetadata):
                raise AssertionError("failed to fund synthetic signer")
        a=other if name=="wrong_pda" else source
        owner=tpid if name=="wrong_counter_owner" else pid
        for k,data,program in ((counter,bytes(8),owner),
            (a,Cell(b"m"*32,bytes(a),100,0,1,CLASSICAL).encode(),tpid),
            (dest,Cell(b"m"*32,bytes(dest),50,0,1,CLASSICAL).encode(),tpid)):
            vm.set_account(k,Account(10_000_000,data,program))
        caller=key(6) if name=="wrong_controller" else ctrl
        signed=name!="missing_controller_signature"
        metas=[AccountMeta(caller.pubkey(),signed,False),AccountMeta(counter,False,True),
            AccountMeta(a,False,True),AccountMeta(dest,False,True),AccountMeta(tpid,False,False)]
        ix=Instruction(pid,struct.pack("<QQQQ",amount,0,1,flag),metas)
        tx=Transaction.new_signed_with_payer([ix],payer.pubkey(),[payer,caller] if signed else [payer],vm.latest_blockhash())
        keys=(counter,a,dest)
        before=tuple(vm.get_account(k) for k in keys)
        result=vm.send_transaction(tx)
        accepted=isinstance(result,TransactionMetadata)
        meta=result if accepted else result.meta()
        logs=meta.logs()
        require(accepted==ok and (accepted or "Custom(1)" in str(result.err())), (name,result))
        nested=f"Program {tpid} invoke [2]" in logs
        require(nested==want_cpi, (name,logs))
        cpi_ok=f"Program {tpid} success" in logs
        require(cpi_ok==(name in ("success","post_cpi_rollback")), (name,logs))
        after=tuple(vm.get_account(k) for k in keys)
        if ok:
            expected_data=(struct.pack("<Q",1),
                Cell(b"m"*32,bytes(a),70,1,1,CLASSICAL).encode(),
                Cell(b"m"*32,bytes(dest),80,0,1,CLASSICAL).encode())
            require(after==tuple(Account(b.lamports,d,b.owner,b.executable,b.rent_epoch)
                                 for b,d in zip(before,expected_data)), "incorrect payout state")
        else:
            require(after==before, name+" changed account state")
        def state(accounts):
            return {"payouts":struct.unpack("<Q",accounts[0].data)[0],
                    "vault":Cell.decode(accounts[1].data).balance,
                    "recipient":Cell.decode(accounts[2].data).balance,
                    "nonce":Cell.decode(accounts[1].data).nonce}
        outcomes.append(dict(case=name,accepted=accepted,cpi_invoked=nested,cpi_succeeded=cpi_ok,
                             before=state(before),after=state(after),cu=meta.compute_units_consumed()))
    return dict(schema="crust/ctc1-payout-vault/v1", local_only=True, runtime="LiteSVM/Solders "+__version__,
                vault_elf_bytes=len(vault),vault_elf_sha256=hashlib.sha256(vault).hexdigest(),
                token_elf_sha256=token_hash, canonical_bump=bump, cases=outcomes)

if __name__=="__main__":
    print(json.dumps(replay(),indent=2))
