"""Python backend for Crust.

Function modules are translated function-by-function with checked u64
arithmetic; the emitted code must agree with compiler.interp on every
input (differential tests enforce this).

Policy modules emit the policy as data plus a self-contained runtime
that reproduces core.py's step/evaluate/recheck semantics on plain
dicts, producing byte-identical receipts (same canonical digests).
"""
from . import ast_nodes as A
from .ir import PROFILES

_RUNTIME = '''
class CrustTrap(Exception):
    """A Crust runtime trap (checked arithmetic, trap(), assert())."""


U64_MAX = 18446744073709551615


def __crust_add(a, b):
    r = a + b
    if r > U64_MAX:
        raise CrustTrap("u64 overflow/underflow")
    return r


def __crust_sub(a, b):
    r = a - b
    if r < 0:
        raise CrustTrap("u64 overflow/underflow")
    return r


def __crust_mul(a, b):
    r = a * b
    if r > U64_MAX:
        raise CrustTrap("u64 overflow/underflow")
    return r


def __crust_div(a, b):
    if b == 0:
        raise CrustTrap("division by zero")
    return a // b


def __crust_mod(a, b):
    if b == 0:
        raise CrustTrap("division by zero")
    return a % b


def __crust_bitnot(a):
    return (~a) & U64_MAX


def __crust_bitand(a, b):
    return (a & b) & U64_MAX


def __crust_bitor(a, b):
    return (a | b) & U64_MAX


def __crust_bitxor(a, b):
    return (a ^ b) & U64_MAX


def __crust_muldiv(a, b, d, ceil=False):
    if d == 0:
        raise CrustTrap("division by zero")
    q, r = divmod(a * b, d)
    q += bool(r) and ceil
    if q > U64_MAX:
        raise CrustTrap("u64 overflow/underflow")
    return q


def __crust_trap(msg):
    raise CrustTrap(msg)


def __crust_assert(cond):
    if not cond:
        raise CrustTrap("assertion failed")
    return True
'''

_POLICY_RUNTIME = '''
import hashlib as _hashlib
import json as _json

PROFILES = __PROFILES__


def _digest(value):
    return _hashlib.sha256(_json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("ascii")).hexdigest()


def _validate_fixture(target, evidence):
    profile = PROFILES.get(target)
    if profile is None:
        return False
    return (evidence["target"] == target and evidence["asset"] == profile["asset"]
            and evidence["evidence_kind"] == profile["evidence"])


def _step(quote, evidence, used, target, mode):
    if mode != "fixture":
        raise NotImplementedError("Live adapters are disabled")
    if not _validate_fixture(target, evidence):
        return used, "invalid_evidence"
    if not PROFILES[target]["executes"]:
        return used, "interface_only"
    if (quote["request"], quote["recipient"], POLICY_AMOUNT) != (
            evidence["request"], evidence["recipient"], evidence["amount"]):
        return used, "quote_mismatch"
    key = (target, evidence["receipt_id"])
    if key in used:
        return used, "already_consumed"
    return tuple(sorted((*used, key))), "accepted"


def evaluate(quote, evidence, used=(), target="solana.edgenet", mode="fixture"):
    """Mirror of core.evaluate for this policy, on plain dicts.

    quote: {"request", "recipient"}; evidence: {"target", "receipt_id",
    "request", "recipient", "asset", "amount" (int atoms), "evidence_kind"};
    used: tuple of (target, receipt_id) pairs. Returns (used, receipt)."""
    used = tuple(tuple(k) for k in used)
    next_used, verdict = _step(quote, evidence, used, target, mode)
    policy = {"name": POLICY_NAME, "amount": {"atoms": POLICY_AMOUNT}}
    q = {"request": quote["request"], "recipient": quote["recipient"]}
    e = {"target": evidence["target"], "receipt_id": evidence["receipt_id"],
         "request": evidence["request"], "recipient": evidence["recipient"],
         "asset": evidence["asset"], "amount": {"atoms": evidence["amount"]},
         "evidence_kind": evidence["evidence_kind"]}
    receipt = {"schema": "crust/verification-receipt/v1", "mode": "fixture",
               "target": target, "verdict": verdict,
               "claim": "crust-fixture-transition/v1",
               "policy_sha256": _digest(policy), "quote_sha256": _digest(q),
               "evidence_sha256": _digest(e),
               "pre_state_sha256": _digest({"used": [list(k) for k in used]}),
               "post_state_sha256": _digest({"used": [list(k) for k in next_used]}),
               "kernel_proof": "not_attached", "chain_anchor": "none"}
    return next_used, receipt


def recheck(receipt, quote, evidence, used=(), target="solana.edgenet"):
    """Mirror of core.recheck: reproduce the receipt, compare whole."""
    _, expected = evaluate(quote, evidence, used, target)
    return type(receipt) is dict and receipt == expected
'''


