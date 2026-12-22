"""Fixed local CTC1 payout vault. Existing token ELF stays byte-identical.

A pinned build knows its program id, so it carries the vault address and bump
as constants instead of searching for them on every payout. The runtime still
derives the signer from the seed, bump and executing program id, so a pinned
ELF loaded at any other address cannot sign for a vault.
"""
from .pda import find_program_address
from .sbpf_pda_cpi import _elf, FIND_PDA, INVOKE_SIGNED
from .errors import CompileError
from .parser import parse_source
from .typecheck import check_module
from .ast_nodes import FnDecl, StrLit

PROGRAM = b"V" * 32
TOKEN = b"T" * 32
# Public fixture authority. Keys in the local replay are deliberately disposable.
CONTROLLER = bytes.fromhex("8a88e3dd7409f195fd52db2d3cba5d72ca6709bf1d94121bf3748801b40f6f5c")

def parse_vault_seed(source):
    m = parse_source(source)
    check_module(m)
    f = m.items[0] if len(m.items)==1 else None
    if not (isinstance(f,FnDecl) and f.name=="vault_seed" and not f.params and
            f.ret_type=="str" and not f.body.stmts and isinstance(f.body.tail,StrLit)):
        raise CompileError("expected one vault_seed() -> str literal")
    seed=f.body.tail.value.encode()
    if not 1<=len(seed)<=32:
        raise CompileError("vault seed must be 1–32 UTF-8 bytes")
    return seed

def compile_vault(source):
    return _build(parse_vault_seed(source), program=PROGRAM)

def compile_vault_candidate(source, *, controller, token, counter, program=None):
    """Without ``program`` the caller searches for the vault address at run time."""
    # All three are public addresses, not key material. No test defaults.
    keys = (controller, token, counter) + ((program,) if program is not None else ())
    if (any(type(k) is not bytes or len(k) != 32 or k == bytes(32)
            or k in (CONTROLLER, TOKEN, b"V"*32) for k in keys)
            or len(set(keys)) != len(keys)):
        raise CompileError("candidate requires distinct non-fixture 32-byte public addresses")
    # Reuse the same literal seed validation as the original profile.
    return _build(parse_vault_seed(source), controller, token, counter, program)

