"""Native lowering for ordinary straight-line u64 functions.

Reads one exact 48-byte writable output account and 80-byte instruction.
The u64 arguments are the instruction words starting at word zero.
Writes the computed u64 into the first eight bytes; a trap writes nothing.

Expressions are literals, variables, lets, ``muldiv``, ``ceildiv`` and the checked
operators ``+ - * / %``.  Every operator rejects exactly where the Crust
interpreter traps: overflow, underflow and division by zero.  Operands are
kept in registers r2-r9 (r0 is the check scratch); a left operand whose
right-hand side contains a ``muldiv`` call is spilled to the frame, because
the call clobbers r0-r8.

Literals use one instruction.  ``muldiv`` and ``ceildiv`` multiply and divide
inline when the product fits u64; only a wide product calls the 128-bit
helper, from a cold block after the main path.
"""
from . import ast_nodes as A
from .errors import CompileError
from .parser import parse_source
from .typecheck import check_module
from .sbpf_finance_amm import CallAsm
from .sbpf_finance_wide import (
    ADD, ADDI, DIV, EXIT, IX, JEQI, JGT, JLTI, JNEI, LDX, MOD, MOV, MOVI, MUL, OUT, STX, SUB,
    elf, emit_muldiv, prelude,
)

REGS = (2, 3, 4, 5, 6, 7, 8, 9)
LDDW, MULI, DIVI, MODI, JEQ, JA = 0x18, 0x27, 0x37, 0x97, 0x1d, 0x05
U64 = (1 << 64) - 1
IMM_MAX = 0x7fffffff                            # larger immediates would sign-extend


def _small(node):
    """Whether node is a literal usable as a non-negative 32-bit immediate."""
    return isinstance(node, A.IntLit) and node.value <= IMM_MAX


def _registers(node):
    """Registers a call-free expression needs, counted from its destination."""
    if isinstance(node, A.BinOp):
        return max(_registers(node.left), 1 + _registers(node.right))
    return 1


def _calls(node):
    """Whether evaluating node makes an internal call (and so clobbers r0-r8)."""
    if isinstance(node, A.Call):
        return True
    if isinstance(node, A.BinOp):
        return _calls(node.left) or _calls(node.right)
    return False


