"""The Crust SDK sandbox evaluator: executes crust/ir/v1 pure functions.

Ported from the standalone Crust Sandbox prototype (sandbox/evaluator.py,
milestones 1-2), which was differential-verified against this repository's
reference interpreter (130 cases, 0 disagreements). The fuel, depth and
memory accounting rules below are the prototype's, unchanged, so resource
figures are comparable across both.


Semantics mirror the Crust reference interpreter (compiler/interp.py in the
toolchain): u64 arithmetic is checked (overflow, underflow and division by
zero are traps, never wraparound), && and || short-circuit, chained
comparisons must hold at every step, blocks introduce scopes, and the
builtins are the constant U64_MAX, trap(str) -> never, assert(bool) -> bool,
and the checked 128-bit ratios muldiv(u64, u64, u64) -> u64 and
ceildiv(u64, u64, u64) -> u64. There are no loops in Crust; recursion is the
only repetition, which is what the depth limit bounds.

On top of the reference semantics the sandbox adds the resource discipline
that is its reason to exist:

* Fuel: every expression node evaluated and every statement executed costs
  exactly 1 fuel, charged before the work is done. A call node costs 1 plus
  whatever its body costs. The total for a run is a pure function of the IR
  and the inputs, so fuel figures are reproducible to the unit.
* Depth: nested user-function calls are counted; exceeding max_depth is a
  deterministic DepthLimit error.
* Memory: live values are accounted in abstract units. A u64 or bool value
  costs 1 unit; a string costs 1 + len(value) units. Bindings (parameters,
  let bindings, match bindings, and the per-frame U64_MAX constant) charge
  on creation and release when their scope exits. The peak live total is
  reported; exceeding the cap is a deterministic MemoryLimit error. These
  are language-level, in-process accounts -- NOT an OS memory limit and NOT
  an isolation boundary (see README).
* No ambient authority: the evaluator exposes no filesystem, network,
  environment, clock, randomness or credential access, and the IR has no
  construct that names any. A call to any name that is not a function
  declared in the module (or the builtins trap/assert/muldiv/ceildiv) is an
  UnboundName error.

All failures are SandboxError with a stable kind and code; host Python
exceptions never leak out of run_module.
"""
import sys

from .errors import SandboxError
from .irload import U64_MAX, validate_module

__all__ = ["Evaluator", "run_module", "U64_MAX"]

_BUILTIN_CONSTS = {"U64_MAX": U64_MAX}


def _category(value):
    """The Crust type of a runtime value, or None for non-Crust values.

    bool is checked before int because Python bool is a subclass of int;
    in Crust they are distinct types and True is not the u64 1.
    """
    if type(value) is bool:
        return "bool"
    if type(value) is int:
        return "u64"
    if type(value) is str:
        return "str"
    return None


def _value_cost(value):
    if type(value) is str:
        return 1 + len(value)
    return 1


def _check_u64(value, what):
    if _category(value) != "u64":
        raise SandboxError(
            "TypeMismatch", f"{what} must be u64, found {_category(value)}")
    if not (0 <= value <= U64_MAX):
        raise SandboxError(
            "TypeMismatch", f"{what} = {value} is outside the u64 range")
    return value


def _check_typed(value, type_name, what):
    if _category(value) != type_name:
        raise SandboxError(
            "TypeMismatch",
            f"{what} must be {type_name}, found {_category(value)}")
    if type_name == "u64":
        _check_u64(value, what)
    return value


class _ReturnSignal(Exception):
    def __init__(self, value):
        self.value = value


