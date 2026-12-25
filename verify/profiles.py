"""Built-in ABI profiles and specifications for ``crust verify-artifact``.

A profile names a layout and, when one exists, a specification the symbolic
engine can check.  JSON profiles may embed a restricted predicate language
over instruction words and pre-state account words.  Unknown names fail
closed; they never invent a proof obligation.

Receipt names record provenance: ``resolve_profile`` reports a built-in
specification as ``builtin:<name>`` and a specification stated by a
caller-supplied document as ``file:<name>``.  A document may call itself
``counter``; the prefix is what keeps its receipt from reading as the
built-in ``counter`` rule.
"""
from __future__ import annotations

import json
from pathlib import Path

from verify.abi import (
    AbiError,
    BUILTIN_LAYOUTS,
    checked_debit_layout,
    counter_layout,
    finance_layout,
    hello_layout,
    load_layout,
)

SPEC_SCHEMA = "crust/artifact-spec/v1"
MAX = (1 << 64) - 1

CRUST_PROFILE_HINTS = {
    "finance.crust": "finance",
    "counter.crust": "counter",
    "checked_debit.crust": "checked-debit",
    "hello.crust": "hello",
}


def _z3():
    import z3
    return z3


def finance_spec_for(opcode):
    def spec(ctx):
        from verify.finance_spec import spec_for
        inner = spec_for(opcode)
        v = ctx["instruction"][1:]
        if len(v) != 9:
            raise AbiError("finance specification needs nine argument words")
        accept, want = inner(ctx["opcode"], v)
        return accept, [want]

    spec.opcode = opcode
    spec.name = f"finance-opcode-{opcode if opcode is not None else 'unknown'}"
    spec.origin = "builtin"
    return spec


def counter_spec(ctx):
    z3 = _z3()
    pre = ctx["accounts"][0][0]
    accept = pre != z3.BitVecVal(MAX, 64)
    return accept, [[pre + 1]]


def checked_debit_spec(ctx):
    z3 = _z3()
    words = ctx["instruction"]
    if len(words) != 3:
        raise AbiError("checked-debit specification needs three instruction words")
    balance, amount, expected = words
    accept = z3.And(z3.UGE(balance, amount), balance - amount == expected)
    return accept, []


def reject_all_spec(ctx):
    z3 = _z3()
    return z3.BoolVal(False), [list(acct) for acct in ctx["accounts"]]


BUILTIN_SPECS = {
    "counter": counter_spec,
    "checked-debit": checked_debit_spec,
    "canary": checked_debit_spec,
    "hello": None,  # syscalls are outside the sBPF model
}


def _as_bv(value):
    z3 = _z3()
    if isinstance(value, int):
        return z3.BitVecVal(value & MAX, 64)
    return value


def _eval_expr(node, ctx):
    z3 = _z3()
    if isinstance(node, int):
        return _as_bv(node)
    if isinstance(node, str):
        if node.startswith("ix"):
            return ctx["instruction"][int(node[2:])]
        if node.startswith("a") and "_" in node:
            acct, word = node[1:].split("_", 1)
            return ctx["accounts"][int(acct)][int(word)]
        if node == "opcode":
            if ctx["opcode"] is None:
                raise AbiError("specification refers to opcode, but the ABI has none")
            return _as_bv(ctx["opcode"]) if isinstance(ctx["opcode"], int) else ctx["opcode"]
        raise AbiError(f"unknown specification name {node!r}")
    if not isinstance(node, dict) or len(node) != 1:
        raise AbiError("specification expressions must be integers, names, or single-key objects")
    op, arg = next(iter(node.items()))
    if op == "u64":
        if isinstance(arg, str):
            arg = int(arg, 0)
        return _as_bv(int(arg))
    if op in ("add", "sub", "mul", "and", "or"):
        if not isinstance(arg, list) or len(arg) != 2:
            raise AbiError(f"{op} needs two operands")
        left, right = _eval_expr(arg[0], ctx), _eval_expr(arg[1], ctx)
        return {"add": left + right, "sub": left - right, "mul": left * right,
                "and": left & right, "or": left | right}[op]
    raise AbiError(f"unknown specification operator {op!r}")


def _eval_pred(node, ctx):
    z3 = _z3()
    if isinstance(node, bool):
        return z3.BoolVal(node)
    if not isinstance(node, dict) or len(node) != 1:
        raise AbiError("predicates must be booleans or single-key objects")
    op, arg = next(iter(node.items()))
    if op in ("eq", "ne", "ult", "ule", "ugt", "uge"):
        if not isinstance(arg, list) or len(arg) != 2:
            raise AbiError(f"{op} needs two operands")
        left, right = _eval_expr(arg[0], ctx), _eval_expr(arg[1], ctx)
        return {"eq": left == right, "ne": left != right, "ult": z3.ULT(left, right),
                "ule": z3.ULE(left, right), "ugt": z3.UGT(left, right),
                "uge": z3.UGE(left, right)}[op]
    if op in ("and", "or"):
        if not isinstance(arg, list) or not arg:
            raise AbiError(f"{op} needs a non-empty list")
        parts = [_eval_pred(p, ctx) for p in arg]
        return z3.And(*parts) if op == "and" else z3.Or(*parts)
    if op == "not":
        return z3.Not(_eval_pred(arg, ctx))
    raise AbiError(f"unknown predicate operator {op!r}")