class _Gen:
    def __init__(self):
        self.lines = []
        self.indent = 0
        self.counter = 0

    def fresh(self):
        self.counter += 1
        return f"__crust_t{self.counter}"

    def emit(self, text):
        self.lines.append("    " * self.indent + text)

    # -- functions -----------------------------------------------------------
    def gen_fn(self, fn: A.FnDecl):
        params = ", ".join(name for name, _ in fn.params)
        self.emit(f"def {fn.name}({params}):")
        self.indent += 1
        for name, typ in fn.params:
            if typ.startswith("[u8;"):
                self.emit(f"{name} = __crust_bytes({name}, {int(typ[4:-1])})")
        tail = self._block(fn.body)
        if tail is not None:
            self.emit(f"return {tail}")
        self.indent -= 1
        self.lines.append("")

    def _block(self, block: A.Block):
        """Emit statements; return the tail expression string or None."""
        for stmt in block.stmts:
            if isinstance(stmt, A.Let):
                expr = self._expr(stmt.expr)
                self.emit(f"{stmt.name} = {expr}")
            elif isinstance(stmt, A.Return):
                expr = self._expr(stmt.expr)
                self.emit(f"return {expr}")
                return None
            elif isinstance(stmt, A.ExprStmt):
                expr = self._expr(stmt.expr)
                self.emit(expr)
        if block.tail is not None:
            return self._expr(block.tail)
        return None

    # -- expressions -----------------------------------------------------------
    def _expr(self, node) -> str:
        if isinstance(node, A.ByteArray):
            return f"__crust_bytes(({', '.join(self._expr(x) for x in node.items)},), {len(node.items)})"
        if isinstance(node, A.ByteIndex):
            return f"__crust_byte_index({self._expr(node.array)}, {self._expr(node.index)})"
        if isinstance(node, A.IntLit):
            return repr(node.value)
        if isinstance(node, A.StrLit):
            return repr(node.value)
        if isinstance(node, A.BoolLit):
            return "True" if node.value else "False"
        if isinstance(node, A.Ident):
            return "U64_MAX" if node.name == "U64_MAX" else node.name
        if isinstance(node, A.Unary):
            if node.op == "~":
                return f"__crust_bitnot({self._expr(node.expr)})"
            return f"(not {self._expr(node.expr)})"
        if isinstance(node, A.BinOp):
            left = self._expr(node.left)
            right = self._expr(node.right)
            if node.op == "&&":
                return f"({left} and {right})"
            if node.op == "||":
                return f"({left} or {right})"
            helper = {"+" : "__crust_add", "-": "__crust_sub", "*": "__crust_mul",
                      "/": "__crust_div", "%": "__crust_mod",
                      "&": "__crust_bitand", "|": "__crust_bitor", "^": "__crust_bitxor"}[node.op]
            return f"{helper}({left}, {right})"
        if isinstance(node, A.Compare):
            parts = [self._expr(node.first)]
            for op, rhs in node.ops:
                parts.append(op)
                parts.append(self._expr(rhs))
            return "(" + " ".join(parts) + ")"
        if isinstance(node, A.Call):
            args = ", ".join(self._expr(a) for a in node.args)
            if node.name == "trap":
                return f"__crust_trap({args})"
            if node.name == "assert":
                return f"__crust_assert({args})"
            if node.name in ("muldiv", "ceildiv"):
                return f"__crust_muldiv({args}, ceil={node.name == 'ceildiv'})"
            return f"{node.name}({args})"
        if isinstance(node, A.If):
            return self._if(node)
        if isinstance(node, A.Match):
            return self._match(node)
        raise TypeError(f"cannot generate {type(node).__name__}")  # pragma: no cover

    def _if(self, node: A.If) -> str:
        tmp = self.fresh()
        cond = self._expr(node.cond)
        self.emit(f"{tmp} = None")
        self.emit(f"if {cond}:")
        self.indent += 1
        tail = self._block(node.then)
        if tail is not None:
            self.emit(f"{tmp} = {tail}")
        self.indent -= 1
        if node.otherwise is None:
            return tmp
        self.emit("else:")
        self.indent += 1
        if isinstance(node.otherwise, A.Block):
            tail = self._block(node.otherwise)
        else:
            tail = self._expr(node.otherwise)
        if tail is not None:
            self.emit(f"{tmp} = {tail}")
        self.indent -= 1
        return tmp

    def _match(self, node: A.Match) -> str:
        tmp = self.fresh()
        scrut = self.fresh()
        matched = self.fresh()
        value = self._expr(node.scrut)
        self.emit(f"{scrut} = {value}")
        self.emit(f"{matched} = False")
        for pat, arm_expr in node.arms:
            if pat.kind == "lit":
                cond = f"{scrut} == {pat.value!r}"
            else:  # wildcard or binding match anything not yet matched
                cond = "True"
            self.emit(f"if not {matched} and {cond}:")
            self.indent += 1
            if pat.kind == "binding":
                self.emit(f"{pat.name} = {scrut}")
            arm = self._expr(arm_expr)
            self.emit(f"{tmp} = {arm}")
            self.emit(f"{matched} = True")
            self.indent -= 1
        return tmp


