"""Translate a small Rust subset to Crust, for selected functions of dtolnay/ryu.

Pipeline: tokens -> syntax tree -> typed Crust text. Nothing depends on a function's name:
the output is built from the tokens of each body, and anything outside the subset is refused.

The subset, with the behaviour of a Rust debug build (overflow checks, debug_assert! on):
* u32, u64, bool, and i32 for values that are not negative. A negative i32 has no u64 form.
  Where Rust would continue with a negative i32, the Crust version traps.
* let, let mut, local const, = and +=, debug_assert!, if / else if / else as a result, calls,
  + - * / % >> with comparisons, `x & ((1 << p) - 1)`, wrapping_mul on u64, and casts.
* loop { ... if cond { break; } ... } followed by a variable: becomes one recursive function.
"""
import hashlib
import re
import sys
from pathlib import Path

PIN = "75f9e707e77c89717ffb9c2a01fe2c28a016cc82"
SELECTED = {
    "common.rs": ["decimal_length9", "log2_pow5", "pow5bits", "ceil_log2_pow5", "log10_pow2", "log10_pow5"],
    "d2s.rs": ["decimal_length17"],
    "d2s_intrinsics.rs": ["div5", "div10", "div100", "pow5_factor", "multiple_of_power_of_5",
                          "multiple_of_power_of_2"],
    "f2s_intrinsics.rs": ["pow5factor_32", "multiple_of_power_of_5_32", "multiple_of_power_of_2_32",
                          "mul_shift_32"],
}
MAX = {"u32": 2**32 - 1, "i32": 2**31 - 1, "u64": 2**64 - 1}
BITS = {"u32": 32, "u64": 64}
LEVEL = {"==": 1, "!=": 1, "<": 1, "<=": 1, ">": 1, ">=": 1, "&": 2, "<<": 3, ">>": 3,
         "+": 4, "-": 4, "*": 5, "/": 5, "%": 5}
TOKEN = re.compile(r"\s+|//[^\n]*|/\*[\s\S]*?\*/|([A-Za-z_]\w*|\d\w*|::|->|=>|==|!=|<=|>=|&&|\|\||<<|>>|\+=|[^\s\w])")
HELPERS = {
    "pow2": """fn pow2(p: u64) -> u64 {
    if p == 0 { 1 } else { 2 * pow2(p - 1) }
}""",
    "wrapping_mul_u64": """fn wrapping_mul_u64(a: u64, b: u64) -> u64 {
    let low = (a % 4294967296) * (b % 4294967296);
    let cross = (a / 4294967296) * (b % 4294967296) % 4294967296
        + (a % 4294967296) * (b / 4294967296) % 4294967296;
    let high = (cross + low / 4294967296) % 4294967296;
    high * 4294967296 + low % 4294967296
}""",
}


class Unsupported(Exception):
    pass


def tokenize(text):
    result, at = [], 0
    while at < len(text):
        match = TOKEN.match(text, at)
        if match[1]:
            result.append((match[1], at))
        at = match.end()
    return result


def find(text, tokens, name):
    """Source text of one function, from its visibility to the closing brace."""
    hits = [i for i in range(len(tokens) - 1) if tokens[i][0] == "fn" and tokens[i + 1][0] == name]
    if len(hits) != 1:
        raise Unsupported(f"{name}: expected one definition, found {len(hits)}")
    first = last = hits[0]
    if tokens[first - 1][0] == ")":  # pub(crate)
        first -= 4
    elif tokens[first - 1][0] == "pub":
        first -= 1
    elif tokens[first - 1][0] not in ("]", "}", ";"):
        raise Unsupported(f"{name}: qualifier {tokens[first - 1][0]}")
    while tokens[last][0] != "{":
        last += 1
    depth = 1
    while depth:
        last += 1
        depth += {"{": 1, "}": -1}.get(tokens[last][0], 0)
    return tokens[first][1], tokens[last][1] + 1


