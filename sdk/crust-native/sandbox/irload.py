"""Loading and structural validation of Crust typed IR (schema crust/ir/v1).

Ported unchanged from the standalone Crust Sandbox prototype
(sandbox/irload.py, milestones 1-2).


The sandbox executes the toolchain's IR, it does not re-parse Crust source.
An IR document is a JSON object:

    {"schema": "crust/ir/v1", "policies": [...], "functions": [fn, ...]}

where each fn is {"kind": "fn", "name": str,
                  "params": [{"name": str, "type": T}, ...],
                  "returns": T, "body": block}
and T is one of "u64", "bool", "str" (expression nodes may also carry the
internal type "never", the type of trap()).

Validation here is structural: node kinds, required fields, literal ranges,
operator sets. It is deliberately NOT a second typechecker -- full static
typing is the toolchain compiler's job, and the evaluator additionally
checks every value's type at runtime, so untrusted or hand-written IR that
skips the toolchain still fails deterministically, never silently.

Policy entries in the IR are ignored by the evaluator: policy semantics
live in the toolchain's core, and milestone 1 executes pure functions only.
"""
import json

from .errors import SandboxError

IR_SCHEMA = "crust/ir/v1"
U64_MAX = 2 ** 64 - 1
VALUE_TYPES = ("u64", "bool", "str")
NODE_TYPES = VALUE_TYPES + ("never",)
BINOPS = ("+", "-", "*", "/", "%", "&&", "||")
COMPARE_OPS = ("==", "!=", "<", "<=", ">", ">=")
EXPR_KINDS = ("int", "str", "bool", "ident", "unary", "binop", "compare",
              "if", "match", "call")
STMT_KINDS = ("let", "return", "expr")


def _malformed(msg):
    return SandboxError("MalformedIR", msg)


def _unsupported(msg):
    return SandboxError("UnsupportedConstruct", msg)


def load_ir_text(text):
    """Parse IR JSON text and validate it. Raises SandboxError."""
    try:
        doc = json.loads(text)
    except (json.JSONDecodeError, TypeError) as exc:
        raise _malformed(f"IR is not valid JSON: {exc}") from None
    return validate_module(doc)