def spec_from_dict(raw):
    if not isinstance(raw, dict):
        raise AbiError("specification must be a JSON object")
    schema = raw.get("schema", SPEC_SCHEMA)
    if schema != SPEC_SCHEMA:
        raise AbiError(f"unsupported specification schema {schema!r}")
    kind = raw.get("kind", "predicate")
    if kind == "builtin":
        name = raw.get("name")
        opcode = raw.get("opcode")
        return load_spec(name, opcode=opcode)
    if kind != "predicate":
        raise AbiError(f"unsupported specification kind {kind!r}")
    allowed = {"schema", "kind", "name", "accept", "post", "reject_keeps_accounts"}
    unknown = set(raw) - allowed
    if unknown:
        raise AbiError(f"specification has unknown fields: {sorted(unknown)}")
    if "accept" not in raw:
        raise AbiError("predicate specification needs an accept predicate")

    def spec(ctx):
        accept = _eval_pred(raw["accept"], ctx)
        post_spec = raw.get("post")
        if post_spec is None:
            return accept, None
        if not isinstance(post_spec, list) or len(post_spec) != len(ctx["accounts"]):
            raise AbiError("post must list one word-list per account")
        post = []
        for acct_i, words in enumerate(post_spec):
            if not isinstance(words, list) or len(words) != len(ctx["accounts"][acct_i]):
                raise AbiError(f"post[{acct_i}] word count does not match the ABI")
            post.append([_eval_expr(w, ctx) for w in words])
        return accept, post

    spec.name = raw.get("name") or "predicate"
    spec.origin = "file"
    return spec


def load_spec(source, opcode=None):
    """Return a spec callable, or ``None`` when the profile is replay-only."""
    if source is None:
        return None
    if callable(source):
        return source
    if isinstance(source, dict):
        return spec_from_dict(source)
    text = str(source)
    if text in ("finance", "finance-full"):
        return finance_spec_for(14 if opcode is None else opcode)
    if text in BUILTIN_SPECS:
        spec = BUILTIN_SPECS[text]
        if spec is None:
            return None
        spec.name = text
        spec.origin = "builtin"
        return spec
    path = Path(text)
    if path.suffix == ".crust":
        hint = CRUST_PROFILE_HINTS.get(path.name)
        if hint is None:
            raise AbiError(
                f"{path.name} is not a built-in bytecode profile; pass --abi and a JSON specification"
            )
        return load_spec(hint, opcode=opcode)
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise AbiError(f"cannot read specification {path}: {exc}") from exc
        # A bare name is shorthand for a built-in. Any other field means the
        # document states its own predicates, whatever it is called.
        if isinstance(raw, dict) and set(raw) <= {"schema", "name", "opcode"} and raw.get("name") in (
                set(BUILTIN_SPECS) | {"finance", "finance-full"}):
            return load_spec(raw["name"], opcode=raw.get("opcode", opcode))
        return spec_from_dict(raw)
    raise AbiError(f"unknown specification {text!r}")


def resolve_profile(abi, spec=None, opcode=None, crust_spec=None):
    """Resolve CLI inputs to ``(layout, spec_fn, spec_name)``."""
    if crust_spec is not None and abi is None:
        hint = CRUST_PROFILE_HINTS.get(Path(crust_spec).name)
        if hint is None:
            raise AbiError("Crust source is not a built-in bytecode profile; pass --abi")
        abi = hint
        if spec is None:
            spec = hint
    if abi is None:
        raise AbiError("verify-artifact requires --abi (profile name or layout JSON)")
    layout = load_layout(abi, opcode=opcode)
    if spec is None:
        if isinstance(abi, str) and abi in (set(BUILTIN_LAYOUTS) | set(BUILTIN_SPECS) | {"finance", "finance-full"}):
            spec = "finance" if abi in ("finance", "finance-full") else abi
        elif crust_spec is not None:
            spec = crust_spec
        elif isinstance(abi, (str, Path)) and Path(str(abi)).is_file():
            raw = json.loads(Path(str(abi)).read_text(encoding="utf-8"))
            if isinstance(raw, dict) and "spec" in raw:
                spec = raw["spec"]
    spec_fn = load_spec(spec, opcode=opcode if opcode is not None else layout.instruction.opcode_value)
    spec_name = None
    if spec_fn is None:
        spec_name = None if spec is None else str(spec)
    else:
        spec_name = getattr(spec_fn, "name", None) or (str(spec) if spec is not None else layout.name)
        origin = getattr(spec_fn, "origin", None)
        if origin is None and any(spec_fn is fn for fn in BUILTIN_SPECS.values() if fn is not None):
            # A built-in passed directly as a callable never went through
            # load_spec, so it carries no tag; its identity is the tag.
            origin = "builtin"
        if origin is not None:
            spec_name = f"{origin}:{spec_name}"
    return layout, spec_fn, spec_name


# Re-export layouts for callers that only import profiles.
__all__ = [
    "BUILTIN_LAYOUTS", "checked_debit_layout", "counter_layout", "finance_layout",
    "hello_layout", "load_layout", "load_spec", "resolve_profile",
]
