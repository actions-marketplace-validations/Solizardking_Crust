"""Native sBPF finance subset: Vesting (9), Vault Coverage (10), Rent (11), Budget (12), Priority (13), Block Fit (14)."""
import struct
from . import ast_nodes as A
from .parser import parse_source
from .typecheck import check_module
from .errors import CompileError

def _coverage_indices(f):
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
    return [names.index(n) for n in [node.name,*reversed(order)]]
BLOCK_FIT = """
fn block_fit(block: u64, allocated: u64, hottest: u64, units: u64, space: u64) -> bool {
    block + units <= 50000000 && allocated + space <= 50000000 && hottest + units <= 20000000
}
"""

EXTRA_PROFILES = """
fn vested(cliff: u64, freq: u64, initial: u64, per: u64, periods: u64, now: u64) -> u64 {
    if now < cliff { 0 } else {
        if freq == 0 { initial + periods * per } else {
            let elapsed = (now - cliff) / freq;
            if elapsed < periods { initial + elapsed * per } else { initial + periods * per }
        }
    }
}

fn rent_minimum(size: u64, rate: u64, threshold: u64) -> u64 {
    (128 + size) * rate * threshold
}

fn rent_allowed(old_balance: u64, old_size: u64, new_balance: u64, new_size: u64, old_min: u64, new_min: u64) -> bool {
    new_balance == 0 || new_balance >= new_min || (old_size == new_size && new_balance <= old_balance && old_balance < old_min)
}

fn compute_budget(mode: u64, units: u64, price: u64) -> u64 {
    if mode == 1 { price } else {
        if price > 13176245766935 { U64_MAX } else {
            let product = price * units;
            if product > U64_MAX - 999999 { 0 } else { (product + 999999) / 1000000 }
        }
    }
}

fn priority_score(tip: u64, bonus: u64, cost: u64) -> u64 {
    let reward = if tip > U64_MAX - bonus { tip - (U64_MAX - bonus) - 1 } else { tip + bonus };
    let capped = if reward > 1099511627775 { 1099511627775 } else { reward };
    capped * 1000000 / (cost + 1)
}
"""

def _shape(node):
    if isinstance(node,A.Node):
        return type(node).__name__, tuple((k,_shape(v)) for k,v in vars(node).items()
                                          if k not in ("line","col","typ"))
    if isinstance(node,(tuple,list)):
        return tuple(map(_shape,node))
    return node


def compile_finance(source):
    module=parse_source(source)
    check_module(module)
    declarations={f.name:f for f in module.items if isinstance(f,A.FnDecl)}
    optional={"block_fit","vested","rent_minimum","rent_allowed","compute_budget","priority_score"}
    names=set(declarations)
    if (len(declarations)!=len(module.items) or "available" not in names
            or names-{"available"}-optional or ("rent_minimum" in names)!=("rent_allowed" in names)):
        raise CompileError("sbpf-finance requires available and supports the native finance profiles")
    indices=_coverage_indices(declarations["available"])
    block_fit="block_fit" in declarations
    if block_fit and _shape(declarations["block_fit"]) != _shape(parse_source(BLOCK_FIT).items[0]):
        raise CompileError("sbpf-finance requires the exact Block Fit source profile")
    for profile in parse_source(EXTRA_PROFILES).items:
        if profile.name in names and _shape(declarations[profile.name]) != _shape(profile):
            raise CompileError(f"sbpf-finance requires the exact {profile.name} source profile")
    return _image(indices,block_fit,"vested" in names,"rent_allowed" in names,"compute_budget" in names,"priority_score" in names)


