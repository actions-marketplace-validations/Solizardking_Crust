"""Source-driven draft AMM kernels with a fixed Solana ABI adapter."""
from . import ast_nodes as A
from .errors import CompileError
from .parser import parse_source
from .typecheck import check_module
from .sbpf_finance_wide import (LDX, LDXB, STX, ADD, ADDI, SUB, MUL, DIV, MOD,
                                AND, LSH, LSHI, RSH, RSHI, MOV, MOVI, OR, JA,
                                JEQI, JNEI, JNE, JGT, JGE, EXIT)
from .sbpf_finance_amm import CallAsm, JEQ, JLT, JLE

LDDW = 0x18
JSLT = 0xC5
MULI, DIVI = 0x27, 0x37

# Discriminators and error codes (mirror of native/draft_amm_reference.py).
INIT = 7219264073434610652
SWAP_X_FOR_Y = 17307000065081790255
SWAP_Y_FOR_X = 1376161705249209404

ERR_SHAPE = 1
ERR_NO_LIQUIDITY = 6002

OUT = 96
IX = 10368
TAG = IX + 8          # 10376
ARG1 = IX + 16        # 10384
ARG2 = IX + 24        # 10392
PROG_ID = IX + 32     # 10400
KIND, XOFF, YOFF = OUT, OUT + 8, OUT + 16   # 96, 104, 112


def _signed32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v >= (1 << 31) else v


def _load64(asm, reg, value):
    """reg = value (full 64-bit). Uses mov32 when the value fits, else lddw."""
    value &= (1 << 64) - 1
    if value <= 0x7FFFFFFF:
        asm.op(MOVI, reg, i=value)
        return
    asm.op(LDDW, reg, i=_signed32(value))
    asm.op(0, i=_signed32(value >> 32))


