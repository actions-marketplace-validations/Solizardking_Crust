"""Type checker for Crust.

Types: u64, bool, str, plus the internal 'never' type of trap().
Policy declarations are validated against exactly the rules of the P0
grammar (crust.py) plus the adapters.negotiate() selection gate that
crust.parse()/core.lower() apply: an unrepresentable or unselectable
protection request is a compile error, never a downgrade.
"""
from . import ast_nodes as A
from .errors import CompileError
from .lexer import P0_RESERVED

U64_MAX = 2 ** 64 - 1
TYPES = {"u64", "bool", "str"}
BUILTIN_CONSTS = {"U64_MAX": "u64"}
BUILTIN_FNS = {"trap": (["str"], "never"), "assert": (["bool"], "bool"),
               "muldiv": (["u64"] * 3, "u64"), "ceildiv": (["u64"] * 3, "u64")}


def _err(node, msg):
    raise CompileError(msg, getattr(node, "line", None), getattr(node, "col", None))


# ---------------------------------------------------------------- policies
def check_policy(decl: A.PolicyDecl) -> dict:
    """Validate a policy declaration; return its normalized protection dict."""
    if decl.name in P0_RESERVED:
        _err(decl, f"policy name {decl.name!r} is reserved by the P0 grammar")
    if len(decl.name) > 64 or not decl.name.isidentifier() or decl.name != decl.name.lower():
        _err(decl, f"invalid policy name {decl.name!r}")
    if decl.chain != "solana.edgenet":
        _err(decl, f"unsupported chain {decl.chain!r} (P0 grammar admits solana.edgenet only)")
    if decl.asset != "sol":
        _err(decl, f"unsupported asset {decl.asset!r} (P0 grammar admits sol only)")
    if decl.amount_raw.startswith("0") or len(decl.amount_raw) > 20:
        _err(decl, f"invalid amount literal {decl.amount_raw!r}")
    if not (1 <= decl.amount <= U64_MAX):
        _err(decl, f"amount {decl.amount} out of range (expected positive u64)")
    if decl.recipient != "quote":
        _err(decl, f"unsupported recipient {decl.recipient!r} (expected quote)")
    if decl.finality != "finalized":
        _err(decl, f"unsupported finality {decl.finality!r} (expected finalized)")
    if decl.pq_signature not in ("none", "pq_required"):
        _err(decl, f"unknown pq_signature value {decl.pq_signature!r}")
    if decl.encryption not in ("none", "aead_required", "pq_aead_required"):
        _err(decl, f"unknown encryption value {decl.encryption!r}")
    if decl.boundary not in ("public_fixture", "isolated"):
        _err(decl, f"unknown boundary value {decl.boundary!r}")
    if decl.bind != "request":
        _err(decl, f"unsupported bind target {decl.bind!r} (expected request)")
    protections = {
        "target": "solana.edgenet", "mode": "fixture",
        "finality": "solana_finalized", "pq_signature": decl.pq_signature,
        "encryption": decl.encryption, "boundary": decl.boundary,
    }
    _negotiate_gate(decl, protections)
    return protections


def _negotiate_gate(decl, protections):
    """Apply adapters.negotiate() exactly; fall back to its decision table
    (INTEROP.md: the only selectable combination) if adapters is not
    importable from here."""
    try:
        import adapters
    except ImportError:
        selectable = (protections["pq_signature"] == "none"
                      and protections["encryption"] == "none"
                      and protections["boundary"] == "public_fixture")
        if not selectable:
            _err(decl, "unsupported protection: request is not selectable "
                       "(only solana.edgenet fixture with no PQ signature, no "
                       "encryption and a public fixture boundary is enabled)")
        return
    request = adapters.AdapterRequest(
        adapters.Target.SOLANA_EDGENET, adapters.Mode.FIXTURE,
        adapters.FinalityRequirement(adapters.Finality.SOLANA_FINALIZED),
        adapters.PqSignature(protections["pq_signature"]),
        adapters.Encryption(protections["encryption"]),
        adapters.Boundary(protections["boundary"]))
    try:
        adapters.negotiate(request)
    except adapters.UnsupportedProtection as exc:
        _err(decl, f"unsupported protection: {exc}")


