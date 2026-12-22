"""crust/c-spec/v1: mathematical result, preconditions, and witnesses.

Expressions are a small arithmetic language over the function's parameter
names: integers, + - * /, comparisons, parentheses, and 2^N.

An optional ``refusal`` object, ``{"when": comparison, "result": expression}``,
gives the result when the call is refused. ``result`` covers the other inputs.
"""

from pathlib import Path

from .errors import CError
from .limits import MAX_SPEC_BYTES, read_bounded, strict_json

SPEC_SCHEMA = "crust/c-spec/v1"
MAX_WITNESSES = 32
MAX_CLAUSES = 16
MAX_EXPR = 1000
MAX_BITS = 4096
_TEXT = ("description", "domain")
_KEYS = {"schema", "function", "preconditions", "refusal", "safe_region", "result", "witnesses", *_TEXT}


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
            if j - i > 80:
                raise SpecError("number in a spec expression is too long", 1, i + 1)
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
    if not isinstance(text, str) or len(text) > MAX_EXPR or not text.isascii():
        raise SpecError(f"a spec expression must be ASCII text of at most {MAX_EXPR} characters", 1, 1)
    try:
        return _ExprParser(text).parse()
    except RecursionError:
        raise SpecError("spec expression is nested too deeply", 1, 1) from None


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
            if right < 0 or right > 128 or abs(left).bit_length() * right > MAX_BITS:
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
        raw = read_bounded(path, MAX_SPEC_BYTES).decode("utf-8")
    except CError as exc:
        raise SpecError(exc.message, 1, 1) from exc
    except UnicodeError as exc:
        raise SpecError(f"spec {path} is not UTF-8", 1, 1) from exc
    try:
        return spec_from_object(strict_json(_strip_allowlist(raw)))
    except ValueError as exc:
        raise SpecError(f"spec is not JSON: {exc}", 1, 1) from exc


def _texts(spec: dict, key: str) -> list:
    value = spec.get(key) or []
    if not isinstance(value, list) or len(value) > MAX_CLAUSES:
        raise SpecError(f"spec {key} must be a list of at most {MAX_CLAUSES} expressions", 1, 1)
    return [parse_expr(item) for item in value]


def spec_from_object(spec) -> dict:
    """Validate a decoded spec and attach its parsed expressions."""
    if not isinstance(spec, dict) or spec.get("schema") != SPEC_SCHEMA:
        raise SpecError(f"spec schema must be {SPEC_SCHEMA}", 1, 1)
    for key in ("function", "preconditions", "result", "witnesses"):
        if key not in spec:
            raise SpecError(f"spec missing {key}", 1, 1)
    unknown = set(spec) - _KEYS
    if unknown:
        raise SpecError(f"spec has unknown field {sorted(unknown)[0]!r}", 1, 1)
    if any(not isinstance(spec.get(key, ""), str) for key in ("function", *_TEXT)):
        raise SpecError("spec function, description and domain must be text", 1, 1)
    spec = dict(spec)
    spec["result_ast"] = parse_expr(spec["result"])
    spec["precondition_asts"] = _texts(spec, "preconditions")
    spec["safe_region_asts"] = _texts(spec, "safe_region")
    spec["refusal_asts"] = None
    if "refusal" in spec:
        refusal = spec["refusal"]
        if not isinstance(refusal, dict) or set(refusal) != {"when", "result"} \
                or not all(isinstance(v, str) for v in refusal.values()):
            raise SpecError("spec refusal needs exactly a when and a result expression", 1, 1)
        when = parse_expr(refusal["when"])
        if when[0] != "cmp":
            raise SpecError("spec refusal when must be a comparison", 1, 1)
        spec["refusal_asts"] = (when, parse_expr(refusal["result"]))
    if not isinstance(spec["witnesses"], list) or not spec["witnesses"]:
        raise SpecError("spec needs at least one witness", 1, 1)
    if len(spec["witnesses"]) > MAX_WITNESSES:
        raise SpecError(f"spec has more than {MAX_WITNESSES} witnesses", 1, 1)
    for witness in spec["witnesses"]:
        if not isinstance(witness, dict) or not isinstance(witness.get("note", ""), str) \
                or any(type(v) is not int for k, v in witness.items() if k != "note"):
            raise SpecError("a witness must give integer inputs and an optional text note", 1, 1)
    return spec


def spec_result(spec: dict, args: dict) -> int:
    if spec["refusal_asts"] is not None and expr_holds(spec["refusal_asts"][0], args):
        return eval_expr(spec["refusal_asts"][1], args)
    return eval_expr(spec["result_ast"], args)


def preconditions_hold(spec: dict, args: dict) -> bool:
    return all(expr_holds(ast, args) for ast in spec["precondition_asts"])


def safe_region_holds(spec: dict, args: dict) -> bool:
    if not spec["safe_region_asts"]:
        return False
    return preconditions_hold(spec, args) and all(
        expr_holds(ast, args) for ast in spec["safe_region_asts"])