class Expressions:
    """Inline a bounded, checked subset of the typed Crust expression AST.

    r1 is the ABI input pointer. Expressions return in r0; live operands
    are spilled while compiling siblings and inlined call arguments.
    """

    def __init__(self, asm, functions):
        self.asm, self.functions = asm, functions
        self.depth = 3  # ABI scratch at -8, -16, -24
        self.r0_name = None

    def slot(self):
        self.depth += 1
        if self.depth > 64:
            raise CompileError("draft AMM expression exceeds stack budget")
        return -8 * self.depth

    def fail(self, node):
        raise CompileError("unsupported draft AMM expression", node.line, node.col)

    def call(self, name, args, scope, active=()):
        a = self.asm
        if name == "muldiv":
            # Exact split: floor(x*b/d) = floor(x/d)*b + floor((x%d)*b/d).
            # b <= d bounds the result by x; d <= 2^31 bounds the low product.
            if (isinstance(args[1], A.IntLit) and isinstance(args[2], A.IntLit)
                    and 0 <= args[1].value <= args[2].value <= 0x7fffffff
                    and args[2].value != 0):
                self.expr(args[0], scope, active)
                b, d = args[1].value, args[2].value
                # When x*b fits in u64, one mul and one div are exact.
                # Otherwise fall back to the split that never overflows.
                slow, done = a.fresh("md.ksplit"), a.fresh("md.kdone")
                if b == 0:
                    a.op(MOVI, 0, i=0)
                    return
                limit = ((1 << 64) - 1) // b
                _load64(a, 2, limit)
                a.jmp(JGT, 0, 2, slow)
                a.op(MULI, 0, i=b)
                a.op(DIVI, 0, i=d)
                a.jmp(JA, 0, 0, done)
                a.label(slow)
                a.op(MOVI, 3, i=b); a.op(MOVI, 4, i=d)
                a.op(MOV, 2, 0); a.op(DIV, 2, 4); a.op(MUL, 2, 3)
                a.op(MOD, 0, 4); a.op(MUL, 0, 3); a.op(DIV, 0, 4); a.op(ADD, 0, 2)
                a.label(done)
                return
            def has_muldiv(node):
                if isinstance(node, A.Call) and node.name == "muldiv":
                    return True
                if isinstance(node, A.Call):
                    return any(has_muldiv(arg) for arg in node.args)
                if isinstance(node, A.BinOp):
                    return has_muldiv(node.left) or has_muldiv(node.right)
                if isinstance(node, A.Compare):
                    return has_muldiv(node.first) or any(has_muldiv(r) for _, r in node.ops)
                if isinstance(node, A.If):
                    return (has_muldiv(node.cond) or has_muldiv(node.then.tail)
                            or has_muldiv(node.otherwise.tail))
                return False

            if not any(has_muldiv(arg) for arg in args):
                # Evaluate straight-line args into r6/r7/r8 with no stack traffic.
                for reg, arg in zip((6, 7, 8), args):
                    if isinstance(arg, A.Ident) and arg.name in scope:
                        if self.r0_name == arg.name:
                            a.op(MOV, reg, 0)
                        else:
                            loc = scope[arg.name]
                            if loc[0] == "reg":
                                a.op(MOV, reg, loc[1])
                            else:
                                a.op(LDX, reg, *loc)
                    else:
                        self.expr(arg, scope, active)
                        a.op(MOV, reg, 0)
            else:
                slots = []
                for arg in args:
                    if isinstance(arg, A.Ident) and arg.name in scope:
                        slots.append(scope[arg.name])
                    else:
                        self.expr(arg, scope, active)
                        slots.append((10, self.slot()))
                        a.op(STX, 10, 0, slots[-1][1])
                for reg, loc in zip((6, 7, 8), slots):
                    a.op(LDX, reg, *loc)
            slow_full, done = a.fresh("md.slow"), a.fresh("md.fast.done")
            slow_a, slow_b = a.fresh("md.slowa"), a.fresh("md.slowb")
            fit32 = a.fresh("md.fit32")
            fit64_a, fit64_b = a.fresh("md.fit64a"), a.fresh("md.fit64b")
            a.jmp(JEQI, 8, 0, "arithmetic_error", 0)
            # 32-bit factors: wrapping mul is exact, then one div64.
            a.op(MOV, 0, 6); a.op(OR, 0, 7); a.op(RSHI, 0, i=32)
            a.jmp(JEQI, 0, 0, fit32, 0)
            # Wider factors still take the 64-bit path when a*b < 2^64.
            # Both high halves set implies a*b >= 2^64.
            a.op(MOV, 0, 6); a.op(RSHI, 0, i=32)
            a.jmp(JEQI, 0, 0, fit64_a, 0)
            a.op(MOV, 0, 7); a.op(RSHI, 0, i=32)
            a.jmp(JNEI, 0, 0, slow_full, 0)
            a.jmp(JA, 0, 0, fit64_b)

            def emit_fit64(wide):
                # Exact product test: b == 0 or (a * b) / b == a.
                zero_b, have = a.fresh("md.zerob"), a.fresh("md.have")
                a.jmp(JEQI, 7, 0, zero_b, 0)
                a.op(MOV, 0, 6); a.op(MUL, 0, 7)
                a.op(MOV, 2, 0); a.op(DIV, 2, 7)
                a.jmp(JNE, 2, 6, wide)
                a.jmp(JA, 0, 0, have)
                a.label(zero_b); a.op(MOVI, 0, i=0)
                a.label(have); a.op(DIV, 0, 8)
                a.jmp(JA, 0, 0, done)

            a.label(fit64_a)
            emit_fit64(slow_a)
            a.label(fit64_b)
            emit_fit64(slow_b)
            a.label(fit32)
            a.op(MOV, 0, 6); a.op(MUL, 0, 7); a.op(DIV, 0, 8)
            a.jmp(JA, 0, 0, done)
            # One high half clear: form the 128-bit product from two 32x64
            # multiplies, then share the same exact divider as the full path.
            wide = a.fresh("md.wide")
            a.label(slow_a)
            _emit_wide_product(a, "a32")
            a.jmp(JA, 0, 0, wide)
            a.label(slow_b)
            _emit_wide_product(a, "b32")
            a.jmp(JA, 0, 0, wide)
            a.label(slow_full)
            _emit_wide_product(a, "full")
            a.label(wide)
            emit_draft_divide(a, "arithmetic_error")
            a.op(MOV, 0, 6)
            a.label(done)
            return
        if name in active or name not in self.functions or len(active) >= 16:
            raise CompileError(f"unsupported draft AMM call: {name}")
        fn = self.functions[name]
        if fn.body.tail is None or len(args) != len(fn.params):
            self.fail(fn)
        local = {}
        for (param, _), arg in zip(fn.params, args):
            if isinstance(arg, A.Ident) and arg.name in scope:
                local[param] = scope[arg.name]
            else:
                self.expr(arg, scope, active)
                local[param] = (10, self.slot())
                a.op(STX, 10, 0, local[param][1])
        active = (*active, name)
        for stmt in fn.body.stmts:
            if not isinstance(stmt, A.Let):
                self.fail(stmt)
            self.expr(stmt.expr, local, active)
            local[stmt.name] = (10, self.slot())
            a.op(STX, 10, 0, local[stmt.name][1])
            self.r0_name = stmt.name
        self.expr(fn.body.tail, local, active)

    def expr(self, e, scope, active):
        depth = self.depth
        self.lower(e, scope, active)
        self.depth = depth
        if isinstance(e, A.Ident):
            self.r0_name = e.name
        else:
            self.r0_name = None

    def lower(self, e, scope, active):
        a, error = self.asm, "arithmetic_error"
        if isinstance(e, A.Ident):
            if e.name in scope:
                if self.r0_name == e.name:
                    return
                loc = scope[e.name]
                if loc[0] == "reg":
                    a.op(MOV, 0, loc[1])
                else:
                    a.op(LDX, 0, *loc)
            elif e.name == "U64_MAX":
                _load64(a, 0, (1 << 64) - 1)
            else:
                self.fail(e)
        elif isinstance(e, (A.IntLit, A.BoolLit)):
            value = int(e.value)
            if 0 <= value <= 0x7fffffff:
                a.op(MOVI, 0, i=value)
            else:
                _load64(a, 0, value)
        elif isinstance(e, A.Call):
            self.call(e.name, e.args, scope, active)
        elif isinstance(e, A.BinOp) and e.op in ("&&", "||"):
            done = a.fresh("logic.done")
            self.expr(e.left, scope, active)
            a.jmp(JEQI if e.op == "&&" else JNEI, 0, 0, done, 0)
            self.expr(e.right, scope, active)
            a.label(done)
        elif isinstance(e, A.If) and isinstance(e.otherwise, A.Block):
            no, done = a.fresh("if.no"), a.fresh("if.done")
            self.jump_false(e.cond, scope, active, no)
            for block, label in ((e.then, no), (e.otherwise, done)):
                if block.stmts or block.tail is None:
                    self.fail(block)
                self.expr(block.tail, scope, active)
                if label == no:
                    a.jmp(JA, 0, 0, done)
                a.label(label)
        elif isinstance(e, A.Compare) and len(e.ops) == 1:
            op, right = e.ops[0]
            self.pair(e.first, right, scope, active)
            yes, done = a.fresh("cmp.yes"), a.fresh("cmp.done")
            a.jmp({"==": JEQ, "!=": JNE, "<": JLT, "<=": JLE, ">": JGT, ">=": JGE}[op], 2, 0, yes)
            a.op(MOVI, 0, i=0)
            a.jmp(JA, 0, 0, done)
            a.label(yes); a.op(MOVI, 0, i=1); a.label(done)
        elif isinstance(e, A.BinOp) and e.op in ("+", "-", "*", "/"):
            self.pair(e.left, e.right, scope, active)
            if e.op == "+":
                a.op(ADD, 0, 2)
                a.jmp(JLT, 0, 2, error)
            elif e.op == "-":
                a.jmp(JLT, 2, 0, error)
                a.op(SUB, 2, 0); a.op(MOV, 0, 2)
            elif e.op == "*":
                a.op(MOV, 6, 2); a.op(MOV, 7, 0); a.op(MOVI, 8, i=1)
                a.call("md"); a.jmp(JNEI, 5, 0, error, 0)
            else:
                a.jmp(JEQI, 0, 0, error, 0)
                a.op(DIV, 2, 0); a.op(MOV, 0, 2)
        else:
            self.fail(e)

    def jump_false(self, e, scope, active, label):
        a = self.asm
        if isinstance(e, A.BinOp) and e.op == "&&":
            self.jump_false(e.left, scope, active, label)
            self.jump_false(e.right, scope, active, label)
        elif isinstance(e, A.BinOp) and e.op == "||":
            rhs, yes = a.fresh("or.rhs"), a.fresh("or.yes")
            self.jump_false(e.left, scope, active, rhs)
            a.jmp(JA, 0, 0, yes)
            a.label(rhs)
            self.jump_false(e.right, scope, active, label)
            a.label(yes)
        elif isinstance(e, A.Compare) and len(e.ops) == 1:
            op, right = e.ops[0]
            if op in ("==", "!=") and isinstance(right, A.IntLit) and right.value <= 0x7fffffff:
                if (isinstance(e.first, A.Ident) and e.first.name in scope
                        and scope[e.first.name][0] == "reg"):
                    a.jmp(JNEI if op == "==" else JEQI, scope[e.first.name][1], 0, label, right.value)
                else:
                    self.expr(e.first, scope, active)
                    a.jmp(JNEI if op == "==" else JEQI, 0, 0, label, right.value)
            else:
                depth = self.depth
                self.pair(e.first, right, scope, active)
                a.jmp({"==": JNE, "!=": JEQ, "<": JGE, "<=": JGT, ">": JLE, ">=": JLT}[op], 2, 0, label)
                self.depth = depth
        else:
            self.expr(e, scope, active)
            a.jmp(JEQI, 0, 0, label, 0)

    def guard(self, name, locations):
        """Lower an error-code function as branches to ``ret``.

        Success falls through. A nonzero literal error jumps to ``ret`` with
        that code in r0. The source function still decides the conditions.
        """
        fn = self.functions[name]
        if fn.body.tail is None or len(locations) != len(fn.params):
            self.fail(fn)
        scope = {param: loc for (param, _), loc in zip(fn.params, locations)}
        self.guard_expr(fn.body.tail, scope)

    def guard_expr(self, e, scope):
        a = self.asm
        if isinstance(e, A.If) and isinstance(e.otherwise, A.Block):
            if e.then.stmts or e.then.tail is None or e.otherwise.stmts:
                self.fail(e)
            otherwise = a.fresh("guard.else")
            self.jump_false(e.cond, scope, (), otherwise)
            self.guard_expr(e.then.tail, scope)
            a.label(otherwise)
            self.guard_expr(e.otherwise.tail, scope)
            return
        if isinstance(e, (A.IntLit, A.BoolLit)) and int(e.value) == 0:
            return
        self.expr(e, scope, ())
        a.jmp(JNEI, 0, 0, "ret", 0)

    def pair(self, left, right, scope, active):
        if isinstance(left, A.Ident) and left.name in scope:
            self.expr(right, scope, active)
            loc = scope[left.name]
            if loc[0] == "reg":
                self.asm.op(MOV, 2, loc[1])
            else:
                self.asm.op(LDX, 2, *loc)
            return
        self.expr(left, scope, active)
        slot = self.slot()
        self.asm.op(STX, 10, 0, slot)
        self.expr(right, scope, active)
        self.asm.op(LDX, 2, 10, slot)


