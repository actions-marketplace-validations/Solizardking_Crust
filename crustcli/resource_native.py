"""Experimental native affine scalar resources using the standard Crust parser.

Only the explicit entry point uses this subset. Native Rust is generated after
a conservative branch-sensitive ownership check; no arbitrary host calls.
"""
import json
import sys
from compiler import ast_nodes as A
from compiler.errors import CompileError
from compiler.parser import parse_source

# Resource operations are contextual calls in this opt-in subset.
OPS = {"own_u64", "move_u64", "read_u64"}


def translate(source):
    module = parse_source(source)
    if len(module.items) != 1 or not isinstance(module.items[0], A.FnDecl):
        raise CompileError("native resource preview requires one scalar function")
    fn = module.items[0]
    if fn.ret_type != "u64" or any(t not in {"u64", "bool"} for _, t in fn.params):
        raise CompileError("resource preview accepts u64/bool inputs and u64 output")
    if len({n for n, _ in fn.params}) != len(fn.params):
        raise CompileError("duplicate parameter")
    # Deterministic hygienic names; user names never become Rust identifiers.
    env = {n: (t, f"v{i}", True) for i, (n, t) in enumerate(fn.params)}
    serial = len(env)

    def fail(node, message):
        raise CompileError(message, node.line, node.col)

    def expr(node, state):
        if isinstance(node, A.IntLit) and 0 <= node.value < 2**64:
            return "u64", str(node.value) + "u64"
        if isinstance(node, A.BoolLit):
            return "bool", str(node.value).lower()
        if isinstance(node, A.Ident):
            typ, v, live = state.get(node.name, (None, "", False))
            if not live or typ == "owner":
                fail(node, "expected available scalar " + node.name)
            return typ, v
        if isinstance(node, A.Call) and node.name in OPS and len(node.args) == 1:
            arg = node.args[0]
            if node.name == "own_u64":
                typ, value = expr(arg, state)
                if typ != "u64":
                    fail(node, "own_u64 requires u64")
                return "owner", "Box::new(" + value + ")"
            if not isinstance(arg, A.Ident):
                fail(node, "resource operation requires named owner")
            typ, value, live = state.get(arg.name, (None, "", False))
            if typ != "owner" or not live:
                fail(node, "expected available owner")
            if node.name == "read_u64":
                return "u64", "*" + value
            state[arg.name] = (typ, value, False)
            return "owner", value
        if isinstance(node, A.If) and node.otherwise is not None:
            typ, cond = expr(node.cond, state)
            if typ != "bool":
                fail(node, "if condition must be bool")
            left, right = dict(state), dict(state)
            lt, lcode = block(node.then, left)
            if isinstance(node.otherwise, A.Block):
                rt, rcode = block(node.otherwise, right)
            else:
                rt, rvalue = expr(node.otherwise, right)
                rcode = "{ " + rvalue + " }"
            if lt != rt or lt == "owner":
                fail(node, "branches must return the same scalar type")
            for name in state:
                if left[name][2] != right[name][2]:
                    fail(node, "resource availability differs across branches")
                state[name] = left[name]
            return lt, "if " + cond + " " + lcode + " else " + rcode
        fail(node, "unsupported expression in native resource preview")

    def block(node, state):
        nonlocal serial
        statements = []
        before = set(state)
        for st in node.stmts:
            if not isinstance(st, A.Let) or st.name in state:
                fail(st, "expected fresh let binding")
            typ, code = expr(st.expr, state)
            if st.type_ann is not None and typ != st.type_ann:
                fail(st, "binding annotation disagrees with inferred type")
            name = f"v{serial}"
            serial += 1
            statements.append(f"let {name} = {code};")
            state[st.name] = (typ, name, True)
        if node.tail is None:
            fail(node, "expected scalar tail expression")
        typ, code = expr(node.tail, state)
        for name in set(state) - before:
            del state[name]
        return typ, "{ " + " ".join(statements + [code]) + " }"

    params = ", ".join(f"{env[n][1]}: {t}" for n, t in fn.params)
    typ, code = block(fn.body, env)
    if typ != "u64":
        fail(fn, "resource cannot escape function")
    return "pub fn crust_resource(" + params + ") -> u64 " + code + "\n"


def run(args):
    try:
        code = translate(args.source.read_text(encoding="utf-8"))
        if args.out:
            with args.out.open("x", encoding="utf-8") as output:
                output.write(code)
        else:
            print(code, end="")
    except CompileError as exc:
        print(exc.format(str(args.source)), file=sys.stderr)
        return 2
    except (OSError, UnicodeError) as exc:
        print("crust: " + str(exc), file=sys.stderr)
        return 3
    return 0
