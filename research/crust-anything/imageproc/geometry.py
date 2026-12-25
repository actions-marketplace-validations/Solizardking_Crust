"""Specialize a bounded image loop over symbolic pixel identities.

Parse the complete supported Rust grammar. At each shape, dimensions and
loop indices are static. Pixel values remain opaque. Executing the moves
on source indices yields a permutation, checked before emitting Crust.
"""
from itertools import product
import operator

from rust_tokens import Tokens

SHAPES = [(w, h) for w, h in product(range(9), repeat=2) if w * h <= 8]
ARGS = "pixels: u64, width: u64, height: u64"
GUARD = "assert(width <= 8 && height <= 8 && ca_valid(pixels, width * height));"


def _expr(t, limit=0):
    """Left-associative subset of checked u32 coordinate arithmetic."""
    if t.peek() == "(":
        t.take()
        left = _expr(t)
        t.expect(")")
    elif (t.peek() or "?").isdecimal():
        left = t.number(8)
    else:
        left = t.identifier()
        if t.peek() == ".":
            if left != "image":
                raise ValueError("unknown image receiver")
            t.take()
            left = "$" + t.take("width", "height")
            t.expect("()")
    prec = {"-": 1, "+": 1, "/": 2, "%": 2}
    while prec.get(t.peek(), 0) > limit:
        op = t.take()
        left = op, left, _expr(t, prec[op])
    return left


def _pair(t):
    t.expect("(")
    a = _expr(t)
    t.expect(",")
    b = _expr(t)
    return a, b


def _block(t, output):
    """Read loops, immutable lets, reads and writes; reject all other effects."""
    t.expect("{")
    result = _statements(t, output, "}")
    t.expect("}")
    return result


def _statements(t, output, end):
    body = []
    while t.peek() != end:
        head = t.take("for", "if", "let", output)
        if head == "for":
            var = t.identifier()
            t.expect("in 0..")
            body.append(("for", var, _expr(t), _block(t, output)))
        elif head == "if":
            a = _expr(t)
            t.expect("!=")
            body.append(("if", a, _expr(t), _block(t, output)))
        elif head == "let":
            name = t.identifier()
            t.expect("=")
            if t.peek() == "*":
                t.expect("*image.get_pixel")
                body.append(("read", name, _pair(t)))
                t.expect(")")
            else:
                body.append(("let", name, _expr(t)))
            t.expect(";")
        else:
            t.expect(".put_pixel")
            dest = _pair(t)
            t.expect(",")
            if t.peek() == "*":
                t.expect("*image.get_pixel")
                value = _pair(t)
                t.expect(")")
            else:
                value = t.identifier()
            body.append(("write", dest, value))
            t.expect(");")
    return body


def _eval(expr, scope):
    if isinstance(expr, int):
        return expr
    if isinstance(expr, str):
        return scope[expr]
    op, lhs, rhs = expr
    a, b = _eval(lhs, scope), _eval(rhs, scope)
    if op in ("/", "%") and not b:
        raise ValueError("zero divisor in coordinate")
    operations = {"-": operator.sub, "+": operator.add, "/": operator.floordiv, "%": operator.mod}
    value = operations[op](a, b)
    if not 0 <= value < 2**32:
        raise ValueError("coordinate overflow")
    return value


def _route(body, width, height, dims):
    scope = {"$width": width, "$height": height, "width": width, "height": height}
    src = list(range(width * height))
    w, h = (_eval(expr, scope) for expr in dims) if dims else (width, height)
    if w * h != len(src) or max(w, h) > 8:
        raise ValueError("incompatible target shape")
    dst = [None] * len(src) if dims else src

    def index(pair, pitch, rows, env):
        x, y = (_eval(e, env) for e in pair)
        if x >= pitch or y >= rows:
            raise ValueError("out-of-bounds pixel access")
        return y * pitch + x

    def execute(stmts, env, pixels):
        for kind, a, b, *tail in stmts:
            if kind == "for":
                stop = _eval(b, env)
                if stop > 8:
                    raise ValueError("unsupported loop bound")
                for i in range(stop):
                    execute(tail[0], {**env, a: i}, pixels.copy())
            elif kind == "if":
                if _eval(a, env) != _eval(b, env):
                    execute(tail[0], env.copy(), pixels.copy())
            elif kind == "read":
                pixels[a] = src[index(b, width, height, env)]
            elif kind == "let":
                env[a] = _eval(b, env)
            elif kind == "write":
                value = pixels[b] if isinstance(b, str) else src[index(b, width, height, env)]
                dst[index(a, w, h, env)] = value

    execute(body, scope, {})
    if set(dst) != set(range(len(src))):
        raise ValueError("writes are not a complete permutation")
    # Base-eight digit j is the source byte to copy to output byte j.
    return sum(i * 8**j for j, i in enumerate(dst)), 16 * w + h


def _table(name, entries):
    cases = "\n".join(f"        {16*w+h} => {value},  // {w} x {h}" for (w, h), value in entries)
    return f"""fn {name}(width: u64, height: u64) -> u64 {{
    assert(width <= 8 && height <= 8);
    match width * 16 + height {{
{cases}
        _ => trap("unsupported shape"),
    }}
}}"""


def translate(source, name):
    t = Tokens(source)
    t.expect(f"pub fn {name}<P>(image: &")
    mutable = t.peek() == "mut"
    if mutable:
        t.take()
    t.expect("Image<P>)")
    if not mutable:
        t.expect("-> Image<P>")
    t.expect("where P: Pixel, {")
    dims = None
    if not mutable:
        t.expect("let")
    if not mutable and t.peek() == "mut":
        t.expect("mut out = image.clone();")
        callee = t.take(name + "_mut")
        t.expect("(&mut out); out }")
        target = f"""fn {name}({ARGS}) -> u64 {{
    {callee}(pixels, width, height)
}}

fn {name}_shape(width: u64, height: u64) -> u64 {{
    {callee}_shape(width, height)
}}"""
    else:
        if mutable and t.peek() == "let":
            t.take()
        if t.peek() == "(":
            t.expect("(width, height) = image.dimensions();")
        output = "image"
        if not mutable:
            t.expect("let mut")
            output = t.identifier()
            t.expect("= Image::new")
            dims = _pair(t)
            t.expect(");")
        # Parse a sequence up to the final top-level return or closing brace.
        stmts = _statements(t, output, "}" if mutable else output)
        if not mutable:
            t.take(output)
        t.expect("}")
        rows = [(shape, _route(stmts, *shape, dims)) for shape in SHAPES]
        routes = _table(name + "_route", [(s, r) for s, (r, _) in rows])
        # Preserve the output shape even when one axis is zero. Compress
        # the table only after checking the rule over the whole domain.
        shapes = _table(name + "_shape", [(s, d) for s, (_, d) in rows])
        for rule, expr in [(lambda x, y: 16*x + y, "16 * width + height"),
                           (lambda x, y: 16*y + x, "16 * height + width")]:
            if all(rule(*s) == d for s, (_, d) in rows):
                shapes = f"""fn {name}_shape(width: u64, height: u64) -> u64 {{
    assert(width <= 8 && height <= 8 && width * height <= 8);
    {expr}
}}"""
                break
        target = f"""{routes}

{shapes}

fn {name}({ARGS}) -> u64 {{
    {GUARD}
    ca_shuffle(pixels, {name}_route(width, height), width * height)
}}"""
    if t.peek() is not None:
        raise ValueError("trailing syntax")
    return target
