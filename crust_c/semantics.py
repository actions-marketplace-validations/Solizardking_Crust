"""Interpreter for crust/c-ir/v1.

Unsigned operations wrap at the declared width. Signed overflow, division
by zero, INT_MIN / -1, a shift amount outside [0, width), an out-of-range
signed cast, and an out-of-range buffer index raise Undefined. The
interpreter does not pick an implementation-defined value for those cases.
"""

from .errors import CError
from .frontend import _parse_type_name


MAX_STEPS = 200_000


class Undefined(Exception):
    def __init__(self, kind, line):
        self.kind = kind
        self.line = line
        super().__init__(f"{kind} at line {line}")


class _Return(Exception):
    def __init__(self, value):
        self.value = value


def _mask(width: int) -> int:
    return (1 << width) - 1


def _wrap(value: int, typ) -> int:
    if typ.signed:
        bits = value % (1 << typ.width)
        if bits >= (1 << (typ.width - 1)):
            bits -= 1 << typ.width
        return bits
    return value % (1 << typ.width)


def _tdiv(a: int, b: int) -> int:
    """Integer division truncated toward zero."""
    q = abs(a) // abs(b)
    return -q if (a < 0) ^ (b < 0) else q


class Interpreter:
    def __init__(self, ir: dict):
        self.ir = ir
        self.functions = {fn["name"]: fn for fn in ir["functions"]}
        self.buffers = {buf["name"]: buf for buf in ir["buffers"]}
        self.steps = 0

    def _tick(self, line: int) -> None:
        """Nested loops and call chains are bounded but can still be enormous."""
        self.steps += 1
        if self.steps > MAX_STEPS:
            raise CError(f"evaluation needs more than {MAX_STEPS} steps", line, 1)

    def run(self, name: str, args: dict) -> int:
        fn = self.functions.get(name)
        if fn is None:
            raise CError(f"no function {name}", 1, 1)
        if set(args) != {p["name"] for p in fn["params"]}:
            raise CError(f"argument names do not match {name}", fn["line"], 1)
        env = {}
        for param in fn["params"]:
            typ = _parse_type_name(param["type"])
            value = int(args[param["name"]])
            if not typ.contains(value):
                raise CError(
                    f"argument {param['name']}={value} is outside {typ.name}",
                    param["line"], 1)
            env[param["name"]] = value
        try:
            self._stmts(fn, fn["body"], env, depth=0)
        except _Return as ret:
            return ret.value
        raise Undefined("missing_return", fn["line"])

    def _stmts(self, fn, body, env, depth: int) -> None:
        for stmt in body:
            self._stmt(fn, stmt, env, depth)

    def _stmt(self, fn, stmt, env, depth: int) -> None:
        kind = stmt["kind"]
        if kind == "decl":
            if "init" in stmt:
                env[stmt["name"]] = self._expr(fn, stmt["init"], env, depth)
            return
        if kind == "assign":
            env[stmt["name"]] = self._expr(fn, stmt["expr"], env, depth)
            return
        if kind == "return":
            raise _Return(self._expr(fn, stmt["expr"], env, depth))
        if kind == "if":
            if self._expr(fn, stmt["cond"], env, depth) != 0:
                self._stmts(fn, stmt["then"], env, depth)
            else:
                self._stmts(fn, stmt["else"], env, depth)
            return
        if kind == "for":
            index = stmt["index"]
            for value in range(stmt["start"], stmt["end"]):
                self._tick(stmt.get("line", 1))
                env[index] = value
                self._stmts(fn, stmt["body"], env, depth)
            env.pop(index, None)
            return
        raise CError(f"unsupported statement {kind}", stmt.get("line", 1), 1)

    def _expr(self, fn, expr, env, depth: int) -> int:
        kind = expr["kind"]
        typ = _parse_type_name(expr["type"])
        line = expr["line"]
        self._tick(line)
        if kind == "lit":
            return int(expr["value"])
        if kind == "var":
            if expr["name"] not in env:
                raise Undefined("uninitialized", line)
            return env[expr["name"]]
        if kind == "unop":
            inner = self._expr(fn, expr["expr"], env, depth)
            if expr["op"] == "lnot":
                return 0 if inner != 0 else 1
            if expr["op"] == "not":
                return _wrap(~inner, typ)
            if expr["op"] == "neg":
                if typ.signed and inner == typ.lo():
                    raise Undefined("signed_overflow", line)
                return _wrap(-inner, typ)
            raise CError(f"unsupported unary {expr['op']}", line, 1)
        if kind == "cast":
            inner = self._expr(fn, expr["expr"], env, depth)
            if typ.signed and not typ.contains(inner):
                raise Undefined("signed_cast", line)
            return _wrap(inner, typ)
        if kind == "binop":
            return self._binop(fn, expr, env, depth)
        if kind == "call":
            if depth > 32:
                raise Undefined("call_depth", line)
            callee = self.functions[expr["name"]]
            child = {}
            for param, arg in zip(callee["params"], expr["args"]):
                child[param["name"]] = self._expr(fn, arg, env, depth)
            try:
                self._stmts(callee, callee["body"], child, depth + 1)
            except _Return as ret:
                return ret.value
            raise Undefined("missing_return", line)
        if kind == "index":
            index = self._expr(fn, expr["index"], env, depth)
            buf = self.buffers[expr["buffer"]]
            if index < 0 or index >= len(buf["values"]):
                raise Undefined("index_bounds", line)
            return buf["values"][index]
        raise CError(f"unsupported expression {kind}", line, 1)

    def _binop(self, fn, expr, env, depth: int) -> int:
        op = expr["op"]
        typ = _parse_type_name(expr["type"])
        line = expr["line"]
        if op in ("land", "lor"):
            left = self._expr(fn, expr["left"], env, depth)
            if op == "land" and left == 0:
                return 0
            if op == "lor" and left != 0:
                return 1
            right = self._expr(fn, expr["right"], env, depth)
            if op == "land":
                return 1 if right != 0 else 0
            return 1 if right != 0 else 0
        left = self._expr(fn, expr["left"], env, depth)
        right = self._expr(fn, expr["right"], env, depth)
        if op in ("lt", "gt", "le", "ge", "eq", "ne"):
            truth = {
                "lt": left < right, "gt": left > right,
                "le": left <= right, "ge": left >= right,
                "eq": left == right, "ne": left != right,
            }[op]
            return 1 if truth else 0
        if op in ("shl", "shr"):
            if right < 0 or right >= _type_width(expr["left"]):
                raise Undefined("shift_width", line)
            if op == "shl":
                raw = left * (1 << right)
                # C11 6.5.7p4: shifting a negative value left is undefined too.
                if typ.signed and (left < 0 or not typ.contains(raw)):
                    raise Undefined("signed_overflow", line)
                return _wrap(raw, typ)
            if typ.signed and left < 0:
                raise Undefined("signed_right_shift", line)
            return left // (1 << right) if left >= 0 else _tdiv(left, 1 << right)
        if op in ("div", "mod"):
            if right == 0:
                raise Undefined("div_by_zero", line)
            if typ.signed and left == typ.lo() and right == -1:
                raise Undefined("signed_overflow", line)
            if typ.signed:
                q = _tdiv(left, right)
                if op == "div":
                    return q
                return left - q * right
            return left // right if op == "div" else left % right
        if op in ("and", "or", "xor"):
            raw = {"and": left & right, "or": left | right, "xor": left ^ right}[op]
            return _wrap(raw, typ)
        if op == "add":
            raw = left + right
        elif op == "sub":
            raw = left - right
        elif op == "mul":
            raw = left * right
        else:
            raise CError(f"unsupported binary operator {op}", line, 1)
        if typ.signed and not typ.contains(raw):
            raise Undefined("signed_overflow", line)
        return _wrap(raw, typ)


def _type_width(expr: dict) -> int:
    return _parse_type_name(expr["type"]).width


def evaluate(ir: dict, name: str, args: dict) -> int:
    return Interpreter(ir).run(name, args)