def load_ir_file(path):
    """Read, parse and validate an IR JSON file. Raises SandboxError."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        raise _malformed(f"cannot read IR file: {exc}") from None
    return load_ir_text(text)


def validate_module(doc):
    """Structurally validate an IR document (a parsed JSON object).

    Returns the document unchanged on success; raises SandboxError with
    kind MalformedIR or UnsupportedConstruct otherwise.
    """
    if not isinstance(doc, dict):
        raise _malformed("IR document must be a JSON object")
    if doc.get("schema") != IR_SCHEMA:
        raise _malformed(
            f"IR schema must be {IR_SCHEMA!r}, found {doc.get('schema')!r}")
    functions = doc.get("functions")
    if not isinstance(functions, list):
        raise _malformed("IR 'functions' must be a list")
    seen = set()
    for fn in functions:
        _validate_fn(fn)
        if fn["name"] in seen:
            raise _malformed(f"duplicate function {fn['name']!r}")
        seen.add(fn["name"])
    return doc


def _require(node, key, where):
    if not isinstance(node, dict) or key not in node:
        raise _malformed(f"{where}: missing field {key!r}")
    return node[key]


def _validate_fn(fn):
    if not isinstance(fn, dict):
        raise _malformed("function entry must be an object")
    if fn.get("kind") != "fn":
        raise _unsupported(f"top-level kind {fn.get('kind')!r} is not a function")
    name = _require(fn, "name", "fn")
    if not isinstance(name, str) or not name:
        raise _malformed("fn 'name' must be a non-empty string")
    params = _require(fn, "params", f"fn {name}")
    if not isinstance(params, list):
        raise _malformed(f"fn {name}: 'params' must be a list")
    seen = set()
    for p in params:
        if not isinstance(p, dict) or not isinstance(p.get("name"), str) \
                or p.get("type") not in VALUE_TYPES:
            raise _malformed(f"fn {name}: bad param {p!r}")
        if p["name"] in seen:
            raise _malformed(f"fn {name}: duplicate param {p['name']!r}")
        seen.add(p["name"])
    if fn.get("returns") not in VALUE_TYPES:
        raise _malformed(
            f"fn {name}: 'returns' must be one of {VALUE_TYPES}, "
            f"found {fn.get('returns')!r}")
    _validate_block(_require(fn, "body", f"fn {name}"), f"fn {name} body")


def _validate_block(block, where):
    if not isinstance(block, dict):
        raise _malformed(f"{where}: block must be an object")
    if block.get("kind") != "block":
        raise _unsupported(f"{where}: expected a block, found kind "
                           f"{block.get('kind')!r}")
    stmts = block.get("stmts")
    if not isinstance(stmts, list):
        raise _malformed(f"{where}: 'stmts' must be a list")
    for stmt in stmts:
        _validate_stmt(stmt, where)
    tail = block.get("tail")
    if tail is not None:
        _validate_expr(tail, where)


def _validate_stmt(stmt, where):
    if not isinstance(stmt, dict):
        raise _malformed(f"{where}: statement must be an object")
    kind = stmt.get("kind")
    if kind not in STMT_KINDS:
        raise _unsupported(f"{where}: unsupported statement kind {kind!r}")
    if kind == "let":
        if not isinstance(stmt.get("name"), str):
            raise _malformed(f"{where}: let requires a string 'name'")
        if stmt.get("type") not in NODE_TYPES:
            raise _malformed(f"{where}: let 'type' must be a Crust type")
    _validate_expr(_require(stmt, "expr", f"{where} {kind}"), where)


def _validate_expr(node, where):
    if not isinstance(node, dict):
        raise _malformed(f"{where}: expression must be an object")
    kind = node.get("kind")
    if kind not in EXPR_KINDS:
        raise _unsupported(f"{where}: unsupported expression kind {kind!r}")
    if node.get("type") not in NODE_TYPES:
        raise _malformed(f"{where}: expression 'type' must be one of "
                         f"{NODE_TYPES}, found {node.get('type')!r}")
    if kind == "int":
        v = node.get("value")
        if type(v) is not int or not (0 <= v <= U64_MAX):
            raise _malformed(f"{where}: int literal {v!r} does not fit u64")
    elif kind == "str":
        if not isinstance(node.get("value"), str):
            raise _malformed(f"{where}: str literal requires a string 'value'")
    elif kind == "bool":
        if type(node.get("value")) is not bool:
            raise _malformed(f"{where}: bool literal requires a boolean 'value'")
    elif kind == "ident":
        if not isinstance(node.get("name"), str):
            raise _malformed(f"{where}: ident requires a string 'name'")
    elif kind == "unary":
        if node.get("op") != "!":
            raise _unsupported(f"{where}: unsupported unary op {node.get('op')!r}")
        _validate_expr(_require(node, "expr", where), where)
    elif kind == "binop":
        if node.get("op") not in BINOPS:
            raise _unsupported(f"{where}: unsupported binop {node.get('op')!r}")
        _validate_expr(_require(node, "left", where), where)
        _validate_expr(_require(node, "right", where), where)
    elif kind == "compare":
        _validate_expr(_require(node, "first", where), where)
        ops = node.get("ops")
        if not isinstance(ops, list) or not ops:
            raise _malformed(f"{where}: compare requires a non-empty 'ops' list")
        for entry in ops:
            if not isinstance(entry, dict) or entry.get("op") not in COMPARE_OPS:
                raise _unsupported(
                    f"{where}: unsupported compare op {entry!r}")
            _validate_expr(_require(entry, "rhs", where), where)
    elif kind == "if":
        _validate_expr(_require(node, "cond", where), where)
        _validate_block(_require(node, "then", where), where)
        otherwise = node.get("else")
        if otherwise is not None:
            if isinstance(otherwise, dict) and otherwise.get("kind") == "block":
                _validate_block(otherwise, where)
            else:
                _validate_expr(otherwise, where)
    elif kind == "match":
        _validate_expr(_require(node, "scrut", where), where)
        arms = node.get("arms")
        if not isinstance(arms, list) or not arms:
            raise _malformed(f"{where}: match requires a non-empty 'arms' list")
        for arm in arms:
            if not isinstance(arm, dict):
                raise _malformed(f"{where}: match arm must be an object")
            pat = arm.get("pattern")
            if not isinstance(pat, dict) \
                    or pat.get("kind") not in ("lit", "binding", "wildcard"):
                raise _unsupported(f"{where}: unsupported match pattern {pat!r}")
            if pat["kind"] == "binding" and not isinstance(pat.get("name"), str):
                raise _malformed(f"{where}: binding pattern requires a 'name'")
            if pat["kind"] == "lit":
                v = pat.get("value")
                if type(v) not in (int, str, bool) \
                        or (type(v) is int and not (0 <= v <= U64_MAX)):
                    raise _malformed(f"{where}: bad match literal {v!r}")
            _validate_expr(_require(arm, "expr", where), where)
    elif kind == "call":
        if not isinstance(node.get("name"), str):
            raise _malformed(f"{where}: call requires a string 'name'")
        args = node.get("args")
        if not isinstance(args, list):
            raise _malformed(f"{where}: call 'args' must be a list")
        for arg in args:
            _validate_expr(arg, where)
