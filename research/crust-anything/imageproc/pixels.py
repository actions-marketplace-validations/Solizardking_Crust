"""Lower byte reductions and pointwise GrayImage loops on the pinned Rust subset.

Require a complete token match, including bindings, side effects and return values.
All generated expressions use only compiler-controlled names and checked literals.
"""
from rust_tokens import Tokens

MODES = ("Binary", "BinaryInverted", "Truncate", "ToZero", "ToZeroInverted")
IMAGE_ARGS = "pixels: u64, length: u64, cutoff: u64, mode: u64"


def _rotate(method, count):
    # A right rotation splits a byte at 2**count and moves the remainder
    # above the quotient. A left rotation negates the count modulo eight.
    divisor = 1 << ((count if method == "rotate_right" else -count) % 8)
    return f"byte / {divisor} + (byte % {divisor}) * {256 // divisor}"


def _fold(t, arg):
    t.expect("-> u8 { let mut")
    acc = t.identifier()
    t.expect(f"= {arg}; for")
    index = t.identifier()
    if len({acc, arg, index}) != 3:
        raise ValueError("shadowed byte-fold binding")
    t.expect("in")
    start = t.number(8)
    t.expect("..")
    stop = t.number(8)
    t.expect(f"{{ {acc} = cmp::")
    comparison = "<" if t.take("min", "max") == "min" else ">"
    t.expect(f"({acc}, {arg}.")
    method = t.take("rotate_right", "rotate_left")
    t.expect(f"({index})); }} {acc} }}")

    previous = "byte"
    lines = []
    for i in range(start, stop):
        lines.append(f"let r{i} = {_rotate(method, i)};")
        lines.append(f"let a{i} = if r{i} {comparison} {previous} {{ r{i} }} else {{ {previous} }};")
        previous = f"a{i}"
    return "\n    ".join([*lines, previous])


def _popcount_xor(t, arg):
    t.expect(f"-> u32 {{ ({arg} ^ {arg}.")
    method = t.take("rotate_right", "rotate_left")
    t.expect("(")
    shift = t.number(2**32 - 1)
    t.expect(")).count_ones() }")
    # Fuse XOR into the popcount. Each differing bit contributes exactly one.
    bits = [f"(if byte / {d} % 2 != other / {d} % 2 {{ 1 }} else {{ 0 }})"
            for d in (1 << i for i in range(8))]
    return f"let other = {_rotate(method, shift)};\n    " + " +\n    ".join(bits)


def _value(t, pixel, cutoff):
    token = t.take()
    if token == "*":
        t.take(pixel)
        return "sample"
    if token == cutoff:
        return "cutoff"
    if token.isdecimal() and int(token) <= 255:
        return str(int(token))
    raise ValueError("unsupported u8 branch result")


def _pointwise(t, image, cutoff, mode):
    t.expect(f"{{ match {mode} {{")
    arms = {}
    for _ in MODES:
        t.expect("ThresholdType::")
        variant = t.take(*MODES)
        if variant in arms:
            raise ValueError("duplicate threshold variant")
        t.expect("=> { for")
        pixel = t.identifier()
        if pixel in (image, cutoff, mode):
            raise ValueError("shadowed pixel-loop binding")
        t.expect(f"in {image}.iter_mut() {{ *{pixel} = if *{pixel}")
        op = t.take(">", ">=", "<", "<=", "==", "!=")
        t.expect(f"{cutoff} {{")
        yes = _value(t, pixel, cutoff)
        t.expect("} else {")
        no = _value(t, pixel, cutoff)
        t.expect("}; } }")
        arms[variant] = f"if sample {op} cutoff {{ {yes} }} else {{ {no} }}"
    t.expect("} }")

    # The loop has no inter-pixel dependencies. Its functional result consists
    # of disjoint byte lanes, so even summing eight 255s at their weights fits.
    cases = "\n".join(f"        {i} => {arms[v]}," for i, v in enumerate(MODES))
    lanes = [f"(if length > {i} {{ ca_map(ca_byte(pixels, {i}), cutoff, mode) * ca_weight({i}) }} else {{ 0 }})"
             for i in range(8)]
    packed = " +\n    ".join(lanes)
    return f"""fn ca_map(sample: u64, cutoff: u64, mode: u64) -> u64 {{
    match mode {{
{cases}
        _ => trap("unsupported threshold mode"),
    }}
}}

fn threshold_mut({IMAGE_ARGS}) -> u64 {{
    assert(ca_valid(pixels, length) && cutoff <= 255 && mode < {len(MODES)});
    {packed}
}}"""


def _threshold(t, name):
    image = t.identifier()
    t.expect(": &mut GrayImage," if name == "threshold_mut" else ": &GrayImage,")
    cutoff = t.identifier()
    t.expect(": u8,")
    mode = t.identifier()
    t.expect(": ThresholdType)")
    if len({image, cutoff, mode}) != 3:
        raise ValueError("duplicate parameter")
    if name == "threshold_mut":
        return _pointwise(t, image, cutoff, mode)

    t.expect("-> GrayImage { let mut")
    buf = t.identifier()
    if buf in (image, cutoff, mode):
        raise ValueError("shadowed image binding")
    t.expect(f"= {image}.clone();")
    callee = t.take("threshold_mut")
    t.expect(f"(&mut {buf}, {cutoff}, {mode}); {buf} }}")
    return f"fn {name}({IMAGE_ARGS}) -> u64 {{\n    {callee}(pixels, length, cutoff, mode)\n}}"


def translate(source: str, name: str) -> str:
    t = Tokens(source)
    t.expect("pub fn")
    t.take(name)
    t.expect("(")
    if name in ("min_shift", "count_transitions"):
        arg = t.identifier()
        t.expect(": u8)")
        body = _fold(t, arg) if name == "min_shift" else _popcount_xor(t, arg)
        result = f"fn {name}(byte: u64) -> u64 {{\n    assert(byte <= 255);\n    {body}\n}}"
    elif name in ("threshold", "threshold_mut"):
        result = _threshold(t, name)
    else:
        raise ValueError("unsupported pixel function")
    if t.peek() is not None:
        raise ValueError("unexpected trailing tokens")
    return result
