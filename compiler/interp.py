"""Tree-walking interpreter for Crust function modules.

This is the reference evaluator for the fn layer; the Python backend must
agree with it on every input (differential tests enforce that). u64
arithmetic is checked: overflow, underflow and division by zero trap.
Policy evaluation is NOT reimplemented here — it lives in core.py.
"""
from . import ast_nodes as A
from .parser import parse_source
from .typecheck import U64_MAX, check_module


class CrustTrap(Exception):
    """A Crust runtime trap (checked arithmetic, trap(), assert())."""


class _Return(Exception):
    def __init__(self, value):
        self.value = value


def load_module(source: str):
    module = parse_source(source)
    check_module(module)
    return module


def call(module: A.Module, name: str, *args):
    fns = {item.name: item for item in module.items if isinstance(item, A.FnDecl)}
    if name not in fns:
        raise KeyError(f"no such function: {name}")
    return _call_fn(fns, fns[name], list(args))


def _call_fn(fns, fn, args):
    env = {"U64_MAX": U64_MAX}
    for (pname, ptype), value in zip(fn.params, args):
        if ptype.startswith("[u8;"):
            if type(value) not in (tuple, list, bytes) or len(value) != int(ptype[4:-1]) or any(type(x) is not int or not 0 <= x <= 255 for x in value):
                raise CrustTrap("invalid fixed byte array")
            value = tuple(value)
        env[pname] = value
    try:
        return _block(fns, fn.body, env)
    except _Return as ret:
        return ret.value


def _block(fns, block, env):
    env = dict(env)
    for stmt in block.stmts:
        if isinstance(stmt, A.Let):
            env[stmt.name] = _expr(fns, stmt.expr, env)
        elif isinstance(stmt, A.Return):
            raise _Return(_expr(fns, stmt.expr, env))
        elif isinstance(stmt, A.ExprStmt):
            _expr(fns, stmt.expr, env)
    if block.tail is not None:
        return _expr(fns, block.tail, env)
    return None


def _checked(value):
    if not (0 <= value <= U64_MAX):
        raise CrustTrap("u64 overflow/underflow")
    return value


def _expr(fns, node, env):
    if isinstance(node, A.ByteArray):
        items = tuple(_expr(fns, x, env) for x in node.items)
        if any(type(x) is not int or not 0 <= x <= 255 for x in items):
            raise CrustTrap("invalid fixed byte array")
        return items
    if isinstance(node, A.ByteIndex):
        items = _expr(fns, node.array, env)
        index = _expr(fns, node.index, env)
        if type(index) is not int or not 0 <= index < len(items):
            raise CrustTrap("byte index out of bounds")
        return items[index]
    if isinstance(node, A.IntLit):
        return node.value
    if isinstance(node, A.StrLit):
        return node.value
    if isinstance(node, A.BoolLit):
        return node.value
    if isinstance(node, A.Ident):
        return env[node.name]
    if isinstance(node, A.Unary):
        if node.op == "~":
            return (~_expr(fns, node.expr, env)) & ((1 << 64) - 1)
        return not _expr(fns, node.expr, env)
    if isinstance(node, A.BinOp):
        if node.op == "&&":
            return bool(_expr(fns, node.left, env)) and bool(_expr(fns, node.right, env))
        if node.op == "||":
            return bool(_expr(fns, node.left, env)) or bool(_expr(fns, node.right, env))
        left = _expr(fns, node.left, env)
        right = _expr(fns, node.right, env)
        if node.op == "+":
            return _checked(left + right)
        if node.op == "-":
            return _checked(left - right)
        if node.op == "*":
            return _checked(left * right)
        if node.op == "&":
            return left & right
        if node.op == "|":
            return left | right
        if node.op == "^":
            return left ^ right
        if node.op == "/":
            if right == 0:
                raise CrustTrap("division by zero")
            return left // right
        if node.op == "%":
            if right == 0:
                raise CrustTrap("division by zero")
            return left % right
        raise AssertionError(node.op)  # pragma: no cover
    if isinstance(node, A.Compare):
        prev = _expr(fns, node.first, env)
        for op, rhs in node.ops:
            cur = _expr(fns, rhs, env)
            ok = {"==": prev == cur, "!=": prev != cur, "<": prev < cur,
                  "<=": prev <= cur, ">": prev > cur, ">=": prev >= cur}[op]
            if not ok:
                return False
            prev = cur
        return True
    if isinstance(node, A.If):
        if _expr(fns, node.cond, env):
            return _block(fns, node.then, env)
        if node.otherwise is None:
            return None
        if isinstance(node.otherwise, A.Block):
            return _block(fns, node.otherwise, env)
        return _expr(fns, node.otherwise, env)
    if isinstance(node, A.Match):
        scrut = _expr(fns, node.scrut, env)
        for pat, arm_expr in node.arms:
            if pat.kind == "wildcard":
                return _expr(fns, arm_expr, env)
            if pat.kind == "binding":
                inner = dict(env)
                inner[pat.name] = scrut
                return _expr(fns, arm_expr, inner)
            if type(pat.value) is type(scrut) and pat.value == scrut:
                return _expr(fns, arm_expr, env)
        raise CrustTrap("non-exhaustive match at runtime")  # unreachable post-check
    if isinstance(node, A.Call):
        if node.name == "trap":
            raise CrustTrap(_expr(fns, node.args[0], env))
        if node.name == "assert":
            if not _expr(fns, node.args[0], env):
                raise CrustTrap("assertion failed")
            return True
        args = [_expr(fns, a, env) for a in node.args]
        if node.name in ("muldiv", "ceildiv"):
            a, b, d = args
            if not d:
                raise CrustTrap("division by zero")
            q, r = divmod(a * b, d)
            q += bool(r) and node.name == "ceildiv"
            if q > U64_MAX:
                raise CrustTrap("u64 overflow/underflow")
            return q
        return _call_fn(fns, fns[node.name], args)
    raise AssertionError(type(node).__name__)  # pragma: no cover
