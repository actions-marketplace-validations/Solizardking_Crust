"""Compare all 14 ops on Rootbit's official success corpus, plus fresh op10."""
import csv, hashlib, json, statistics, struct
from pathlib import Path
from collections import defaultdict, Counter
from replay import Account, AccountMeta, Instruction, Keypair, LiteSVM, Pubkey, TOP, Transaction, TransactionMetadata, __version__

BASE="f30f6284959c2b461a8ddfed26ab3fc23017a3353d6d3ceda5aad2ae65c7f0fc"

def runner(filename):
    vm=LiteSVM().with_sigverify(False)
    payer=Keypair.from_seed(bytes(range(32)))
    assert isinstance(vm.airdrop(payer.pubkey(), 10**9),TransactionMetadata)
    pid=Pubkey.from_bytes(bytes([42])*32)
    cell=Pubkey.from_bytes(bytes([43])*32)
    image=Path(filename).read_bytes()
    vm.add_program(pid,image)
    account=Account(10_000_000,b'\xff'*48,pid,False,TOP)
    def check(args, expected):
        vm.set_account(cell,account)
        ix=Instruction(pid,struct.pack('<10Q',*args),[AccountMeta(cell,False,True)])
        tx=Transaction.new_signed_with_payer([ix],payer.pubkey(),[payer],vm.latest_blockhash())
        result=vm.simulate_transaction(tx)
        state=dict(result.post_accounts()).get(cell)
        assert state==Account(account.lamports,struct.pack('<6Q',*expected),pid,False,TOP), (filename,args)
        return result.meta().compute_units_consumed()
    return hashlib.sha256(image).hexdigest(),len(image),check

def main():
    assert __version__ == '0.29.0'
    a,n,base=runner('../rootbit.so')
    b,m,candidate=runner('../hybrid.so')
    assert a==BASE
    p=Path('../full.csv')
    with p.open() as f:
        hashes=hashlib.file_digest(f.buffer,'sha256').hexdigest()
    rows=defaultdict(list)
    with p.open() as f:
        for row in csv.reader(f):
            assert len(row)==17
            v=list(map(int,row))
            args=v[1:11]; result=v[11:]
            old,new=base(args,result),candidate(args,result)
            if args[0]!=10:
                assert old==new, args
            rows[args[0]].append((old,new))
    assert set(rows)==set(range(1,15)) and all(len(r)==10000 for r in rows.values())
    def stats(items):
        s=sorted(items)
        return dict(mean=statistics.mean(s),p95=s[(len(s)*95+99)//100-1],max=s[-1])
    def summarize(items):
        return dict(count=len(items),rootbit=stats(x for x,y in items),hybrid=stats(y for x,y in items),
                    paired=dict(Counter("win" if y<x else "tie" if y==x else "loss" for x,y in items)))
    print(json.dumps(dict(corpus_sha256=hashes,solders=__version__,rootbit_sha256=a,hybrid_sha256=b,
                          elf_sizes=[n,m],aggregate=summarize([case for r in rows.values() for case in r]),
                          per_operation={i:summarize(rows[i]) for i in sorted(rows)}),indent=2))
if __name__=='__main__': main()