def _build(seed, controller=CONTROLLER, token_key=TOKEN, counter_key=None, program=None):
    candidate = counter_key is not None
    pinned = program is not None
    if pinned:
        vault_key, bump = find_program_address([seed], program)
    rows=[]; bad=[]
    def op(c,d=0,s=0,o=0,i=0):
        i=((i+2**31)%2**32)-2**31
        rows.append((c,d,s,o,i))
    def ck(c,d,s=0,i=0):
        bad.append(len(rows));op(c,d,s,i=i)
    def ld(d,base,off,kind=0x79):
        op(kind,d,base,off)
    def ptr(d,base,off):
        op(0xbf,d,base)
        if off: op(0x07,d,i=off)
    def st(off,r): op(0x7b,10,r,o=off)
    def v(off,value,byte=False): op(0x72 if byte else 0x7a,10,o=off,i=value)
    op(0xbf,6,1)
    ld(2,6,0)
    init_jump = None
    if candidate:
        init_jump = len(rows)
        op(0x15,2,i=2)
    ck(0x55,2,i=5)
    ctrl,counter,left,right,token=8,10344,20688,31120,41552
    # r6 points at the aligned runtime buffer; use a second base after 32 KiB.
    ptr(9,6,32760)
    def axis(off): return (6,off) if off<32760 else (9,off-32760)
    def read(d,off,kind=0x79):
        base,k=axis(off);ld(d,base,k,kind)
    def addr(d,off):
        base,k=axis(off);ptr(d,base,k)
    def key(start,keybytes):
        if pinned:
            for k in range(0,32,8):
                word=int.from_bytes(keybytes[k:k+8],"little")
                read(2,start+8+k);op(0x18,3,i=word);op(0,i=word>>32);ck(0x5d,2,3)
            return
        for k in range(0,32,4):
            read(2,start+8+k,0x61)
            op(0x18,3,i=int.from_bytes(keybytes[k:k+4],"little"));op(0)
            ck(0x5d,2,3)
    # Validate each fixed account before reading the following record.
    for start,size,sign,writable in ((ctrl,0,1,0),(counter,8,0,1),(left,96,0,1),(right,96,0,1),(token,None,0,0)):
        flags=(255,sign,writable,int(size is None))
        if pinned:                              # the four flag bytes are one aligned word
            read(2,start,0x61);ck(0x55,2,i=int.from_bytes(bytes(flags),"little"))
        else:
            for off,eq in enumerate(flags):
                read(2,start+off,0x71);ck(0x55,2,i=eq)
        if size is not None:
            read(2,start+80);ck(0x55,2,i=size)
    key(ctrl,controller);key(token,token_key)
    if candidate: key(counter,counter_key)
    read(7,token+80);ck(0x25,7,i=10485760)
    op(0x07,7,i=7);op(0x57,7,i=-8);op(0x07,7,i=token+10336);op(0x0f,7,6)
    ld(2,7,0);ck(0x55,2,i=24 if candidate else 32)
    # r7 is the instruction-length word: 24 CTC1 bytes then a local post-CPI reject flag.
    program_offset = 32 if candidate else 40
    if not candidate:
        ld(2,7,32);ck(0x25,2,i=1)
    for k in range(0,32,8):
        ld(2,7,program_offset+k);read(3,counter+40+k);ck(0x5d,2,3)
    if pinned:
        key(left,vault_key)
        for i in range(0,len(seed),8):
            word=int.from_bytes(seed[i:i+8],"little")
            op(0x18,2,i=word);op(0,i=word>>32);st(-32+i,2)
        v(-40,bump)
        ptr(1,10,-32);st(-104,1);v(-96,len(seed))
    else:
        for i,b in enumerate(seed):v(-32+i,b,True)
        v(-40,0)
        for off in range(-72,-40,8):v(off,0)
        ptr(1,10,-32);st(-104,1);v(-96,len(seed))
        ptr(1,10,-104);op(0xb7,2,i=1);ptr(3,7,program_offset)
        ptr(4,10,-72);ptr(5,10,-40);op(0x85,i=FIND_PDA);ck(0x55,0)
        for k in range(0,32,8):
            read(2,left+8+k);ld(3,10,-72+k);ck(0x5d,2,3)
    ptr(1,10,-40);st(-88,1);v(-80,1)
    ptr(1,10,-104);st(-120,1);v(-112,2)
    # Counter write happens before the CPI, so failures exercise actual rollback.
    read(2,counter+88)
    if candidate: ck(0x15,2)  # 0 = uninitialized, 1 = initialized, no payouts
    op(0x07,2,i=1);ck(0x15,2)
    op(0x7b,6,2,o=counter+88)
    for j,start in enumerate((left,right)):
        meta=-152+j*16
        addr(1,start+8);st(meta,1);v(meta+8,0)
        v(meta+8,1,True);v(meta+9,int(j==0),True)
        info=-264+j*56
        st(info,1)
        for off,src_off in ((8,72),(24,88),(32,40)):
            addr(1,start+src_off);st(info+off,1)
        v(info+16,96)
        read(2,start+88+96+10240);st(info+40,2)
        v(info+48,0);v(info+49,1,True)
    addr(1,token+8);st(-304,1)
    ptr(1,10,-152);st(-296,1);v(-288,2)
    ptr(1,7,8);st(-280,1);v(-272,24)
    ptr(1,10,-304);ptr(2,10,-264);op(0xb7,3,i=2)
    ptr(4,10,-120);op(0xb7,5,i=1);op(0x85,i=INVOKE_SIGNED)
    ck(0x55,0)
    if not candidate:
        ld(2,7,32);ck(0x55,2)
    op(0xb7,0);op(0x95)
    if candidate:
        rows[init_jump]=(0x15,2,0,len(rows)-init_jump-1,2)
        # Two accounts, empty data. The preallocated counter signs only init.
        for start,size,writable in ((ctrl,0,0),(counter,8,1)):
            for off,expected in ((0,255),(1,1),(2,writable),(3,0)):
                read(2,start+off,0x71);ck(0x55,2,i=expected)
            read(2,start+80);ck(0x55,2,i=size)
        key(ctrl,controller);key(counter,counter_key)
        init_len=counter+10344
        read(2,init_len);ck(0x55,2)
        for k in range(0,32,8):
            read(2,init_len+8+k);read(3,counter+40+k);ck(0x5d,2,3)
        read(2,counter+88);ck(0x55,2)
        op(0x7a,6,o=counter+88,i=1)
        op(0xb7,0);op(0x95)
    end=len(rows);op(0xb7,0,i=1);op(0x95)
    for k in bad:
        c,d,s,_,i=rows[k];rows[k]=(c,d,s,end-k-1,i)
    return _elf(rows)