def _knuth_tail_reg(asm, result):
    """Knuth two-digit divide with vn0 in r8 (no stack spill)."""
    op, jmp, L = asm.op, asm.jmp, asm.fresh
    l1, l2, d2, e2, f1, x1, f2, done = (L(n) for n in ("kn.l1", "kn.l2", "kn.d2", "kn.e2",
                                                       "kn.f1", "kn.x1", "kn.f2", "kn.done"))
    op(MOV, 6, 5); op(RSHI, 6, i=32); op(AND, 5, 4)
    op(MOV, 7, 9); op(DIV, 7, 3); op(MOV, 2, 9); op(MOD, 2, 3)
    asm.label(l1)
    jmp(JGT, 7, 4, f1)
    op(MOV, 9, 2); op(LSHI, 9, i=32); op(OR, 9, 6)
    op(MOV, 0, 8); op(MUL, 0, 7); jmp(JGT, 0, 9, f1)
    op(SUB, 9, 0)
    asm.label(d2)
    op(LSHI, 7, i=32)
    op(MOV, 6, 9); op(DIV, 6, 3); op(MOV, 2, 9); op(MOD, 2, 3)
    asm.label(l2)
    jmp(JGT, 6, 4, f2)
    op(MOV, 9, 2); op(LSHI, 9, i=32); op(OR, 9, 5)
    op(MOV, 0, 8); op(MUL, 0, 6); jmp(JGT, 0, 9, f2)
    asm.label(e2)
    op(ADD, 7, 6); result(7); jmp(JA, 0, 0, done)
    asm.label(f1)
    op(ADDI, 7, i=-1); op(ADD, 2, 3); jmp(JGT, 2, 4, x1); jmp(JA, 0, 0, l1)
    asm.label(x1)
    op(MOV, 9, 2); op(LSHI, 9, i=32); op(OR, 9, 6)
    op(MOV, 0, 8); op(MUL, 0, 7); op(SUB, 9, 0); jmp(JA, 0, 0, d2)
    asm.label(f2)
    op(ADDI, 6, i=-1); op(ADD, 2, 3); jmp(JGT, 2, 4, e2); jmp(JA, 0, 0, l2)
    asm.label(done)