def compile_wide_expr(source, spill_params=False, cuts=None):
    """Compile one straight-line u64 function to an sBPF ELF.

    Parameters are read from the instruction where they are used (r1 survives
    every emitted call).  ``spill_params`` restores the earlier lowering, which
    first copies every parameter to the frame; it is kept for measurement.
    A list given as ``cuts`` receives (instruction, stack slot) after each let:
    hints for ``verify.wide_expr``, which checks them. The bytes do not change."""
    mod = parse_source(source)
    check_module(mod)
    if len(mod.items) != 1 or not isinstance(mod.items[0], A.FnDecl):
        raise CompileError("sbpf-wide-expr expects one function")
    fn = mod.items[0]
    if fn.ret_type != "u64" or len(fn.params) > 10 or any(t != "u64" for _, t in fn.params):
        raise CompileError("sbpf-wide-expr expects up to ten u64 arguments and a u64 result")
    asm = CallAsm()
    prelude(asm, "reject")
    slots = 0
    env = {}
    cold = []

    def slot():
        nonlocal slots
        slots += 1
        if slots > 62:
            raise CompileError("sbpf-wide-expr exceeds its stack-frame budget")
        return -8 * slots

    def expr(node, dst):
        if isinstance(node, A.Ident) and node.name in env:
            base, off = env[node.name]
            asm.op(LDX, dst, base, off)
        elif isinstance(node, A.IntLit):
            const(dst, node.value)
        elif isinstance(node, A.Ident) and node.name == "U64_MAX":
            asm.op(MOVI, dst, i=-1)
        elif isinstance(node, A.Call) and node.name in ("muldiv", "ceildiv"):
            ratio(node)
            if dst != 6:
                asm.op(MOV, dst, 6)
        elif isinstance(node, A.BinOp) and node.op in "+-*/%" and len(node.op) == 1:
            if dst == REGS[-1]:
                raise CompileError("sbpf-wide-expr expression is nested too deeply", node.line, node.col)
            t = REGS[REGS.index(dst) + 1]
            left, right = node.left, node.right
            if node.op in "+*" and _small(left):
                left, right = right, left
            if _small(right) and right.value:
                expr(left, dst)
                binop_imm(node.op, dst, right.value)
                return
            if _calls(node.right):
                expr(node.left, dst)
                a = slot()
                asm.op(STX, 10, dst, a)
                expr(node.right, dst)
                asm.op(MOV, t, dst)
                asm.op(LDX, dst, 10, a)
            else:
                expr(node.left, dst)
                expr(node.right, t)
            binop(node.op, dst, t)
        else:
            raise CompileError("sbpf-wide-expr supports literals, variables, lets, muldiv and ceildiv calls "
                               "and + - * / %", node.line, node.col)

    def const(dst, value):
        if value <= IMM_MAX:
            asm.op(MOVI, dst, i=value)
        else:
            low, high = value & 0xffffffff, value >> 32
            asm.op(LDDW, dst, i=low - (1 << 32) if low >> 31 else low)
            asm.op(0, i=high - (1 << 32) if high >> 31 else high)

    def ratio(node):
        """r6 = floor or ceiling of a * b / d.  Clobbers r0 and r6-r8 plus the
        registers its arguments need.  All traps share one reject path, so
        argument order is not observable."""
        a, b, d = node.args
        if isinstance(a, A.IntLit) and not isinstance(b, A.IntLit):
            a, b = b, a
        up = node.name == "ceildiv"
        spilled = {}
        for reg, arg in zip((6, 7, 8), (a, b, d)):
            if _calls(arg) or _registers(arg) > 10 - reg:
                expr(arg, 2)
                spilled[reg] = slot()
                asm.op(STX, 10, 2, spilled[reg])
        for reg, arg in zip((6, 7, 8), (a, b, d)):
            if reg not in spilled:
                expr(arg, reg)
        for reg, off in spilled.items():
            asm.op(LDX, reg, 10, off)
        wide, back = asm.fresh("ratio.wide"), asm.fresh("ratio.back")
        # a * b fits u64 iff a <= MAX / b.  b == 0 takes the helper.
        if isinstance(b, A.IntLit) and b.value:
            if b.value > 1:
                const(0, U64 // b.value)
                asm.jmp(JGT, 6, 0, wide)
        else:
            asm.jmp(JEQI, 7, 0, wide, 0)
            asm.op(MOVI, 0, i=-1)
            asm.op(DIV, 0, 7)
            asm.jmp(JGT, 6, 0, wide)
        asm.op(MUL, 6, 7)
        fixed = _small(d) and d.value > 0
        if not (isinstance(d, A.IntLit) and d.value):
            asm.jmp(JEQI, 8, 0, "reject", 0)
        if up:
            asm.op(MOV, 0, 6)
            asm.op(MODI, 0, i=d.value) if fixed else asm.op(MOD, 0, 8)
        asm.op(DIVI, 6, i=d.value) if fixed else asm.op(DIV, 6, 8)
        if up:                                  # a remainder means d > 1, so +1 cannot wrap
            asm.jmp(JEQI, 0, 0, back, 0)
            asm.op(ADDI, 6, i=1)
        asm.label(back)
        cold.append((wide, back, up))

    def emit_cold(wide, back, up):
        asm.label(wide)
        asm.call("muldiv")                      # the VM restores r6-r9 on return
        asm.jmp(JNEI, 5, 0, "reject", 0)
        if up:                                  # exact iff the low words agree: remainder < 2^64
            exact = asm.fresh("ratio.exact")
            asm.op(MUL, 6, 7)
            asm.op(MOV, 7, 0)
            asm.op(MUL, 7, 8)
            asm.jmp(JEQ, 6, 7, exact)
            asm.jmp(JEQI, 0, 0, "reject", -1)
            asm.op(ADDI, 0, i=1)
            asm.label(exact)
        asm.op(MOV, 6, 0)
        asm.jmp(JA, 0, 0, back)

    def binop_imm(op, d, value):
        """The checked operators with a literal in 1..2^31-1 on the right."""
        if op == "+":
            asm.op(ADDI, d, i=value)
            asm.jmp(JLTI, d, 0, "reject", value)
        elif op == "-":
            asm.jmp(JLTI, d, 0, "reject", value)
            asm.op(ADDI, d, i=-value)
        elif op == "*":
            if value > 1:
                const(0, U64 // value)
                asm.jmp(JGT, d, 0, "reject")
                asm.op(MULI, d, i=value)
        else:
            asm.op(DIVI if op == "/" else MODI, d, i=value)

    def binop(op, d, t):
        if op == "+":                                   # wraps iff the sum is below an operand
            asm.op(ADD, d, t)
            asm.jmp(JGT, t, d, "reject")
        elif op == "-":                                 # underflow iff t > d
            asm.jmp(JGT, t, d, "reject")
            asm.op(SUB, d, t)
        elif op == "*":                                 # overflow iff d != 0 and t > MAX / d
            done = asm.fresh("mul")
            asm.jmp(JEQI, d, 0, done, 0)
            asm.op(MOVI, 0, i=-1)
            asm.op(DIV, 0, d)
            asm.jmp(JGT, t, 0, "reject")
            asm.label(done)
            asm.op(MUL, d, t)
        else:                                           # / and %: a zero divisor traps
            asm.jmp(JEQI, t, 0, "reject", 0)
            asm.op(DIV if op == "/" else MOD, d, t)

    for i, (name, _) in enumerate(fn.params):
        if spill_params:
            a = slot()
            asm.op(LDX, 2, 1, IX + 8 + 8 * i)
            asm.op(STX, 10, 2, a)
            env[name] = (10, a)
        else:
            env[name] = (1, IX + 8 + 8 * i)
    for stmt in fn.body.stmts:
        if not isinstance(stmt, A.Let):
            raise CompileError("sbpf-wide-expr expects lets followed by a tail expression")
        expr(stmt.expr, 2)
        a = slot()
        asm.op(STX, 10, 2, a)
        env[stmt.name] = (10, a)
        if cuts is not None:
            cuts.append((len(asm.rows), a))
    if fn.body.tail is None:
        raise CompileError("sbpf-wide-expr expects a tail expression")
    expr(fn.body.tail, 2)
    asm.op(STX, 1, 2, OUT)
    asm.op(MOVI, 0, i=0)
    asm.op(EXIT)
    for block in cold:
        emit_cold(*block)
    asm.label("reject")
    asm.op(MOVI, 0, i=1)
    asm.op(EXIT)
    if asm.calls:                                   # the helper only when something calls it
        asm.label("muldiv")
        emit_muldiv(asm, "muldiv.fail", short=True)
        asm.op(MOV, 0, 6)
        asm.op(MOVI, 5, i=0)
        asm.op(EXIT)
        asm.label("muldiv.fail")
        asm.op(MOVI, 5, i=1)
        asm.op(EXIT)
    return elf(asm.code())