class Parser:
    def __init__(self, text):
        self.words = [t for t, _ in tokenize(text)]
        self.at = 0

    def peek(self, offset=0):
        return self.words[self.at + offset] if self.at + offset < len(self.words) else ""

    def accept(self, word):
        if self.peek() == word:
            self.at += 1
            return True
        return False

    def need(self, *words):
        for word in words:
            if not self.accept(word):
                raise Unsupported(f"expected {word!r}, got {self.peek()!r}")

    def name(self):
        word = self.peek()
        if not re.fullmatch(r"[A-Za-z_]\w*", word):
            raise Unsupported(f"expected a name, got {word!r}")
        self.at += 1
        return word

    def type(self):
        word = self.name()
        if word not in MAX and word != "bool":
            raise Unsupported(f"type {word}")
        return word

    def function(self):
        if self.accept("pub") and self.accept("("):
            self.need("crate", ")")
        self.need("fn")
        name, params = self.name(), []
        self.need("(")
        while not self.accept(")"):
            mutable = self.accept("mut")
            param = self.name()
            self.need(":")
            params.append((param, self.type(), mutable))
            if self.peek() != ")":
                self.need(",")
        self.need("->")
        result = self.type()
        body = self.block()
        if self.peek():
            raise Unsupported("text after the function")
        return name, params, result, body

    def block(self):
        """Statements, with the result expression (or None) last."""
        self.need("{")
        items = []
        while not self.accept("}"):
            word = self.peek()
            if word in ("let", "const"):
                self.at += 1
                mutable = word == "let" and self.accept("mut")
                name = self.name()
                kind = self.type() if self.accept(":") else None
                self.need("=")
                items.append((word, name, mutable, kind, self.expr()))
                self.need(";")
            elif word == "debug_assert":
                self.need(word, "!", "(")
                items.append(("assert", self.expr()))
                self.need(")", ";")
            elif word == "loop":
                self.at += 1
                items.append(("loop", self.block()))
            elif word == "break":
                self.need("break", ";")
                items.append(("break",))
            elif word == "if":
                items.append(self.conditional())
            elif self.peek(1) in ("=", "+="):
                name, operator = self.name(), self.peek()
                self.at += 1
                value = self.expr()
                items.append(("set", name, value if operator == "=" else ("bin", "+", ("name", name), value)))
                self.need(";")
            else:
                items.append(("value", self.expr()))
                if self.peek() != "}":
                    raise Unsupported(f"statement near {self.peek()!r}")
        return items

    def conditional(self):
        self.need("if")
        condition, then = self.expr(), self.block()
        other = None
        if self.accept("else"):
            other = [self.conditional()] if self.peek() == "if" else self.block()
        return "if", condition, then, other

    def expr(self, level=1):
        left = self.cast()
        while LEVEL.get(self.peek(), 0) >= level:
            operator = self.peek()
            self.at += 1
            left = ("bin", operator, left, self.expr(LEVEL[operator] + 1))
            if LEVEL[operator] == 1 and LEVEL.get(self.peek()) == 1:
                raise Unsupported("chained comparison")
        return left

    def cast(self):
        value = self.primary()
        while self.peek() in ("as", "."):
            if self.accept("as"):
                value = ("cast", value, self.type())
            else:
                self.need(".", "wrapping_mul", "(")
                value = ("wrapping_mul", value, self.expr())
                self.need(")")
        return value

    def primary(self):
        if self.accept("("):
            value = self.expr()
            self.need(")")
            return value
        number = re.fullmatch(r"(\d[\d_]*?)_?(u32|u64|i32)?", self.peek())
        if number:
            self.at += 1
            return "number", int(number[1].replace("_", "")), number[2]
        name = self.name()
        if self.accept("::"):
            self.need("MAX")
            if name not in MAX:
                raise Unsupported(f"{name}::MAX")
            return "number", MAX[name], name
        if self.accept("("):
            args = []
            while not self.accept(")"):
                args.append(self.expr())
                if self.peek() != ")":
                    self.need(",")
            return "call", name, args
        return "name", name


