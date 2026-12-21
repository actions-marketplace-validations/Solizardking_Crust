"""Native lowering for ordinary straight-line u64 functions.

Reads one exact 48-byte writable output account and 80-byte instruction.
The u64 arguments are the instruction words starting at word zero.
Writes the computed u64 into the first eight bytes; a trap writes nothing.

Expressions are literals, variables, lets, ``muldiv`` and the checked
operators ``+ - * / %``.  Every operator rejects exactly where the Crust
interpreter traps: overflow, underflow and division by zero.  Operands are
kept in registers r2-r9 (r0 is the check scratch); a left operand whose
right-hand side contains a ``muldiv`` call is spilled to the frame, because
the call clobbers r0-r8.
"""
from . import ast_nodes as A
from .errors import CompileError
from .parser import parse_source
from .typecheck import check_module
from .sbpf_finance_amm import CallAsm
from .sbpf_finance_wide import (
    ADD, ADDI, DIV, EXIT, IX, JEQI, JGT, JNEI, LDX, LSHI, MOD, MOV, MOVI, MUL, OUT, STX, SUB,
    elf, emit_muldiv, prelude,
)

REGS = (2, 3, 4, 5, 6, 7, 8, 9)


def _calls(node):
    """Whether evaluating node makes an internal call (and so clobbers r0-r8)."""
    if isinstance(node, A.Call):
        return True
    if isinstance(node, A.BinOp):
        return _calls(node.left) or _calls(node.right)
    return False


def compile_wide_expr(source, spill_params=False):
    """Compile one straight-line u64 function to an sBPF ELF.

    Parameters are read from the instruction where they are used (r1 survives
    every emitted call).  ``spill_params`` restores the earlier lowering, which
    first copies every parameter to the frame; it is kept for measurement."""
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
            words = [(node.value >> i) & 0xffff for i in (48, 32, 16, 0)]
            asm.op(MOVI, dst, i=words[0])
            for word in words[1:]:
                asm.op(LSHI, dst, i=16)
                if word:
                    asm.op(ADDI, dst, i=word)
        elif isinstance(node, A.Ident) and node.name == "U64_MAX":
            asm.op(MOVI, dst, i=-1)
        elif isinstance(node, A.Call) and node.name == "muldiv":
            args = []
            for arg in node.args:
                expr(arg, 2)
                a = slot()
                asm.op(STX, 10, 2, a)
                args.append(a)
            for reg, a in zip((6, 7, 8), args):
                asm.op(LDX, reg, 10, a)
            asm.call("muldiv")
            if dst != 0:
                asm.op(MOV, dst, 0)
            asm.jmp(JNEI, 5, 0, "reject", 0)
        elif isinstance(node, A.BinOp) and node.op in "+-*/%" and len(node.op) == 1:
            if dst == REGS[-1]:
                raise CompileError("sbpf-wide-expr expression is nested too deeply", node.line, node.col)
            t = REGS[REGS.index(dst) + 1]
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
            raise CompileError("sbpf-wide-expr supports literals, variables, lets, muldiv calls "
                               "and + - * / %", node.line, node.col)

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
    if fn.body.tail is None:
        raise CompileError("sbpf-wide-expr expects a tail expression")
    expr(fn.body.tail, 2)
    asm.op(STX, 1, 2, OUT)
    asm.op(MOVI, 0, i=0)
    asm.op(EXIT)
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