class Evaluator:
    """Executes one validated IR module under fixed limits."""

    def __init__(self, module, *, fuel=100_000, memory=10_000, max_depth=100):
        validate_module(module)
        self.module = module
        self.fns = {f["name"]: f for f in module["functions"]}
        self.fuel_limit = fuel
        self.memory_limit = memory
        self.max_depth_limit = max_depth
        # Run statistics (reset per top-level call).
        self.fuel_used = 0
        self.live = 0
        self.memory_peak = 0
        self.depth = 0
        self.depth_peak = 0
        self._scopes = []       # list[dict[str, value]]
        self._scope_costs = []  # list[int], parallel to _scopes

    # -- resource accounting ------------------------------------------------
    def _charge_fuel(self):
        self.fuel_used += 1
        if self.fuel_used > self.fuel_limit:
            raise SandboxError(
                "FuelExhausted",
                f"fuel limit {self.fuel_limit} exhausted")

    def _push_scope(self):
        self._scopes.append({})
        self._scope_costs.append(0)

    def _pop_scope(self):
        self.live -= self._scope_costs.pop()
        self._scopes.pop()

    def _bind(self, name, value):
        cost = _value_cost(value)
        scope = self._scopes[-1]
        if name in scope:  # rebinding in the same scope releases the old value
            old = _value_cost(scope[name])
            self.live -= old
            self._scope_costs[-1] -= old
        if self.live + cost > self.memory_limit:
            raise SandboxError(
                "MemoryLimit",
                f"memory limit {self.memory_limit} units would be exceeded "
                f"by binding {name!r}")
        scope[name] = value
        self._scope_costs[-1] += cost
        self.live += cost
        if self.live > self.memory_peak:
            self.memory_peak = self.live

    def _lookup(self, name):
        for scope in reversed(self._scopes):
            if name in scope:
                return scope[name]
        raise SandboxError("UnboundName", f"unbound name {name!r}")

    # -- entry point ----------------------------------------------------------
    def call(self, function, args):
        """Validate typed I/O and run one function. Returns its value.

        Raises SandboxError on any failure. Statistics for the run are left
        on the instance (fuel_used, memory_peak, depth_peak).
        """
        fn = self.fns.get(function)
        if fn is None:
            raise SandboxError(
                "UnboundName", f"no function named {function!r} in this module")
        params = fn["params"]
        if len(args) != len(params):
            raise SandboxError(
                "TypeMismatch",
                f"{function} expects {len(params)} argument(s), "
                f"found {len(args)}")
        for value, param in zip(args, params):
            _check_typed(value, param["type"],
                         f"argument {param['name']!r} of {function}")
        result = self._call_fn(fn, list(args))
        _check_typed(result, fn["returns"], f"return value of {function}")
        return result

    # -- execution ------------------------------------------------------------
    def _call_fn(self, fn, args):
        if self.depth >= self.max_depth_limit:
            raise SandboxError(
                "DepthLimit",
                f"call depth limit {self.max_depth_limit} exceeded")
        self.depth += 1
        if self.depth > self.depth_peak:
            self.depth_peak = self.depth
        self._push_scope()
        try:
            for name, value in _BUILTIN_CONSTS.items():
                self._bind(name, value)
            for param, value in zip(fn["params"], args):
                self._bind(param["name"], value)
            try:
                return self._block(fn["body"])
            except _ReturnSignal as ret:
                return ret.value
        finally:
            self._pop_scope()
            self.depth -= 1

    def _block(self, block):
        self._push_scope()
        try:
            for stmt in block["stmts"]:
                self._charge_fuel()
                kind = stmt["kind"]
                if kind == "let":
                    self._bind(stmt["name"], self._expr(stmt["expr"]))
                elif kind == "return":
                    raise _ReturnSignal(self._expr(stmt["expr"]))
                else:  # expr statement: value discarded
                    self._expr(stmt["expr"])
            tail = block.get("tail")
            if tail is not None:
                return self._expr(tail)
            return None
        finally:
            self._pop_scope()

    def _expr(self, node):
        self._charge_fuel()
        kind = node["kind"]
        if kind == "int" or kind == "str" or kind == "bool":
            return node["value"]
        if kind == "ident":
            return self._lookup(node["name"])
        if kind == "unary":  # only "!" survives validation
            operand = self._expr(node["expr"])
            if _category(operand) != "bool":
                raise SandboxError(
                    "TypeMismatch",
                    f"'!' requires bool, found {_category(operand)}")
            return not operand
        if kind == "binop":
            return self._binop(node)
        if kind == "compare":
            return self._compare(node)
        if kind == "if":
            cond = self._expr(node["cond"])
            if _category(cond) != "bool":
                raise SandboxError(
                    "TypeMismatch",
                    f"if condition must be bool, found {_category(cond)}")
            if cond:
                return self._block(node["then"])
            otherwise = node.get("else")
            if otherwise is None:
                return None
            if otherwise.get("kind") == "block":
                return self._block(otherwise)
            return self._expr(otherwise)
        if kind == "match":
            return self._match(node)
        if kind == "call":
            return self._call(node)
        raise SandboxError(  # pragma: no cover - validation rejects these
            "UnsupportedConstruct", f"unsupported expression kind {kind!r}")

    def _binop(self, node):
        op = node["op"]
        if op == "&&" or op == "||":
            left = self._expr(node["left"])
            if _category(left) != "bool":
                raise SandboxError(
                    "TypeMismatch",
                    f"'{op}' requires bool operands, found {_category(left)}")
            if op == "&&" and not left:
                return False
            if op == "||" and left:
                return True
            right = self._expr(node["right"])
            if _category(right) != "bool":
                raise SandboxError(
                    "TypeMismatch",
                    f"'{op}' requires bool operands, found {_category(right)}")
            return right
        left = _check_u64(self._expr(node["left"]), f"left operand of '{op}'")
        right = _check_u64(self._expr(node["right"]),
                           f"right operand of '{op}'")
        if op == "+":
            result = left + right
            if result > U64_MAX:
                raise SandboxError(
                    "ArithmeticOverflow", f"{left} + {right} overflows u64")
            return result
        if op == "-":
            result = left - right
            if result < 0:
                raise SandboxError(
                    "ArithmeticUnderflow", f"{left} - {right} underflows u64")
            return result
        if op == "*":
            result = left * right
            if result > U64_MAX:
                raise SandboxError(
                    "ArithmeticOverflow", f"{left} * {right} overflows u64")
            return result
        if op == "/" or op == "%":
            if right == 0:
                raise SandboxError("DivByZero", f"division by zero: {left} {op} 0")
            return left // right if op == "/" else left % right
        raise SandboxError(  # pragma: no cover - validation rejects these
            "UnsupportedConstruct", f"unsupported binop {op!r}")

    def _compare(self, node):
        prev = self._expr(node["first"])
        for entry in node["ops"]:
            op = entry["op"]
            cur = self._expr(entry["rhs"])
            if op in ("==", "!="):
                if _category(prev) != _category(cur):
                    raise SandboxError(
                        "TypeMismatch",
                        f"'{op}' requires operands of the same type, found "
                        f"{_category(prev)} and {_category(cur)}")
                ok = prev == cur if op == "==" else prev != cur
            else:
                _check_u64(prev, f"left operand of '{op}'")
                _check_u64(cur, f"right operand of '{op}'")
                ok = {"<": prev < cur, "<=": prev <= cur,
                      ">": prev > cur, ">=": prev >= cur}[op]
            if not ok:
                return False
            prev = cur
        return True

    def _match(self, node):
        scrut = self._expr(node["scrut"])
        for arm in node["arms"]:
            pat = arm["pattern"]
            pkind = pat["kind"]
            if pkind == "wildcard":
                return self._expr(arm["expr"])
            if pkind == "binding":
                self._push_scope()
                try:
                    self._bind(pat["name"], scrut)
                    return self._expr(arm["expr"])
                finally:
                    self._pop_scope()
            # literal pattern: type category must match exactly (True != 1)
            value = pat.get("value")
            if _category(value) == _category(scrut) and value == scrut:
                return self._expr(arm["expr"])
        raise SandboxError(
            "NonExhaustiveMatch", "no match arm matched the scrutinee")

    def _call(self, node):
        name = node["name"]
        args = node["args"]
        if name == "trap":
            if len(args) != 1:
                raise SandboxError(
                    "TypeMismatch", f"trap expects 1 argument, found {len(args)}")
            message = self._expr(args[0])
            if _category(message) != "str":
                raise SandboxError(
                    "TypeMismatch",
                    f"trap argument must be str, found {_category(message)}")
            raise SandboxError("Trap", message)
        if name == "assert":
            if len(args) != 1:
                raise SandboxError(
                    "TypeMismatch",
                    f"assert expects 1 argument, found {len(args)}")
            cond = self._expr(args[0])
            if _category(cond) != "bool":
                raise SandboxError(
                    "TypeMismatch",
                    f"assert argument must be bool, found {_category(cond)}")
            if not cond:
                raise SandboxError("AssertionFailed", "assertion failed")
            return True
        if name in ("muldiv", "ceildiv"):
            if len(args) != 3:
                raise SandboxError(
                    "TypeMismatch",
                    f"{name} expects 3 argument(s), found {len(args)}")
            a = _check_u64(self._expr(args[0]), f"argument 0 of {name}")
            b = _check_u64(self._expr(args[1]), f"argument 1 of {name}")
            d = _check_u64(self._expr(args[2]), f"argument 2 of {name}")
            if d == 0:
                raise SandboxError("DivByZero", f"division by zero: {name}")
            # Match compiler/interp.py: full product, floor or ceil, then
            # reject a quotient that does not fit u64.
            q, r = divmod(a * b, d)
            if name == "ceildiv" and r:
                q += 1
            if q > U64_MAX:
                raise SandboxError(
                    "ArithmeticOverflow",
                    f"{name}({a}, {b}, {d}) overflows u64")
            return q
        fn = self.fns.get(name)
        if fn is None:
            raise SandboxError(
                "UnboundName",
                f"call to unknown function {name!r}: the sandbox exposes no "
                f"builtins beyond trap/assert/muldiv/ceildiv and the module's "
                f"own functions")
        if len(args) != len(fn["params"]):
            raise SandboxError(
                "TypeMismatch",
                f"{name} expects {len(fn['params'])} argument(s), "
                f"found {len(args)}")
        values = [self._expr(arg) for arg in args]
        for value, param in zip(values, fn["params"]):
            _check_typed(value, param["type"],
                         f"argument {param['name']!r} of {name}")
        return self._call_fn(fn, values)


