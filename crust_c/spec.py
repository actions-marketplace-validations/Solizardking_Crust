"""crust/c-spec/v1: mathematical result, preconditions, and witnesses.

Expressions are a small arithmetic language over the function's parameter
names: integers, + - * /, comparisons, parentheses, and 2^N.
"""

import json
from pathlib import Path

from .errors import CError

SPEC_SCHEMA = "crust/c-spec/v1"


class SpecError(CError):
    pass


def _tokenize(text: str) -> list:
    tokens = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch.isspace():
            i += 1
            continue
        if ch.isdigit():
            j = i + 1
            while j < n and text[j].isdigit():
                j += 1
            tokens.append(("num", int(text[i:j])))
            i = j
            continue
        if ch.isalpha() or ch == "_":
            j = i + 1
            while j < n and (text[j].isalnum() or text[j] == "_"):
                j += 1
            tokens.append(("id", text[i:j]))
            i = j
            continue
        two = text[i:i + 2]
        if two in ("<=", ">=", "==", "!="):
            tokens.append(("op", two))
            i += 2
            continue
        if ch in "+-*/^()<>":
            tokens.append(("op", ch))
            i += 1
            continue
        raise SpecError(f"unexpected character {ch!r} in spec expression", 1, i + 1)
    tokens.append(("eof", ""))
    return tokens


class _ExprParser:
    def __init__(self, text: str):
        self.text = text
        self.toks = _tokenize(text)
        self.i = 0

    def _cur(self):
        return self.toks[self.i]

    def _accept(self, kind, value=None):
        tok = self._cur()
        if tok[0] == kind and (value is None or tok[1] == value):
            self.i += 1
            return tok
        return None

    def parse(self):
        node = self._cmp()
        if self._cur()[0] != "eof":
            raise SpecError(f"trailing input in spec expression {self.text!r}", 1, 1)
        return node

    def _cmp(self):
        left = self._sum()
        tok = self._cur()
        if tok[0] == "op" and tok[1] in ("<", ">", "<=", ">=", "==", "!="):
            self.i += 1
            right = self._sum()
            return ("cmp", tok[1], left, right)
        return left

    def _sum(self):
        node = self._prod()
        while self._cur()[0] == "op" and self._cur()[1] in ("+", "-"):
            op = self._cur()[1]
            self.i += 1
            node = ("bin", op, node, self._prod())
        return node

    def _prod(self):
        node = self._pow()
        while self._cur()[0] == "op" and self._cur()[1] in ("*", "/"):
            op = self._cur()[1]
            self.i += 1
            node = ("bin", op, node, self._pow())
        return node

    def _pow(self):
        node = self._unary()
        if self._cur()[0] == "op" and self._cur()[1] == "^":
            self.i += 1
            node = ("bin", "^", node, self._unary())
        return node

    def _unary(self):
        if self._accept("op", "-"):
            return ("neg", self._unary())
        return self._primary()

    def _primary(self):
        tok = self._cur()
        if tok[0] == "num":
            self.i += 1
            return ("num", tok[1])
        if tok[0] == "id":
            self.i += 1
            return ("id", tok[1])
        if self._accept("op", "("):
            node = self._cmp()
            if not self._accept("op", ")"):
                raise SpecError(f"unclosed parenthesis in {self.text!r}", 1, 1)
            return node
        raise SpecError(f"expected a term in spec expression {self.text!r}", 1, 1)


def parse_expr(text: str):
    return _ExprParser(text).parse()


def eval_expr(node, env: dict) -> int:
    kind = node[0]
    if kind == "num":
        return node[1]
    if kind == "id":
        if node[1] not in env:
            raise SpecError(f"unknown name {node[1]} in spec", 1, 1)
        return int(env[node[1]])
    if kind == "neg":
        return -eval_expr(node[1], env)
    if kind == "bin":
        left = eval_expr(node[2], env)
        right = eval_expr(node[3], env)
        if node[1] == "+":
            return left + right
        if node[1] == "-":
            return left - right
        if node[1] == "*":
            return left * right
        if node[1] == "/":
            if right == 0:
                raise SpecError("spec division by zero", 1, 1)
            if left < 0 or right < 0:
                raise SpecError("spec division is defined here only for nonnegative values", 1, 1)
            return left // right
        if node[1] == "^":
            if right < 0 or right > 128:
                raise SpecError("spec exponent out of range", 1, 1)
            return left ** right
    if kind == "cmp":
        left = eval_expr(node[2], env)
        right = eval_expr(node[3], env)
        return {
            "<": left < right, ">": left > right,
            "<=": left <= right, ">=": left >= right,
            "==": left == right, "!=": left != right,
        }[node[1]]
    raise SpecError("bad spec node", 1, 1)


def expr_holds(node, env: dict) -> bool:
    value = eval_expr(node, env)
    return bool(value)


def _strip_allowlist(text: str) -> str:
    """Drop trailing ``// pragma: allowlist secret`` markers.

    The marker is a repository commit-scan annotation, not part of the spec.
    """
    lines = []
    marker = "// pragma: allowlist secret"
    for line in text.splitlines():
        idx = line.find(marker)
        if idx >= 0:
            line = line[:idx].rstrip()
        lines.append(line)
    return "\n".join(lines) + "\n"


def load_spec(path: Path) -> dict:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SpecError(f"cannot read spec {path}: {exc}", 1, 1) from exc
    try:
        spec = json.loads(_strip_allowlist(raw))
    except json.JSONDecodeError as exc:
        raise SpecError(f"spec is not JSON: {exc}", 1, 1) from exc
    if not isinstance(spec, dict) or spec.get("schema") != SPEC_SCHEMA:
        raise SpecError(f"spec schema must be {SPEC_SCHEMA}", 1, 1)
    for key in ("function", "preconditions", "result", "witnesses"):
        if key not in spec:
            raise SpecError(f"spec missing {key}", 1, 1)
    spec = dict(spec)
    spec["result_ast"] = parse_expr(spec["result"])
    spec["precondition_asts"] = [parse_expr(p) for p in spec["preconditions"]]
    spec["safe_region_asts"] = [parse_expr(p) for p in spec.get("safe_region") or []]
    if not isinstance(spec["witnesses"], list) or not spec["witnesses"]:
        raise SpecError("spec needs at least one witness", 1, 1)
    return spec


def spec_result(spec: dict, args: dict) -> int:
    return eval_expr(spec["result_ast"], args)


def preconditions_hold(spec: dict, args: dict) -> bool:
    return all(expr_holds(ast, args) for ast in spec["precondition_asts"])


def safe_region_holds(spec: dict, args: dict) -> bool:
    if not spec["safe_region_asts"]:
        return False
    return preconditions_hold(spec, args) and all(
        expr_holds(ast, args) for ast in spec["safe_region_asts"])