def generate_python(module: A.Module, protections: dict) -> str:
    out = ["# Generated by the Crust compiler (compiler/codegen_py.py).",
           "# Do not edit; regenerate from the .crust source.", ""]
    policies = [i for i in module.items if isinstance(i, A.PolicyDecl)]
    fns = [i for i in module.items if isinstance(i, A.FnDecl)]
    if policies:
        profiles_json = repr(PROFILES)
        for decl in policies:
            out.append(f"POLICY_NAME = {decl.name!r}")
            out.append(f"POLICY_AMOUNT = {decl.amount}")
            out.append(f"POLICY_PROTECTIONS = {protections[decl.name]!r}")
            out.append(_POLICY_RUNTIME.replace("__PROFILES__", profiles_json))
    if fns:
        out.append(_RUNTIME)
        # Keep existing scalar-only generated bytes stable.
        def uses_bytes(node):
            if isinstance(node, (A.ByteArray, A.ByteIndex)):
                return True
            if isinstance(node, A.FnDecl):
                if node.ret_type.startswith("[u8;") or any(t.startswith("[u8;") for _, t in node.params):
                    return True
            if isinstance(node, A.Let) and node.type_ann and node.type_ann.startswith("[u8;"):
                return True
            if isinstance(node, A.Node):
                if node.typ and node.typ.startswith("[u8;"):
                    return True
                return any(uses_bytes(v) for v in vars(node).values())
            if isinstance(node, (list, tuple)):
                return any(uses_bytes(v) for v in node)
            return False
        if any(uses_bytes(f) for f in fns):
            out.append('''
def __crust_bytes(items, size):
    if type(items) not in (tuple, list, bytes) or len(items) != size or any(type(x) is not int or not 0 <= x <= 255 for x in items):
        raise CrustTrap("invalid fixed byte array")
    return tuple(items)

def __crust_byte_index(items, index):
    if type(index) is not int or not 0 <= index < len(items):
        raise CrustTrap("byte index out of bounds")
    return items[index]
''')
        gen = _Gen()
        for fn in fns:
            gen.gen_fn(fn)
        out.extend(gen.lines)
    return "\n".join(out).rstrip() + "\n"
