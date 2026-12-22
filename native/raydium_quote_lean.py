"""Translate a straight-line u64 kernel to Lean, one checked operation at a time.

Large literals become parameters, because Lean is slow on them. `kernel` puts the source's values
back. The payout splitter uses this too.
"""
from compiler import ast_nodes as A
from compiler.parser import parse_source

RAYDIUM_NAMES = {1000000: "million", 999999: "most"}
OPS = {"+": "ckAdd", "-": "ckSub", "*": "ckMul", "/": "ckDiv", "%": "ckMod"}


def expr(node, named):
    if isinstance(node, A.IntLit):
        return named.get(node.value, str(node.value))
    if isinstance(node, A.Ident):
        return node.name
    if isinstance(node, A.Call):
        args = " ".join(expr(a, named) for a in node.args)
        return f"(← {'ckMuldiv' if node.name == 'muldiv' else 'ckCeildiv'} {args})"
    return f"(← {OPS[node.op]} {expr(node.left, named)} {expr(node.right, named)})"


def names(node):
    if isinstance(node, A.Ident):
        return {node.name}
    parts = node.args if isinstance(node, A.Call) else (node.left, node.right) if isinstance(node, A.BinOp) else ()
    return set().union(*map(names, parts))


def translate(source, named=RAYDIUM_NAMES):
    fn = parse_source(source).items[0]
    params = " ".join(n for n, _ in fn.params)
    lines = [f"def kernelOver ({' '.join([*named.values(), params])} : Nat) : Option Nat := do"]
    used = set().union(names(fn.body.tail), *(names(s.expr) for s in fn.body.stmts))
    for s in fn.body.stmts:
        lines.append(f"  let {s.name if s.name in used else '_' + s.name} ← {expr(s.expr, named)[3:-1]}")
    return "\n".join(lines + [f"  return {expr(fn.body.tail, named)}", "",
                              f"def kernel ({params} : Nat) : Option Nat :=",
                              f"  kernelOver {' '.join([*map(str, named), params])}"]) + "\n"


if __name__ == "__main__":
    from pathlib import Path
    print(translate((Path(__file__).parent / "examples/raydium_exact_in.crust").read_text()), end="")