def _emit_wide_product(asm, product):
    """r9:r5 = r6 * r7 as a 128-bit product. r4 holds 2^32-1 afterwards.

    ``product`` is ``full``, ``a32`` (r6 < 2^32) or ``b32`` (r7 < 2^32).
    The half-width forms are exact because each 32x64 partial product fits
    in u64: hi:lo = p1*2^32 + p0.
    """
    op, jmp = asm.op, asm.jmp
    op(MOVI, 4, i=-1); op(RSHI, 4, i=32)
    if product == "full":
        op(MOV, 2, 6); op(AND, 2, 4); op(MOV, 3, 6); op(RSHI, 3, i=32)
        op(MOV, 0, 7); op(AND, 0, 4); op(MOV, 9, 7); op(RSHI, 9, i=32)
        op(MOV, 5, 6); op(MUL, 5, 7)
        op(MOV, 6, 2); op(MUL, 6, 0); op(RSHI, 6, i=32)
        op(MUL, 0, 3); op(ADD, 0, 6)
        op(MOV, 6, 0); op(AND, 6, 4); op(RSHI, 0, i=32)
        op(MUL, 2, 9); op(ADD, 2, 6); op(RSHI, 2, i=32)
        op(MUL, 9, 3); op(ADD, 9, 0); op(ADD, 9, 2)
        return
    if product == "a32":
        op(MOV, 0, 7); op(AND, 0, 4)
        op(MOV, 9, 7); op(RSHI, 9, i=32)
        op(MOV, 5, 6); op(MUL, 5, 0)
        op(MOV, 2, 6); op(MUL, 2, 9)
    elif product == "b32":
        op(MOV, 0, 6); op(AND, 0, 4)
        op(MOV, 9, 6); op(RSHI, 9, i=32)
        op(MOV, 5, 7); op(MUL, 5, 0)
        op(MOV, 2, 7); op(MUL, 2, 9)
    else:
        raise ValueError(f"unknown draft muldiv product {product}")
    op(MOV, 9, 2); op(RSHI, 9, i=32)
    op(LSHI, 2, i=32)
    op(ADD, 5, 2)
    nocarry = asm.fresh("md.nocarry")
    jmp(JGE, 5, 2, nocarry)
    op(ADDI, 9, i=1)
    asm.label(nocarry)