# ---------------------------------------------------------------- functions
class _FnChecker:
    def __init__(self, signatures):
        self.signatures = signatures  # name -> ([param types], ret type)

    def check_fn(self, fn: A.FnDecl):
        env = dict(BUILTIN_CONSTS)
        for pname, ptype in fn.params:
            if pname in env:
                _err(fn, f"duplicate parameter name {pname!r}")
            env[pname] = ptype
        self._check_block(fn.body, env, fn.ret_type, fn)

    def _check_block(self, block, env, ret_type, fn):
        env = dict(env)
        for stmt in block.stmts:
            if isinstance(stmt, A.Let):
                t = self._expr(stmt.expr, env, fn)
                if stmt.type_ann is not None and t not in (stmt.type_ann, "never"):
                    _err(stmt, f"let {stmt.name!r} annotated {stmt.type_ann} "
                               f"but expression has type {t}")
                if stmt.name in env:
                    _err(stmt, f"duplicate binding {stmt.name!r} in this scope")
                env[stmt.name] = stmt.type_ann or t
            elif isinstance(stmt, A.Return):
                t = self._expr(stmt.expr, env, fn)
                if t not in (ret_type, "never"):
                    _err(stmt, f"return type {t} does not match declared "
                               f"return type {ret_type} of fn {fn.name!r}")
            elif isinstance(stmt, A.ExprStmt):
                self._expr(stmt.expr, env, fn)
            else:  # pragma: no cover
                _err(stmt, "unknown statement")
        if block.tail is not None:
            t = self._expr(block.tail, env, fn)
            if t not in (ret_type, "never"):
                _err(block.tail, f"final expression has type {t}, expected "
                                 f"{ret_type} for fn {fn.name!r}")
        elif ret_type != "never":
            # A block with no tail must end in an explicit return on all paths;
            # conservatively require a Return statement.
            if not any(isinstance(s, A.Return) for s in block.stmts):
                _err(block, f"fn {fn.name!r} may end without returning {ret_type}")

    def _expr(self, node, env, fn):
        t = self._expr_inner(node, env, fn)
        node.typ = t
        return t

    def _expr_inner(self, node, env, fn):
        if isinstance(node, A.ByteArray):
            for item in node.items:
                if self._expr(item, env, fn) != "u64":
                    _err(item, "byte array elements must be u64 expressions")
                if isinstance(item, A.IntLit) and item.value > 255:
                    _err(item, "byte literal must be 0..255")
            return f"[u8;{len(node.items)}]"
        if isinstance(node, A.ByteIndex):
            typ = self._expr(node.array, env, fn)
            if not typ.startswith("[u8;"):
                _err(node, "indexing requires a fixed byte array")
            if self._expr(node.index, env, fn) != "u64":
                _err(node, "byte index must be u64")
            size = int(typ[4:-1])
            if isinstance(node.index, A.IntLit) and node.index.value >= size:
                _err(node, "literal byte index out of bounds")
            return "u64"
        if isinstance(node, A.IntLit):
            if not (0 <= node.value <= U64_MAX):
                _err(node, f"integer literal {node.raw} does not fit u64")
            return "u64"
        if isinstance(node, A.StrLit):
            return "str"
        if isinstance(node, A.BoolLit):
            return "bool"
        if isinstance(node, A.Ident):
            if node.name not in env:
                _err(node, f"unknown identifier {node.name!r}")
            return env[node.name]
        if isinstance(node, A.Unary):
            t = self._expr(node.expr, env, fn)
            if node.op == "~":
                if t != "u64":
                    _err(node, f"'~' requires u64, found {t}")
                return "u64"
            if t != "bool":
                _err(node, f"'!' requires bool, found {t}")
            return "bool"
        if isinstance(node, A.BinOp):
            lt = self._expr(node.left, env, fn)
            rt = self._expr(node.right, env, fn)
            if node.op in ("&&", "||"):
                if lt != "bool" or rt != "bool":
                    _err(node, f"'{node.op}' requires bool operands, "
                               f"found {lt} and {rt}")
                return "bool"
            if lt != "u64" or rt != "u64":
                _err(node, f"'{node.op}' requires u64 operands, found {lt} and {rt}")
            return "u64"
        if isinstance(node, A.Compare):
            base = self._expr(node.first, env, fn)
            for op, rhs in node.ops:
                rt = self._expr(rhs, env, fn)
                if op in ("==", "!="):
                    if base != rt and "never" not in (base, rt):
                        _err(node, f"'{op}' requires operands of the same type, "
                                   f"found {base} and {rt}")
                else:
                    if base != "u64" or rt != "u64":
                        _err(node, f"'{op}' requires u64 operands, "
                                   f"found {base} and {rt}")
                base = rt
            return "bool"
        if isinstance(node, A.If):
            ct = self._expr(node.cond, env, fn)
            if ct != "bool":
                _err(node.cond, f"if condition must be bool, found {ct}")
            if node.otherwise is None:
                # An if without else is only allowed as a statement whose
                # then-block diverges (ends in return): it is never-typed.
                then_t = self._block_type(node.then, env, fn)
                if then_t != "never":
                    _err(node, "if expression requires an else branch "
                               "(only a statement-position if whose block "
                               "returns may omit else)")
                return "never"
            then_t = self._block_type(node.then, env, fn)
            else_t = self._block_type(node.otherwise, env, fn) \
                if isinstance(node.otherwise, A.Block) else self._expr(node.otherwise, env, fn)
            if then_t != else_t and "never" not in (then_t, else_t):
                _err(node, f"if branches have different types: {then_t} and {else_t}")
            return then_t if then_t != "never" else else_t
        if isinstance(node, A.Match):
            st = self._expr(node.scrut, env, fn)
            result = None
            exhaustive = False
            seen_literals = set()
            for pat, arm_expr in node.arms:
                arm_env = dict(env)
                if pat.kind == "lit":
                    lit_t = "u64" if type(pat.value) is int else \
                        "str" if type(pat.value) is str else "bool"
                    if lit_t != st:
                        _err(pat, f"match pattern has type {lit_t}, "
                                  f"scrutinee has type {st}")
                    key = (lit_t, pat.value)
                    if key in seen_literals:
                        _err(pat, "duplicate match pattern")
                    seen_literals.add(key)
                elif pat.kind == "binding":
                    if pat.name in arm_env:
                        _err(pat, f"match binding {pat.name!r} shadows an existing name")
                    arm_env[pat.name] = st
                    exhaustive = True
                else:  # wildcard
                    exhaustive = True
                at = self._expr(arm_expr, arm_env, fn)
                if result is None:
                    result = at
                elif at != result and "never" not in (at, result):
                    _err(arm_expr, f"match arm has type {at}, expected {result}")
                elif at != "never":
                    result = at
            if not exhaustive:
                _err(node, "non-exhaustive match: add a wildcard '_' or binding arm")
            return result
        if isinstance(node, A.Call):
            if node.name in BUILTIN_FNS:
                param_types, ret = BUILTIN_FNS[node.name]
            elif node.name in self.signatures:
                param_types, ret = self.signatures[node.name]
            else:
                _err(node, f"unknown function {node.name!r}")
            if len(node.args) != len(param_types):
                _err(node, f"{node.name} expects {len(param_types)} argument(s), "
                           f"found {len(node.args)}")
            for arg, want in zip(node.args, param_types):
                got = self._expr(arg, env, fn)
                if got not in (want, "never"):
                    _err(arg, f"argument to {node.name} has type {got}, expected {want}")
            return ret
        _err(node, f"unsupported expression {type(node).__name__}")  # pragma: no cover

    def _block_type(self, block, env, fn):
        """Type of a block used as an if-branch: its tail expression type,
        or 'never' if it ends in return/trap on all paths (approximation:
        last statement is a Return)."""
        inner = dict(env)
        for stmt in block.stmts:
            if isinstance(stmt, A.Let):
                t = self._expr(stmt.expr, inner, fn)
                if stmt.type_ann is not None and t not in (stmt.type_ann, "never"):
                    _err(stmt, f"let {stmt.name!r} annotated {stmt.type_ann} "
                               f"but expression has type {t}")
                inner[stmt.name] = stmt.type_ann or t
            elif isinstance(stmt, A.Return):
                t = self._expr(stmt.expr, inner, fn)
                if t not in (fn.ret_type, "never"):
                    _err(stmt, f"return type {t} does not match declared "
                               f"return type {fn.ret_type} of fn {fn.name!r}")
                return "never"
            else:
                self._expr(stmt.expr, inner, fn)
        if block.tail is None:
            _err(block, "branch block must end with an expression or return")
        return self._expr(block.tail, inner, fn)


def check_module(module: A.Module) -> dict:
    """Type-check a module. Returns {policy_name: protections} for policies.
    Annotates every expression node with .typ."""
    protections = {}
    signatures = {}
    for item in module.items:
        if isinstance(item, A.PolicyDecl):
            if item.name in protections:
                _err(item, f"duplicate policy {item.name!r}")
            protections[item.name] = check_policy(item)
        elif isinstance(item, A.FnDecl):
            if item.name in signatures or item.name in BUILTIN_FNS:
                _err(item, f"duplicate function {item.name!r}")
            signatures[item.name] = ([t for _, t in item.params], item.ret_type)
    checker = _FnChecker(signatures)
    for item in module.items:
        if isinstance(item, A.FnDecl):
            checker.check_fn(item)
    return protections
