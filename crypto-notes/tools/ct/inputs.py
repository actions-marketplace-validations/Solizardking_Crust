"""Classes of inputs, and the tables that the tools read.

A table has groups of MEMBERS records.  In a group one secret input takes values of one class and all other
inputs are random.  REFERENCE groups are random throughout: all classes are compared with them, and the
differences among them give the error.  All random values are drawn anew for each table.

Bytes get the classes of octets() and a list of cases gets one class a case.  Inputs of more
structure get them from a Python file with one or both of these functions (r is a random.Random):

    classes(set, op, name, size, r)   {class: function that draws the bytes}, with "random" among them; None: the default
    relations(set, op, plain, r)      {class: function that draws the list of all inputs}; plain() draws a random list
"""
import importlib.util
import random
import re
import struct

MEMBERS, REFERENCE = 8, 16
# name: (delay byte of sample.c, delay in steps, share of the calls that get it)
DELAYS = {"delay:+1": (1, 1, 1.0), "delay:+4": (2, 4, 1.0), "delay:-16": (4, -16, 1.0), "delay:+64": (16, 64, 1.0),
          "delay:late": (8, 64, 1 / 16)}


def patterns(m, r, limbs=()):
    """Classes of integers in [1, m-1], m odd or a power of two: name -> function that draws a member."""
    bits = (m - 1).bit_length()
    below = lambda v: v if v < m else v & ((1 << (bits - 1)) - 1)
    repeat = lambda d, w: below(d * (((1 << -(-bits // w) * w) - 1) // ((1 << w) - 1)) & ((1 << bits) - 1))
    sparse = lambda: sum(1 << i for i in r.sample(range(bits - 1), min(8, bits // 4)))
    block = lambda: ((1 << r.randrange(bits // 8 + 1, bits // 4 + 2)) - 1) << r.randrange(bits // 2)
    fixed, half = r.randrange(1, m), bits // 2
    c = {
        "random": lambda: r.randrange(1, m),  # the null class
        "fixed": lambda: fixed,               # dudect's fixed class
        "1": lambda: 1, "-1": lambda: m - 1, "1/2": lambda: (m + 1) // 2,
        "one-bit": lambda: 1 << r.randrange(bits - 1),
        "ones-below": lambda: (1 << r.randrange(1, bits)) - 1,
        "sparse": sparse, "dense": lambda: m - sparse(),
        "high-half-zero": lambda: r.randrange(1, 1 << half),
        "low-half-zero": lambda: r.randrange(1, m >> half) << half,
        "0101": lambda: repeat(1, 2),
        "block-zero": lambda: r.randrange(1, m) & ~block() or 1,
        "block-ones": lambda: below(r.randrange(1, m) | block()),
    }
    for name, w in [("bytes", 8), ("words", 64)] + [(f"limbs-{w}", w) for w in limbs]:
        if w < bits:
            c[name + "-equal"] = lambda w=w: repeat(r.randrange(1, 1 << w), w)
    return c


def integers(m, size, r, order="little", zero=True, limbs=()):
    """Integers below m in size bytes."""
    c = patterns(m, r, limbs) | ({"0": lambda: 0} if zero else {})
    return {k: lambda f=f: f().to_bytes(size, order) for k, f in c.items()}


def octets(size, r):
    """Any size bytes."""
    return integers(256 ** size, size, r) | {"random": lambda: r.randbytes(size)}


def vectors(low, high, count, width, r):
    """count integers in [low, high], width bytes each (little-endian, two's complement), such as coefficients."""
    any, fixed = lambda: r.randint(low, high), [r.randint(low, high) for _ in range(count)]
    zero = min(max(0, low), high)
    near = lambda v, k: lambda: min(max(v + r.randint(-k, k), low), high)
    each = {"random": any, "0": lambda: zero, "low": lambda: low, "high": lambda: high, "middle": lambda: (low + high) // 2,
            "ends": lambda: r.choice((low, high)), "small": near(zero, 2), "sparse": lambda: any() if r.random() < 1 / 16 else zero}
    c = {k: lambda f=f: [f() for _ in range(count)] for k, f in each.items()}
    c |= {"fixed": lambda: fixed, "equal": lambda: [any()] * count,
          "half-zero": lambda: [any() if 2 * i < count else zero for i in range(count)]}
    return {k: lambda f=f: b"".join((v % 256 ** width).to_bytes(width, "little") for v in f()) for k, f in c.items()}


def own(path):
    """The file of classes, or None."""
    if path:
        spec = importlib.util.spec_from_file_location("classes", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


def draws(set, op, inputs, r, given):
    """Per input of the list in ct.h: its name and its classes."""
    for name, mark, size in re.findall(r"([^,:=]+)([:=])([^,]+)", inputs):
        if not size.isdigit():
            c = {k: lambda i=i: bytes([i]) for i, k in enumerate(size.split("|"))}
            first = c.pop(size.split("|")[0])
            assert "random" not in c, "only the first case may be called random"
            c = {"random": first} | c
        else:
            c = hasattr(given, "classes") and given.classes(set, op, name, int(size), r) or octets(int(size), r)
        if mark == "=":
            c = {"random": lambda one=c["random"](): one}
        yield name, c


def pack(records):
    assert len({len(x) for x in records}) == 1, "records differ in length"
    return struct.pack("<II", len(records), len(records[0]) - 1) + b"".join(records)


def table(set, op, inputs, seed, given=None, only="", members=MEMBERS, skip=lambda name: False):
    """Returns the table's bytes and the names of its groups; record i is in group i // members.
    Classes that do not match the regular expression only, or that skip names, are left out."""
    r = random.Random(f"{set} {op} {seed}")
    args = list(draws(set, op, inputs, r, given))
    plain = lambda: [c["random"]() for _, c in args]
    groups = [(f"ref:{i}", 0, plain) for i in range(REFERENCE)] + [(name, d[0], plain) for name, d in DELAYS.items()]
    secret = [(i, name, c) for i, (name, c) in enumerate(args) if name[0].isupper()]
    for i, name, c in secret:
        groups += [(f"{name}:{k}", 0, lambda i=i, f=f: (lambda a: a[:i] + [f()] + a[i + 1:])(plain())) for k, f in c.items()]
    if len(args) > 1:
        groups.append(("all:fixed", 0, lambda one=plain(): one))
    if hasattr(given, "relations"):
        groups += [("rel:" + k, 0, f) for k, f in given.relations(set, op, plain, r).items()]
    groups = [g for g in groups if g[0].startswith(("ref:", "delay:")) or re.search(only, g[0]) and not skip(g[0])]
    return pack([bytes([delay]) + b"".join(draw()) for _, delay, draw in groups for _ in range(members)]), [g[0] for g in groups]


def randoms(set, op, inputs, records, given=None):
    """A table of random records alone."""
    args = list(draws(set, op, inputs, random.Random(f"{set} {op}"), given))
    return pack([b"\0" + b"".join(c["random"]() for _, c in args) for _ in range(records)])


def chosen(adapter, listing, only):
    """The lines of the listing, split, whose first three words match only.  An adapter of which nothing is chosen is named."""
    found = [x for x in map(str.split, listing.splitlines()) if re.search(only, " ".join(x[:3]))]
    if not found:
        print("not chosen:", adapter)
    return found


def expressions(path):
    """The regular expressions of an --accept file; # begins a comment at the start of a line or between spaces."""
    return [r for l in (open(path) if path else ()) if (r := re.split(r"^\s*#|\s#(\s|$)", l)[0].strip())]