def emit_draft_divide(asm, reject):
    """Divide the 128-bit product r9:r5 by r8. Result in r6.

    ``r4`` must already hold 2^32-1. Rejects a quotient that does not fit u64.
    """
    op, jmp = asm.op, asm.jmp
    done, wide, top = asm.fresh("md.done"), asm.fresh("md.wide"), asm.fresh("md.top")
    op(MOV, 2, 8)
    jmp(JNEI, 9, 0, wide, 0)
    op(DIV, 5, 2); op(MOV, 6, 5); jmp(JA, 0, 0, done)
    asm.label(wide)
    jmp(JGE, 9, 2, reject)
    big = asm.fresh("md.big")
    jmp(JGT, 2, 4, big)
    op(LSHI, 9, i=32); op(MOV, 0, 5); op(RSHI, 0, i=32); op(OR, 9, 0)
    op(MOV, 6, 9); op(DIV, 6, 2); op(MOD, 9, 2)
    op(LSHI, 9, i=32); op(AND, 5, 4); op(OR, 9, 5); op(DIV, 9, 2)
    op(LSHI, 6, i=32); op(ADD, 6, 9); jmp(JA, 0, 0, done)
    asm.label(big)
    jmp(JSLT, 2, 0, top, 0)
    op(MOVI, 8, i=0)
    for k in (16, 8, 4, 2, 1):
        nxt = asm.fresh("nz")
        op(MOV, 0, 2); op(RSHI, 0, i=64 - k); jmp(JNEI, 0, 0, nxt, 0)
        op(LSHI, 2, i=k); op(ADDI, 8, i=k)
        asm.label(nxt)
    op(MOVI, 0, i=64); op(SUB, 0, 8)
    op(MOV, 7, 5); op(RSH, 7, 0)
    op(LSH, 9, 8); op(OR, 9, 7); op(LSH, 5, 8)
    asm.label(top)
    op(MOV, 3, 2); op(RSHI, 3, i=32)
    op(MOV, 8, 2); op(AND, 8, 4)
    _knuth_tail_reg(asm, lambda r: op(MOV, 6, r))
    asm.label(done)


