"""Fixed opcode-10 Crust lowering, not a 14-op entry."""
import struct
from pathlib import Path
from compiler import ast_nodes as A
from compiler.parser import parse_source
from compiler.typecheck import check_module
from compiler.errors import CompileError

def compile_coverage(source):
    m=parse_source(source)
    check_module(m)
    f=m.items[0] if len(m.items)==1 else None
    if not isinstance(f,A.FnDecl) or len(f.params)!=4 or f.ret_type!='u64' or f.body.stmts or any(t!='u64' for _,t in f.params):
        raise CompileError('expected a four-argument u64 deduction function')
    names=[a for a,_ in f.params]
    node=f.body.tail
    order=[]
    while isinstance(node,A.BinOp) and node.op=='-' and isinstance(node.right,A.Ident):
        order.append(node.right.name)
        node=node.left
    if not isinstance(node,A.Ident) or len(order)!=3 or set([node.name,*order])!=set(names):
        raise CompileError('expected a left-associated checked subtraction of four distinct arguments')
    indices=[names.index(n) for n in [node.name,*reversed(order)]]
    rows=[]; bad=[]
    def op(c,d=0,s=0,o=0,i=0):
        rows.append((c,d,s,o,i))
    def chk(c,d,s=0,i=0):
        bad.append(len(rows)); op(c,d,s,i=i)
    def ld(d,o):
        op(0x79,d,1,o)
    # One fixed 48-byte writable, program-owned output account.
    ld(2,0); chk(0x55,2,i=1)
    op(0x71,2,1,10); chk(0x55,2,i=1)
    ld(2,88); chk(0x55,2,i=48)
    ix=10392
    ld(2,ix); chk(0x55,2,i=80)
    for j in range(0,32,8):
        ld(2,48+j); ld(3,ix+88+j); chk(0x5d,2,3)
    ld(2,ix+8); chk(0x55,2,i=10)
    for result,start in [(4,ix+16),(5,ix+48)]:
        ld(result,start+8*indices[0])
        for slot in indices[1:]:
            ld(2,start+8*slot); chk(0xad,result,2); op(0x1f,result,2)
    for j,v in enumerate([1,None,None,0,0,0]):
        if v is None: op(0x7b,1,3+j,96+8*j)
        else: op(0x7a,1,0,96+8*j,v)
    op(0xb7); op(0x95)
    end=len(rows); op(0xb7,i=1); op(0x95)
    for k in bad:
        c,d,s,_,i=rows[k];rows[k]=(c,d,s,end-k-1,i)
    code=b''.join(struct.pack('<BBhi',c,d|s<<4,o,i) for c,d,s,o,i in rows)
    base=1<<32
    return (struct.pack('<16sHHIQQQIHHHHHH',b'\x7fELF\x02\x01\x01',3,247,1,base,64,0,3,64,56,1,0,0,0)
            +struct.pack('<IIQQQQQQ',1,1,120,base,base,len(code),len(code),8)+code)

if __name__=='__main__':
    import sys
    Path(sys.argv[2]).write_bytes(compile_coverage(Path(sys.argv[1]).read_text()))