class Function:
    """Emit one parsed function. Crust has no reassignment, so every value gets a new name."""

    def __init__(self, tree, known, helpers):
        self.name, self.params, self.result, self.body = tree
        self.known, self.helpers = known, helpers
        self.used = {name for name, _, _ in self.params}
        self.env = {name: (name, kind, mutable) for name, kind, mutable in self.params}
        self.loops = []

    def fresh(self, name):
        candidate, number = name.lower(), 1
        while candidate in self.used:
            number += 1
            candidate = f"{name.lower()}_{number}"
        self.used.add(candidate)
        return candidate

    def bind(self, out, text, name="tmp"):
        name = self.fresh(name)
        out.append(f"let {name} = {text};")
        return name

    def emit(self, tree, out, want=None):
        text, kind = getattr(self, "on_" + tree[0])(out, want, *tree[1:])
        if want and kind != want:
            raise Unsupported(f"expected {want}, got {kind}")
        return text, kind

    def on_number(self, out, want, value, suffix):
        kind = suffix or want
        if kind not in MAX or value > MAX[kind]:
            raise Unsupported(f"literal {value} as {kind}")
        return str(value), kind

    def on_name(self, out, want, name):
        if name not in self.env:
            raise Unsupported(f"unknown name {name}")
        return self.env[name][:2]

    def on_call(self, out, want, name, args):
        if name not in self.known:
            raise Unsupported(f"call to {name}")
        kinds, result = self.known[name]
        if len(kinds) != len(args):
            raise Unsupported(f"arguments of {name}")
        return f"{name}({', '.join(self.emit(a, out, k)[0] for a, k in zip(args, kinds))})", result

    def on_wrapping_mul(self, out, want, left, right):
        a, b = self.emit(left, out, "u64")[0], self.emit(right, out, "u64")[0]
        self.helpers.add("wrapping_mul_u64")
        return f"wrapping_mul_u64({a}, {b})", "u64"

    def on_cast(self, out, want, value, target):
        text, kind = self.emit(value, out)
        if kind not in MAX or target not in MAX:
            raise Unsupported(f"cast {kind} as {target}")
        if MAX[kind] <= MAX[target]:
            return text, target
        if target == "u32":  # keeps the low 32 bits, like Rust
            return f"({text} % 4294967296)", target
        if kind != "u32":
            raise Unsupported(f"cast {kind} as {target}")
        text = self.bind(out, text)  # above i32::MAX, Rust continues with a negative i32
        out.append(f"assert({text} <= {MAX['i32']});")
        return text, target

    def shift(self, amount, bits, out):
        """2^amount. Rust panics when the amount reaches the width."""
        if amount[0] == "number":
            if amount[1] >= bits:
                raise Unsupported("shift width")
            return str(2 ** amount[1])
        text, kind = self.emit(amount, out)
        if kind not in ("u32", "i32"):
            raise Unsupported("shift amount")
        text = self.bind(out, text)
        out.append(f"assert({text} < {bits});")
        self.helpers.add("pow2")
        return f"pow2({text})"

    def on_bin(self, out, want, operator, left, right):
        if operator in ("&", "<<", ">>"):
            value, kind = self.emit(left, out, None if operator == ">>" else want)
            if kind not in BITS:
                raise Unsupported(f"{operator} on {kind}")
            if operator == ">>":
                return f"({value} / {self.shift(right, BITS[kind], out)})", kind
            one = right[2][2] if operator == "&" and right[:2] == ("bin", "-") and right[2][:2] == ("bin", "<<") else None
            if not one or one[:2] != ("number", 1) or right[3][:2] != ("number", 1) \
                    or one[2] not in (None, kind) or right[3][2] not in (None, kind):
                raise Unsupported(f"{operator} outside the mask x & ((1 << p) - 1)")
            return f"({value} % {self.shift(right[2][3], BITS[kind], out)})", kind
        compare = LEVEL[operator] == 1
        hint = None if compare else want
        if left[0] == "number" and not left[2]:
            b_out = []
            kind = hint or self.emit(right, b_out)[1]
            if b_out:
                raise Unsupported("untyped literal before a checked operand")
            a = self.emit(left, out, kind)[0]
        else:
            a, kind = self.emit(left, out, hint)
        if kind not in MAX:
            raise Unsupported(f"{operator} on {kind}")
        b = self.emit(right, out, kind)[0]
        if compare:
            return f"{a} {operator} {b}", "bool"
        text = f"({a} {operator} {b})"
        if operator in "+*" and kind != "u64":
            text = self.bind(out, text)
            out.append(f"assert({text} <= {MAX[kind]});")
        return text, kind

    def on_if(self, out, want, condition, then, other):
        test = self.emit(condition, out, "bool")[0]
        if other is None or not want:
            raise Unsupported("if without a result")
        saved = dict(self.env)
        parts = []
        for block in (then, other):
            self.env = dict(saved)
            parts.append(self.block(block, want))
        self.env = saved
        return "\n".join([f"if {test} {{", *indent(parts[0]), "} else {", *indent(parts[1]), "}"]), want

    def block(self, items, want, again=None):
        """Lines of a block. In a loop, `again` holds the next call, the exit value and its type."""
        out = []
        for index, item in enumerate(items):
            rest = items[index + 1:]
            if item[0] in ("let", "const"):
                _, name, mutable, kind, value = item
                if again and name in again[2]:  # the next call would pass the inner variable
                    raise Unsupported(f"{name} is declared again inside a loop")
                text, kind = self.emit(value, out, kind)
                self.env[name] = (self.bind(out, text, name), kind, mutable)
            elif item[0] == "set":
                _, name, value = item
                if name not in self.env or not self.env[name][2]:
                    raise Unsupported(f"assignment to {name}")
                kind = self.env[name][1]
                text = self.emit(value, out, kind)[0]
                self.env[name] = (self.bind(out, text, name), kind, True)
            elif item[0] == "assert":
                out.append(f"assert({self.emit(item[1], out, 'bool')[0]});")
            elif item[0] == "loop":
                if again or len(rest) != 1 or rest[0][0] != "value" or rest[0][1][0] != "name":
                    raise Unsupported("loop that does not end in one variable")
                return out + [self.loop(item[1], rest[0][1][1], want)]
            elif item[0] == "if" and item[2:] == ([("break",)], None):
                if not again:
                    raise Unsupported("break outside a loop")
                test = self.emit(item[1], out, "bool")[0]
                leave = self.env[again[1]][0]
                return out + [f"if {test} {{", f"    {leave}", "} else {", *indent(self.block(rest, want, again)), "}"]
            elif not rest and not again and item[0] in ("if", "value"):
                text = self.emit(item if item[0] == "if" else item[1], out, want)[0]
                return out + text.split("\n")
            else:
                raise Unsupported(f"statement {item[0]}")
        if not again:
            raise Unsupported("block without a result")
        return out + [f"{again[0]}({', '.join(self.env[name][0] for name in again[2])})"]

    def loop(self, body, leave, want):
        """The changing variables become parameters. `break` returns the variable after the loop."""
        state = [name for name, (_, _, mutable) in self.env.items() if mutable]
        if leave not in state or self.env[leave][1] != want or "('break',)" not in repr(body):
            raise Unsupported("loop state")
        if any(self.env[v][1] == "bool" for v in state):
            raise Unsupported("bool as loop state")
        name = f"{self.name}_loop"
        start = f"{name}({', '.join(self.env[v][0] for v in state)})"
        saved = self.env, self.used
        # Constants and other fixed values are not visible inside: recompute constants there.
        fixed = [i for i in self.body if i[0] == "const"]
        self.env = {v: (v, saved[0][v][1], True) for v in state}
        self.used = set(state)
        lines = self.block(fixed + body, want, (name, leave, state))
        head = ", ".join(f"{v}: u64" for v in state)
        self.loops.append("\n".join([f"fn {name}({head}) -> u64 {{", *indent(lines), "}"]))
        self.env, self.used = saved
        return start

    def text(self):
        checks = [f"assert({n} <= {MAX[k]});" for n, k, _ in self.params if k in ("u32", "i32")]
        lines = checks + self.block(self.body, self.result)
        head = ", ".join(f"{n}: {'bool' if k == 'bool' else 'u64'}" for n, k, _ in self.params)
        result = "bool" if self.result == "bool" else "u64"
        return "\n\n".join(self.loops + ["\n".join([f"fn {self.name}({head}) -> {result} {{", *indent(lines), "}"])])