def emit_draft_muldiv(asm, reject, nonzero=False, product="full"):
    """Exact floor(r6 * r7 / r8) for the draft AMM helper.

    Result in r6. Rejects r8 == 0 or a quotient that does not fit u64.
    Clobbers r0 and r2-r9. Does not spill to the stack.
    ``product`` selects the 128-bit multiply; the divider is shared.
    """
    if not nonzero:
        asm.jmp(JEQI, 8, 0, reject, 0)
    _emit_wide_product(asm, product)
    emit_draft_divide(asm, reject)


def _image(functions):
    asm = CallAsm()
    op, jmp = asm.op, asm.jmp
    op(LDX, 2, 1, 0); jmp(JNEI, 2, 0, "reject_shape", 1)
    op(LDXB, 2, 1, 10); jmp(JNEI, 2, 0, "reject_shape", 1)
    op(LDX, 2, 1, 88); jmp(JNEI, 2, 0, "reject_shape", 24)
    op(LDX, 2, 1, IX); jmp(JNEI, 2, 0, "reject_shape", 24)
    for j in range(0, 32, 8):
        op(LDX, 2, 1, 48+j); op(LDX, 3, 1, PROG_ID+j)
        jmp(JNE, 2, 3, "reject_shape")

    op(LDX, 2, 1, TAG)
    for tag, label in ((INIT, "init"), (SWAP_X_FOR_Y, "xy"), (SWAP_Y_FOR_X, "yx")):
        _load64(asm, 3, tag); jmp(JEQ, 2, 3, label)
    # Discriminators are 64-bit; lddw keeps each compare to two slots / 1 CU.
    jmp(JA, 0, 0, "arithmetic_error")

    def emit(name, *locations):
        scope = {f"a{i}": loc for i, loc in enumerate(locations)}
        args = [A.Ident(name=k) for k in scope]
        Expressions(asm, functions).call(name, args, scope)

    def guard(name, *locations):
        Expressions(asm, functions).guard(name, locations)

    def abi(*offsets):
        return [(1, off) for off in offsets]

    asm.label("init")
    emit("init_error", *abi(KIND, ARG1, ARG2))
    jmp(JNEI, 0, 0, "ret")
    for f, slot in (("init_kind", -8), ("init_x", -16), ("init_y", -24)):
        emit(f, *abi(ARG1, ARG2))
        op(STX, 10, 0, slot)
    for off, slot in ((KIND, -8), (XOFF, -16), (YOFF, -24)):
        op(LDX, 0, 10, slot); op(STX, 1, 0, off)
    op(MOVI, 0, i=0); op(EXIT)

    for label, rin, rout in (("xy", XOFF, YOFF), ("yx", YOFF, XOFF)):
        asm.label(label)
        guard("swap_pre_error", *abi(KIND, ARG1))
        emit("quote", *abi(rin, rout, ARG1))
        op(MOV, 9, 0)
        guard("swap_quote_error", ("reg", 9), *abi(rout, ARG2))
        emit("next_in", *abi(rin, ARG1)); op(MOV, 8, 0)
        emit("next_out", (1, rout), ("reg", 9))
        op(STX, 1, 8, rin); op(STX, 1, 0, rout)
        op(MOVI, 0, i=0); op(EXIT)

    asm.label("reject_shape"); op(MOVI, 0, i=ERR_SHAPE); op(EXIT)
    asm.label("arithmetic_error"); op(MOVI, 0, i=ERR_NO_LIQUIDITY)
    asm.label("ret"); op(EXIT)
    asm.label("md")
    emit_draft_muldiv(asm, "md.fail")
    op(MOV, 0, 6); op(MOVI, 5, i=0); op(EXIT)
    asm.label("md.fail"); op(MOVI, 5, i=1); op(EXIT)

    _drop_unread_spills(asm)
    from .sbpf_finance_wide import elf
    return elf(asm.code())


