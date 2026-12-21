"""Paired native opcode-10 comparison; isolated Crust vs full Rootbit."""
from pathlib import Path
import hashlib, json, random, statistics, struct
from collections import Counter
from solders import __version__
from solders.account import Account
from solders.instruction import AccountMeta,Instruction
from solders.keypair import Keypair
from solders.litesvm import LiteSVM
from solders.pubkey import Pubkey
from solders.transaction import Transaction
from solders.transaction_metadata import TransactionMetadata
TOP=2**64-1

def run(elf, vectors):
    vm=LiteSVM()
    p=Keypair.from_seed(bytes(range(32)))
    assert isinstance(vm.airdrop(p.pubkey(),10**12),TransactionMetadata)
    pid=Pubkey.from_bytes(bytes([42])*32)
    cell=Pubkey.from_bytes(bytes([43])*32)
    image=elf.read_bytes()
    vm.add_program(pid,image)
    cu=[]
    for args in vectors:
        a,b,c,d,e,f,g,h,i=args
        left,right=a-b-c-d,e-f-g-h
        expected=left>=0 and right>=0
        origin=Account(10_000_000,b'\xff'*48,pid,False,TOP)
        vm.set_account(cell,origin)
        vm.expire_blockhash()
        ix=Instruction(pid,struct.pack('<10Q',10,*args),[AccountMeta(cell,False,True)])
        tx=Transaction.new_signed_with_payer([ix],p.pubkey(),[p],vm.latest_blockhash())
        result=vm.send_transaction(tx)
        ok=isinstance(result,TransactionMetadata)
        state=vm.get_account(cell)
        assert ok==expected,(elf,args,str(result))
        if ok:
            assert state==Account(origin.lamports,struct.pack('<6Q',1,left,right,0,0,0),pid,False,TOP)
            cu.append(result.compute_units_consumed())
        else:
            assert state==origin
    ss=sorted(cu)
    return dict(elf_bytes=len(image),elf_sha256=hashlib.sha256(image).hexdigest(),
                pass_count=len(vectors),valid=len(cu),invalid=len(vectors)-len(cu),
                mean_cu=statistics.mean(cu),p95_cu=ss[(95*len(ss)+99)//100-1],max_cu=max(cu),
                distribution=dict(Counter(cu)))

def main():
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--seed',type=int,default=560010)
    config=parser.parse_args()
    if __version__ != '0.29.0':
        raise SystemExit('Solders 0.29.0 required')
    rng=random.Random(config.seed)
    vectors=[(0,0,0,0,0,0,0,0,0),(TOP,TOP,0,0,TOP,0,TOP,0,TOP)]
    for j in range(9998):
        def valid():
            a=rng.getrandbits(64); b=rng.randrange(a+1); c=rng.randrange(a-b+1)
            return a,b,c,rng.randrange(a-b-c+1)
        vectors.append((*valid(),*valid(),rng.getrandbits(64)))
    for k in range(6):
        args=[0]*9;args[(1,2,3,5,6,7)[k]]=1;vectors.append(tuple(args))
    vectors.extend((TOP,TOP,TOP,0,0,0,0,0,rng.getrandbits(64)) for j in range(500))
    vectors.extend((0,0,0,0,TOP,TOP,0,TOP,rng.getrandbits(64)) for j in range(500))
    print(json.dumps(dict(scope='opcode-10 only; two isolated builds plus full Rootbit reference; not leaderboard eligible',
                         solders=__version__,seed=config.seed,
                         vector_sha256=hashlib.sha256(b''.join(struct.pack('<9Q',*a) for a in vectors)).hexdigest(),
                         rootbit=run(Path('../rootbit.so'),vectors),
                         rootbit_single=run(Path("../rootbit-single.so"),vectors),
                         hybrid=run(Path("../hybrid.so"),vectors),
                         crust=run(Path('../crust.so'),vectors)),indent=2))
if __name__=='__main__': main()