def indent(lines):
    return ["    " + line for part in lines for line in part.split("\n")]


def body_at(source, line, name):
    """Text of the function that starts on this line, without its indentation."""
    start = sum(len(part) for part in source.splitlines(True)[:line - 1])
    tokens = tokenize(source[start:])
    last = next(i for i in range(len(tokens)) if tokens[i][0] == "fn")
    if tokens[last + 1][0] != name:
        raise ValueError(f"line {line} does not start {name}")
    while tokens[last][0] != "{":
        last += 1
    depth = 1
    while depth:
        last += 1
        depth += {"{": 1, "}": -1}.get(tokens[last][0], 0)
    return source[start + tokens[0][1]:start + tokens[last][1] + 1]


def refusal(body, known):
    """The first thing the translator refuses in this body, or None if it accepts it."""
    try:
        Function(Parser(body).function(), known, set()).text()
    except Unsupported as error:
        return str(error)
    return None


def lower(files, selected=SELECTED):
    """Return the Crust source and one record per translated function."""
    known, helpers, texts, records = {}, set(), [], []
    for file, names in selected.items():
        source = files[file]
        tokens = tokenize(source)
        for name in names:
            start, end = find(source, tokens, name)
            body = source[start:end]
            try:
                tree = Parser(body).function()
                text = Function(tree, known, helpers).text()
            except Unsupported as error:
                raise Unsupported(f"{file}: {name}: {error}") from None
            known[name] = [kind for _, kind, _ in tree[1]], tree[2]
            line = source.count("\n", 0, start) + 1
            texts.append(f"// {file}:{line}\n{text}")
            records.append({"name": name, "signature": known[name], "file": f"src/{file}", "line": line,
                            "last_line": line + body.count("\n"),
                            "rust_sha256": hashlib.sha256(body.encode()).hexdigest()})
    head = [f"// Generated by lower.py from dtolnay/ryu {PIN}. Do not edit.",
            "// ryu is licensed under Apache-2.0 OR BSL-1.0."]
    if helpers:
        head += ["", "// Support helpers, not translated from ryu."]
        head += [HELPERS[name] + "\n" for name in sorted(helpers)]
    return "\n".join(head) + "\n" + "\n\n".join(texts) + "\n", records


if __name__ == "__main__":
    folder, target = map(Path, sys.argv[1:])
    crust, _ = lower({name: (folder / name).read_bytes().decode() for name in SELECTED})
    target.write_bytes(crust.encode())