def _drop_unread_spills(asm):
    """Remove stores to frame slots that nothing loads."""
    read = {o for c, d, s, o, _i in asm.rows if c == LDX and s == 10}
    labeled = set(asm.labels.values())
    new_rows, mapping = [], []
    for i, row in enumerate(asm.rows):
        mapping.append(len(new_rows))
        c, d, _s, o, _imm = row
        if c == STX and d == 10 and o not in read and i not in labeled:
            continue
        new_rows.append(row)
    mapping.append(len(new_rows))

    def remap(idx):
        return mapping[idx] if idx < len(mapping) else len(new_rows)

    asm.rows = new_rows
    asm.labels = {name: remap(idx) for name, idx in asm.labels.items()}
    asm.jumps = [(remap(k), name) for k, name in asm.jumps]
    asm.calls = [(remap(k), name) for k, name in asm.calls]


def compile_draft_amm(source):
    """Lower Crust kernels into the fixed 0tx sBPF ABI adapter."""
    module = parse_source(source)
    check_module(module)
    functions = {it.name: it for it in module.items if isinstance(it, A.FnDecl)}
    signatures = {"init_error": 3, "init_kind": 2, "init_x": 2, "init_y": 2,
                  "swap_pre_error": 2, "quote": 3, "swap_quote_error": 3,
                  "next_in": 2, "next_out": 2}
    for name, arity in signatures.items():
        fn = functions.get(name)
        if fn is None or [t for _, t in fn.params] != ["u64"] * arity or fn.ret_type != "u64":
            raise CompileError(f"draft AMM expects {name} with {arity} u64 inputs and u64 result")
    return _image(functions)