def _image(indices,block_fit,vested,rent,budget,priority):
    rows=[]; bad=[]
    def op(c,d=0,s=0,o=0,i=0):
        rows.append((c,d,s,o,i))
    def chk(c,d,s=0,i=0):
        bad.append(len(rows)); op(c,d,s,i=i)
    def ld(d,o):
        op(0x79,d,1,o)
    labels={}; jumps=[]
    def label(name):
        labels[name]=len(rows)
    def branch(code,d,s,name,i=0):
        jumps.append((len(rows),name)); op(code,d,s,i=i)
    def constant(reg,value):
        if -(1<<31)<=value<(1<<31):
            op(0xb7,reg,i=value)
            return
        def signed(word):
            return ((word + (1<<31)) & 0xffffffff) - (1<<31)
        op(0x18,reg,i=signed(value))
        op(0,i=signed(value>>32))
    def min_imm(reg,limit,label_name):
        branch(0xb5,reg,0,label_name,limit)
        op(0xb7,reg,i=limit)
        label(label_name)
    def finish(regs):
        op(0x7a,1,o=96,i=1)
        for slot,reg in enumerate(regs+(None,)*(5-len(regs))):
            if reg is None: op(0x7a,1,o=104+8*slot,i=0)
            else: op(0x7b,1,reg,104+8*slot)
        op(0xb7); op(0x95)
    # One fixed 48-byte writable, program-owned output account.
    ld(2,0); chk(0x55,2,i=1)
    op(0x71,2,1,10); chk(0x55,2,i=1)
    ld(2,88); chk(0x55,2,i=48)
    ix=10392
    ld(2,ix); chk(0x55,2,i=80)
    for j in range(0,32,8):
        ld(2,48+j); ld(3,ix+88+j); chk(0x5d,2,3)
    ld(2,ix+8)
    if block_fit or vested or rent or budget or priority: branch(0x55,2,0,"dispatch-other",10)
    else: chk(0x55,2,i=10)
    for result,start in [(4,ix+16),(5,ix+48)]:
        ld(result,start+8*indices[0])
        for slot in indices[1:]:
            ld(2,start+8*slot); chk(0xad,result,2); op(0x1f,result,2)
    for j,v in enumerate([1,None,None,0,0,0]):
        if v is None: op(0x7b,1,3+j,96+8*j)
        else: op(0x7a,1,0,96+8*j,v)
    op(0xb7); op(0x95)
    label("dispatch-other")
    if block_fit:
        branch(0x55,2,0,"dispatch-vesting",14)
        # Pin operand bounds before evaluating sums. Both sum operands are
        # bounded, so the three unsigned additions cannot overflow.
        op(0xb7,2,i=-1)
        op(0x77,2,i=32)
        for reg,slot,upper in ((4,0,50000000),(5,1,50000000),(6,2,20000000),
                               (7,3,4294967295),(8,4,4294967295)):
            ld(reg,ix+16+8*slot)
            if upper==4294967295:
                chk(0x2d,reg,2)
            else:
                chk(0x25,reg,i=upper)
        for reg,delta in ((4,7),(5,8),(6,7)):
            op(0x0f,reg,delta)
        op(0xb7,9,i=0)
        for reg,limit,skip in ((4,50000000,3),(5,50000000,2),(6,20000000,1)):
            op(0x25,reg,o=skip,i=limit)
        op(0xb7,9,i=1)
        op(0x7a,1,o=96,i=1)
        for reg,off in ((9,104),(4,112),(5,120),(6,128)):
            op(0x7b,1,reg,off)
        op(0x7a,1,o=136,i=0)
        op(0xb7); op(0x95)
    label("dispatch-vesting")
    if vested:
        branch(0x55,2,0,"dispatch-rent",9)
        ld(3,ix+16); ld(4,ix+56)
        op(0xb7,9,i=0)
        branch(0xad,4,3,"vested-write")
        ld(5,ix+24); ld(6,ix+48)
        branch(0x15,5,0,"vested-term",0)
        op(0x1f,4,3); op(0x3f,4,5)
        branch(0x2d,6,4,"vested-cap")
        branch(0x05,0,0,"vested-term")
        label("vested-cap")
        op(0xbf,6,4)
        label("vested-term")
        ld(7,ix+40); ld(9,ix+32)
        branch(0x15,7,0,"vested-write",0)
        # Division-derived upper bound prevents wrapping multiplication.
        op(0xb7,8,i=-1); op(0x1f,8,9); op(0x3f,8,7)
        chk(0x2d,6,8)
        op(0x2f,6,7); op(0x0f,9,6)
        label("vested-write")
        finish((9,))
    label("dispatch-rent")
    if rent:
        if budget or priority: branch(0x55,2,0,"dispatch-budget",11)
        else: chk(0x55,2,i=11)
        ld(3,ix+24); ld(4,ix+40); ld(5,ix+48); ld(6,ix+56)
        chk(0x25,3,i=10485760); chk(0x25,4,i=10485760)
        op(0xb7,2,i=-1); op(0x77,2,i=32); chk(0x2d,5,2)
        chk(0x15,6); chk(0x25,6,i=2)
        op(0xbf,7,3); op(0xbf,8,4)
        # Bounds above ensure both minima fit u64.
        op(0x2f,5,6)
        for reg in (7,8):
            op(0x07,reg,i=128); op(0x2f,reg,5)
        ld(5,ix+32); op(0xb7,9,i=1)
        branch(0x15,5,0,"rent-write",0); branch(0x3d,5,8,"rent-write")
        op(0xb7,9,i=0)
        branch(0x5d,3,4,"rent-write")
        ld(6,ix+16)
        branch(0x2d,5,6,"rent-write")
        branch(0x3d,6,7,"rent-write")
        op(0xb7,9,i=1)
        label("rent-write")
        finish((7,8,9))
    label("dispatch-budget")
    if budget:
        if priority: branch(0x55,2,0,"dispatch-priority",12)
        else: chk(0x55,2,i=12)
        for reg,slot in ((3,0),(4,1),(5,2),(6,3),(7,4),(8,5)):
            ld(reg,ix+16+8*slot)
        chk(0x25,3,i=1)
        constant(2,4294967295)
        chk(0x2d,4,2); chk(0x2d,5,2)
        chk(0xa5,6,i=32768); chk(0x25,6,i=262144)
        op(0x57,6,i=1023); chk(0x55,6)
        chk(0x15,8); chk(0x25,8,i=65535)
        min_imm(4,1400000,"budget-cap-units")
        branch(0x55,3,0,"budget-fee",0)
        chk(0x15,5)
        constant(2,13176245766935)
        branch(0x2d,7,2,"budget-saturate")
        # This bounded product fits; the rounding addition wraps in the oracle.
        op(0x2f,7,4); op(0x07,7,i=999999); op(0x37,7,i=1000000)
        branch(0x05,0,0,"budget-fee")
        label("budget-saturate")
        op(0xb7,7,i=-1)
        label("budget-fee")
        min_imm(5,67108864,"budget-cap-data")
        op(0x27,8,i=5000); op(0xbf,9,7); op(0x0f,9,8)
        branch(0x3d,9,7,"budget-write")
        op(0xb7,9,i=-1)
        label("budget-write")
        finish((4,5,7,9))
    label("dispatch-priority")
    if priority:
        chk(0x55,2,i=13)
        for reg,slot in ((3,0),(4,1),(5,2),(6,3),(7,4),(8,5),(9,6),(0,7)):
            ld(reg,ix+16+8*slot)
        chk(0x15,3); chk(0x25,3,i=12)
        for reg in (4,5,6): chk(0x25,reg,i=16320)
        chk(0x25,7,i=64); chk(0x25,9,i=1400000); chk(0x25,0,i=67108864)
        # Collect bounded authentication bonus before scaling the four terms.
        ld(2,ix+16+8*8)
        op(0x7b,10,2,o=-8)
        op(0xbf,2,3)
        for reg in (4,5,6): op(0x0f,2,reg)
        op(0x27,2,i=2500); op(0x7b,10,2,o=-16)
        for reg,factor in ((3,720),(4,2400),(5,6690),(6,4800),(7,300)):
            op(0x27,reg,i=factor)
        min_imm(8,65535,"priority-cap-data")
        op(0x77,8,i=2)
        op(0xb7,2,i=1)
        branch(0x15,0,0,"priority-pages",0)
        op(0xbf,2,0); op(0x07,2,i=32767); op(0x77,2,i=15)
        label("priority-pages")
        op(0x67,2,i=3)
        for reg in (4,5,6,7,8,9,2): op(0x0f,3,reg)
        op(0x79,4,10,o=-8); op(0x79,5,10,o=-16); op(0x0f,4,5)
        constant(2,1099511627775)
        branch(0xbd,4,2,"priority-reward")
        op(0xbf,4,2)
        label("priority-reward")
        op(0x27,4,i=1000000); op(0xbf,2,3); op(0x07,2,i=1); op(0x3f,4,2)
        finish((3,4))
    end=len(rows); op(0xb7,i=1); op(0x95)
    for k,name in jumps:
        c,d,s,_,i=rows[k]; rows[k]=(c,d,s,labels[name]-k-1,i)
    for k in bad:
        c,d,s,_,i=rows[k];rows[k]=(c,d,s,end-k-1,i)
    code=b''.join(struct.pack('<BBhi',c,d|s<<4,o,i) for c,d,s,o,i in rows)
    base=1<<32
    return (struct.pack('<16sHHIQQQIHHHHHH',b'\x7fELF\x02\x01\x01',3,247,1,base,64,0,3,64,56,1,0,0,0)
            +struct.pack('<IIQQQQQQ',1,1,120,base,base,len(code),len(code),8)+code)