def run_module(module, function, args, *, fuel=100_000, memory=10_000,
               max_depth=100):
    """Run one function of an IR module under the given limits.

    Returns (value, stats) where stats has fuel_used, memory_peak and
    depth_peak. Raises SandboxError on any failure; statistics are attached
    to the exception as .stats so receipts can be built for failed runs too.
    """
    evaluator = Evaluator(module, fuel=fuel, memory=memory,
                          max_depth=max_depth)
    # The evaluator is itself recursive (a few Python frames per Crust call
    # plus expression nesting). Raise the interpreter ceiling well above
    # what the configured Crust limits can reach, so the deterministic
    # Crust-level limits always fire first; restore it afterwards.
    old_limit = sys.getrecursionlimit()
    needed = max(old_limit, 4 * max_depth + 4096)

    def stats():
        return {"fuel_used": evaluator.fuel_used,
                "memory_peak": evaluator.memory_peak,
                "depth_peak": evaluator.depth_peak}

    try:
        if needed > old_limit:
            sys.setrecursionlimit(needed)
        try:
            value = evaluator.call(function, list(args))
        except RecursionError:
            raise SandboxError(
                "DepthLimit", "host recursion ceiling reached") from None
    except SandboxError as err:
        err.stats = stats()
        raise
    finally:
        if needed > old_limit:
            sys.setrecursionlimit(old_limit)
    return value, stats()
