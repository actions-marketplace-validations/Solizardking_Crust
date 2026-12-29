"""Opt-in, conservative effect summaries for the typed scalar function subset.

This is a static inspection pass, not a proof of memory safety or termination.
Calls inherit the union of their declaration's syntactic effects. Policies and
other source forms are deliberately outside this preview.
"""
from dataclasses import fields
from compiler import ast_nodes as A
from compiler.errors import CompileError
from compiler.parser import parse_source
from compiler.typecheck import check_module

EFFECTS = frozenset({"checked-arithmetic", "explicit-trap", "assertion", "recursive-call"})


def summarize(source):
    module = parse_source(source)
    check_module(module)
    if not module.items or any(not isinstance(item, A.FnDecl) for item in module.items):
        raise CompileError("effects preview requires a scalar function-only module")
    functions = {item.name: item for item in module.items}
    direct = {name: set() for name in functions}
    calls = {name: set() for name in functions}

    def walk(node, name):
        if isinstance(node, (A.ByteArray, A.ByteIndex)) or (
            isinstance(node, A.Node) and (node.typ or "").startswith("[u8;")
        ):
            raise CompileError("effects preview does not support fixed byte arrays", node.line, node.col)
        if isinstance(node, A.BinOp) and node.op in {"+", "-", "*", "/", "%"}:
            direct[name].add("checked-arithmetic")
        if isinstance(node, A.Call):
            if node.name in functions:
                calls[name].add(node.name)
            elif node.name in {"muldiv", "ceildiv"}:
                direct[name].add("checked-arithmetic")
            elif node.name == "trap":
                direct[name].add("explicit-trap")
            elif node.name == "assert":
                direct[name].add("assertion")
            else:
                raise CompileError("unsupported effect of call " + node.name)
        if isinstance(node, A.Node):
            for field in fields(node):
                walk(getattr(node, field.name), name)
        elif isinstance(node, (list, tuple)):
            for value in node:
                walk(value, name)

    for name, fn in functions.items():
        if any(t.startswith("[u8;") for _, t in fn.params) or fn.ret_type.startswith("[u8;"):
            raise CompileError("effects preview does not support fixed byte arrays", fn.line, fn.col)
        walk(fn.body, name)
    # Mark every function whose call graph reaches itself, including mutual recursion.
    for name in functions:
        seen, pending = set(), list(calls[name])
        while pending:
            other = pending.pop()
            if other == name:
                direct[name].add("recursive-call")
            if other not in seen:
                seen.add(other)
                pending.extend(calls[other] - seen)

    effects = {name: set(value) for name, value in direct.items()}
    while True:
        updated = {
            name: direct[name].union(*(effects[callee] for callee in calls[name]))
            for name in functions
        }
        if updated == effects:
            break
        effects = updated
    return {"schema": "crust/effects-preview/v1", "scope": "typed scalar functions; syntactic overapproximation",
            "functions": {name: {"effects": sorted(effects[name]), "calls": sorted(calls[name])}
                          for name in sorted(functions)},
            "formal_proof": False, "memory_safety_proved": False}


def run(args):
    import json
    import sys
    try:
        report = summarize(args.source.read_text(encoding="utf-8"))
    except CompileError as exc:
        print(exc.format(str(args.source)), file=sys.stderr)
        return 2
    except (OSError, UnicodeError) as exc:
        print(f"crust: {exc}", file=sys.stderr)
        return 3
    if args.allow is not None:
        allowed = set(args.allow)
        report["allowed"] = sorted(allowed)
        report["violations"] = {name: sorted(set(data["effects"]) - allowed)
                                for name, data in report["functions"].items()
                                if set(data["effects"]) - allowed}
    print(json.dumps(report, indent=2, sort_keys=True))
    return 2 if report.get("violations") else 0
