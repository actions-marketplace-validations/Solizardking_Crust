"""Cut a failing differential case down to a small one that fails the same way.

`crust_c.differential` finds failures in random functions, which are hard to
read. This removes parts of the function and lowers its numbers while the same
build still disagrees with the interpreter in the same way.

A candidate counts only if Crust-C accepts it and the interpreter returns a
value for it. Otherwise shrinking could wander from a real disagreement into
undefined C. The search is greedy and has a round limit, so the result is small
but not always the smallest possible. The same input gives the same result.
"""

import re

TOKEN = re.compile(r"\w+|<<|>>|<=|>=|==|!=|&&|\|\||\+\+|\S")
FUNCTION = re.compile(r"(\w+)_t f\((.*?)\) \{ (.*) \}")
NAMES = "abc"
BATCH = 150
ROUNDS = 80


def parse(source, args):
    """(return type, parameter types, body tokens, argument values)"""
    ret, params, body = FUNCTION.fullmatch(source).groups()
    types = tuple(p.split()[0][:-2] for p in params.split(", ")) if params != "void" else ()
    return ret, types, tuple(TOKEN.findall(body)), tuple(args[n] for n in NAMES[:len(types)])


def render(case):
    ret, types, body, values = case
    params = ", ".join(f"{t}_t {n}" for t, n in zip(types, NAMES)) or "void"
    text = re.sub(r"(?<=\() | (?=[);])", "", " ".join(body))
    return f"{ret}_t f({params}) {{ {text} }}", dict(zip(NAMES, values))


def _rank(case):
    """Smaller is simpler. Every accepted step lowers it, so shrinking ends."""
    _, types, body, values = case
    return (len(body), len(types), sum(map(len, body)), sum(map(abs, values)),
            sum(v < 0 for v in values), body, values)


def _bodies(body):
    size = len(body)
    for start in range(size):                       # drop any run of tokens
        for stop in range(start + 1, size + 1):
            yield body[:start] + body[stop:]
    for start, token in enumerate(body):            # keep a single return
        if token == "return":
            yield body[start:body.index(";", start) + 1]
    opened = []
    for stop, token in enumerate(body):             # replace ( ... ) by a part of it
        if token == "(":
            opened.append(stop)
        elif token == ")":
            start = opened.pop()
            for i in range(start + 1, stop):
                for j in range(i + 1, stop + 1):
                    yield body[:start] + body[i:j] + body[stop + 1:]
    for i, token in enumerate(body):                # simplify a number or a name
        if token[0].isdigit() or token in (*NAMES, "i", "t"):
            for new in ("0", "1", "2"):
                yield body[:i] + (new,) + body[i + 1:]


def _smaller_values(value):
    yield from range(-3, 4)                         # halving alone can miss these, by parity
    step = abs(value)
    while step:
        yield value - step if value > 0 else value + step
        step //= 2


def candidates(case):
    """Simpler cases, simplest first. Many are not valid C; the caller drops them."""
    ret, types, body, values = case
    found = {(ret, types, new, values) for new in _bodies(body)}
    for n, name in enumerate(NAMES[:len(types)]):
        if name not in body:                        # drop an unused parameter
            shifted = tuple(NAMES[NAMES.index(t) - 1] if t in NAMES[n + 1:] else t for t in body)
            found.add((ret, types[:n] + types[n + 1:], shifted, values[:n] + values[n + 1:]))
        for new in _smaller_values(values[n]):
            found.add((ret, types, body, values[:n] + (new,) + values[n + 1:]))
    rank = _rank(case)
    return sorted((c for c in found if _rank(c) < rank), key=lambda c: (_rank(c), c[1]))


def shrink(case, usable, failing):
    """The simplest case found, or None if `case` does not fail on its own.

    `usable(case)` says whether a candidate may be tried. `failing(cases)`
    returns one bool per case, so that many can share a compiler run.
    """
    if not failing([case])[0]:
        return None
    for _ in range(ROUNDS):
        batch, better = [], None
        for candidate in candidates(case):
            if usable(candidate):
                batch.append(candidate)
            if len(batch) == BATCH:
                better = _first(batch, failing)
                batch = []
                if better:
                    break
        better = better or _first(batch, failing)
        if better is None:
            break
        case = better
    return case


def _first(batch, failing):
    """The simplest failing case that also fails when it is compiled alone."""
    if not batch:
        return None
    return next((c for c, bad in zip(batch, failing(batch)) if bad and failing([c])[0]), None)
