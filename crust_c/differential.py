"""Compare the Crust-C interpreter with GCC on generated integer kernels.

usage: python3 -m crust_c.differential [--seed N] [--functions N] [--out FILE]

Three separate questions, kept separate in the receipt:

* defined: the interpreter returns a value. GCC at -O0 and -O2 must print the
  same value, and UBSan must not object.
* undefined: the interpreter raises Undefined. A sample runs under UBSan and
  the receipt counts how many it reports, by kind. UBSan silence is recorded,
  never treated as agreement: an out-of-range signed cast, for one, is
  implementation-defined in C and UBSan does not report it.
* refused: sources outside the subset must raise CError.

The first failing functions, up to three, also get a `smallest` entry: a simpler function and
arguments that fail in the same build in the same way (see `crust_c.shrink`).

Two controls run the same comparison with deliberately wrong arithmetic. The
run fails unless both are caught. This is testing on generated inputs, not a
proof, and it says nothing about code from any other compiler.
"""

import argparse
import json
import random
import re
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from . import semantics, shrink
from .canon import sha256_text
from .errors import CError
from .frontend import lower_text
from .replay import find_gcc, gcc_version

SCHEMA = "crust/c-differential/v1"
TYPES = ("uint8", "uint16", "uint32", "uint64", "int32", "int64")
RETURNS = ("uint32", "uint64", "int32", "int64")
HEADER = "#include <stdint.h>\n"
SANITIZE = ["-fsanitize=undefined", "-fno-sanitize-recover=undefined"]
BUILDS = {"O0": ["-O0"], "O2": ["-O2"], "ubsan": ["-O0", *SANITIZE]}
REPORT_LIMIT = 20
SHRINK_LIMIT = 3

# (name, source, words expected in the diagnostic)
REFUSED = [
    ("octal literal", "uint64_t f(uint64_t a) { return a + 010; }", "octal"),
    ("binary literal", "uint64_t f(uint64_t a) { return a + 0b1; }", "binary"),
    ("long suffix", "uint64_t f(uint64_t a) { return a + 1ul; }", "suffix"),
    ("plain int", "int f(uint64_t a) { return 0; }", "int"),
    ("plain char", "char f(uint64_t a) { return 0; }", "char"),
    ("narrow complement", "int32_t f(uint8_t a) { return ~a; }", "complement"),
    ("signed bitwise", "int32_t f(int32_t a) { return a & a; }", "signed"),
    ("signed shift amount", "uint64_t f(uint64_t a, int32_t b) { return a << b; }", "shift"),
    ("mixed signed widths", "int64_t f(int32_t a, int64_t b) { return a + b; }", "signed widths"),
    ("signed wider than unsigned", "int64_t f(int64_t a, uint32_t b) { return a + b; }", "wider"),
    ("narrowing a signed value", "uint8_t f(uint8_t a) { return a + a; }", "cast"),
    ("explicit signed narrowing", "uint32_t f(int64_t a) { return (uint32_t)a; }", "cast"),
    ("float", "uint64_t f(uint64_t a) { float b = 1; return a; }", "floating"),
    ("pointer", "uint64_t f(uint64_t *a) { return 0; }", ""),
    ("while loop", "uint64_t f(uint64_t a) { while (a) { a = a - 1; } return a; }", "while"),
    ("recursion", "uint64_t f(uint64_t a) { return f(a); }", "recursion"),
    ("external call", "uint64_t f(uint64_t a) { return g(a); }", "external"),
    ("macro", "#define N 1\nuint64_t f(uint64_t a) { return N; }", "macros"),
    ("uninitialized read", "uint64_t f(uint64_t a) { uint64_t b; return b; }", "initialized"),
    ("missing return", "uint64_t f(uint64_t a) { if (a) { return 1; } }", "without returning"),
]


# Always included, so boundary cases and the controls never depend on the seed.
DIRECTED = [
    ("int64_t f(int32_t a, int32_t b, int32_t c) { return a / b; }", ("int32",) * 3,
     [(-7, 2, 0), (7, -2, 0), (-(1 << 31), 1, 0), (1, 0, 0), (-(1 << 31), -1, 0)]),
    ("int64_t f(int32_t a, int32_t b, int32_t c) { return a % b; }", ("int32",) * 3,
     [(-7, 2, 0), (7, -2, 0), (5, 0, 0)]),
    ("uint64_t f(uint64_t a, uint64_t b, uint64_t c) { return a + b * c; }", ("uint64",) * 3,
     [((1 << 64) - 1, 1, 1), (1, 1 << 63, 2), (0, 1 << 32, 1 << 32)]),
    ("uint64_t f(uint8_t a, uint8_t b, uint16_t c) { return a + b + c; }",
     ("uint8", "uint8", "uint16"), [(200, 100, 0), (255, 255, 65535)]),
    ("uint64_t f(uint64_t a, uint32_t b, uint32_t c) { return a << b >> c; }",
     ("uint64", "uint32", "uint32"), [(1, 63, 63), (3, 63, 0), (1, 64, 0), (1, 0, 64)]),
]


class DifferentialError(Exception):
    pass


def _bounds(name):
    width = int(name.lstrip("uint"))
    if name[0] == "u":
        return 0, (1 << width) - 1
    return -(1 << (width - 1)), (1 << (width - 1)) - 1


def _expr(rng, depth, names):
    if depth == 0 or rng.random() < 0.2:
        if rng.random() < 0.8:
            return rng.choice(names)
        return rng.choice(["0", "1", "2", "255", "0xFF", "256u", "65535u", "0x80000000u",
                           "4294967296ll", "18446744073709551615ull", "1000003"])
    sub = lambda: _expr(rng, depth - 1, names)
    pick = rng.random()
    if pick < 0.10:
        return f"({rng.choice('-+~!')}{sub()})"
    if pick < 0.22:
        return f"({sub()} {rng.choice(['<<', '>>'])} {rng.choice([0, 1, 7, 8, 31, 32, 63, 64])}u)"
    if pick < 0.36:
        cast = rng.choice([*(f"{t}_t" for t in TYPES), "unsigned __int128"])
        return f"(({cast}){sub()})"
    op = rng.choice(["+", "-", "*", "/", "%", "&", "|", "^",
                     "<", ">", "<=", ">=", "==", "!=", "&&", "||"])
    return f"({sub()} {op} {sub()})"


def _source(rng):
    params = [rng.choice(TYPES) for _ in "abc"]
    ret = rng.choice(RETURNS)
    shape = rng.randrange(4)
    if shape == 0:
        body = f"return {_expr(rng, 3, 'abc')};"
    elif shape == 1:
        body = f"{rng.choice(TYPES)}_t t = {_expr(rng, 2, 'abc')}; return {_expr(rng, 2, 'abct')};"
    elif shape == 2:
        body = (f"if ({_expr(rng, 1, 'abc')}) {{ return {_expr(rng, 2, 'abc')}; }} "
                f"return {_expr(rng, 2, 'abc')};")
    else:
        body = (f"uint64_t s = 0; for (uint64_t i = 0; i < {rng.randint(1, 5)}; i++) "
                f"{{ s = s + {_expr(rng, 1, 'abci')}; }} return s;")
    decls = ", ".join(f"{t}_t {n}" for t, n in zip(params, "abc"))
    return f"{ret}_t f({decls}) {{ {body} }}", params


def _arguments(rng, params):
    args = {}
    for name, typ in zip("abc", params):
        low, high = _bounds(typ)
        args[name] = rng.choice([low, high, 0, 1, high // 2 + 1, low + 1 if low else 2,
                                 rng.randint(low, high), rng.randint(0, min(high, 300))])
    return args


def generate(seed, functions, per_function=6):
    """Deterministic accepted kernels, their cases, and refusal counts."""
    rng = random.Random(seed)
    kernels, refused = [], 0
    for source, params, cases in DIRECTED:
        kernels.append({"source": source, "params": list(params),
                        "ir": lower_text(HEADER + source + "\n"),
                        "args": [dict(zip("abc", case)) for case in cases]})
    while len(kernels) < functions + len(DIRECTED):
        source, params = _source(rng)
        try:
            ir = lower_text(HEADER + source + "\n")
        except CError:
            refused += 1                    # the generator does not track the subset
            continue
        kernels.append({"source": source, "params": params, "ir": ir,
                        "args": [_arguments(rng, params) for _ in range(per_function)]})
    return kernels, refused


def classify(kernels, evaluate=semantics.evaluate):
    defined, undefined = [], []
    for index, kernel in enumerate(kernels):
        for args in kernel["args"]:
            try:
                defined.append((index, args, evaluate(kernel["ir"], "f", args) % (1 << 64)))
            except semantics.Undefined as exc:
                undefined.append((index, args, exc.kind))
    return defined, undefined


def _literal(typ, value):
    if value == -(1 << 63):
        return "(-9223372036854775807ll - 1)"
    return f"(({typ}_t){value}{'ull' if value >= 1 << 63 else 'll'})"


def _program(kernels, cases):
    lines = [HEADER, "#include <stdio.h>\n#include <stdlib.h>\n"]
    for index in sorted({case[0] for case in cases}):
        lines.append(kernels[index]["source"].replace("_t f(", f"_t f{index}(", 1) + "\n")
    lines.append("static uint64_t run(int n) {\n  switch (n) {\n")
    for n, (index, args, _) in enumerate(cases):
        call = ", ".join(_literal(t, args[name])
                         for name, t in zip("abc", kernels[index]["params"]))
        lines.append(f"  case {n}: return (uint64_t)f{index}({call});\n")
    lines.append("  }\n  return 0;\n}\n"
                 "int main(int argc, char **argv) {\n"
                 "  int from = atoi(argv[1]), to = atoi(argv[2]);\n"
                 "  for (int n = from; n < to; n++)\n"
                 '    { printf("%llu\\n", (unsigned long long)run(n)); fflush(stdout); }\n'
                 "  return 0;\n}\n")
    return "".join(lines)


def _build(gcc, root, name, text, flags):
    source, binary = root / f"{name}.c", root / name
    source.write_text(text, encoding="utf-8")
    done = subprocess.run([gcc, "-std=c11", "-w", *flags, "-o", str(binary), str(source)],
                          capture_output=True, text=True, timeout=600)
    if done.returncode:
        raise DifferentialError("gcc refused a generated kernel: " + done.stderr.strip()[:600])
    return binary


def _run(binary, start, stop):
    return subprocess.run([str(binary), str(start), str(stop)],
                          capture_output=True, text=True, timeout=120)


def _describe(kernels, case, got):
    index, args, want = case
    return {"source": kernels[index]["source"], "args": args, "interpreter": want, "gcc": got}


def check_defined(kernels, defined, outputs):
    """Mismatches between interpreter values and one GCC run."""
    return [_describe(kernels, case, got) for case, got in zip(defined, outputs)
            if case[2] != got]


def _failure_kind(done, want):
    """None if one case agrees, else what went wrong, without its numbers and types."""
    if done.returncode or done.stderr:
        message = done.stderr.partition("runtime error: ")[2].partition("\n")[0]
        return "stopped: " + (re.sub(r"'[^']*'|-?\d+", "_", message) or f"exit {done.returncode}")
    return None if done.stdout.split() == [str(want)] else "value"


def _shrink_failure(gcc, root, failure):
    """A simpler source and arguments with the same failure, or None if it needs the other cases."""
    flags = BUILDS[failure["build"]]
    answers = {}

    def usable(case):
        source, args = shrink.render(case)
        try:
            ir = lower_text(HEADER + source + "\n")
            want = semantics.evaluate(ir, "f", args) % (1 << 64)
        except (CError, semantics.Undefined):
            return False
        answers[case] = {"source": source, "params": case[1]}, args, want
        return True

    def kinds(cases):
        rows = [answers[case] for case in cases]
        text = _program([row[0] for row in rows], [(n, args, want) for n, (_, args, want) in enumerate(rows)])
        try:
            binary = _build(gcc, root, "shrink", text, flags)
        except DifferentialError:                   # GCC refuses one of them: ask one at a time
            return [None] if len(cases) == 1 else [kinds([case])[0] for case in cases]
        return [_failure_kind(_run(binary, n, n + 1), row[2]) for n, row in enumerate(rows)]

    start = shrink.parse(failure["source"], failure["args"])
    kind = kinds([start])[0] if usable(start) else None
    if kind is None:
        return None
    case = shrink.shrink(start, usable, lambda cases: [k == kind for k in kinds(cases)])
    if case is None:
        return None
    _, args, want = answers[case]
    return {"source": shrink.render(case)[0], "args": args, "interpreter": want, "failure": kind}


def _controls(kernels, outputs, defined):
    """Wrong arithmetic must be noticed on the same cases."""
    positions = {(i, json.dumps(a, sort_keys=True)): v
                 for (i, a, _), v in zip(defined, outputs)}

    def caught():
        wrong, _ = classify(kernels)
        return sum(positions.get((i, json.dumps(a, sort_keys=True)), v) != v for i, a, v in wrong)

    found = {}
    original = semantics._tdiv
    semantics._tdiv = lambda a, b: a // b                       # floors instead of truncating
    try:
        found["floor_signed_division"] = caught()
    finally:
        semantics._tdiv = original
    original = semantics._wrap
    semantics._wrap = lambda value, typ: (                      # saturates instead of wrapping
        min(max(value, typ.lo()), typ.hi()) if not typ.signed else original(value, typ))
    try:
        found["saturating_unsigned"] = caught()
    finally:
        semantics._wrap = original
    return found


def run(seed=1, functions=1500, undefined_sample=300):
    gcc = find_gcc()
    if gcc is None:
        raise DifferentialError("gcc not found")
    failures = []

    refused = 0
    for name, source, words in REFUSED:
        try:
            lower_text(HEADER + source + "\n")
        except CError as exc:
            if words in exc.message:
                refused += 1
            else:
                failures.append({"refusal": name, "message": exc.message})
        else:
            failures.append({"refusal": name, "message": "accepted"})

    kernels, generated_refused = generate(seed, functions)
    defined, undefined = classify(kernels)
    with tempfile.TemporaryDirectory(prefix="crust-c-diff-") as tmp:
        root = Path(tmp)
        text = _program(kernels, defined)
        outputs = None
        for name, flags in BUILDS.items():
            done = _run(_build(gcc, root, name, text, flags), 0, len(defined))
            got = [int(line) for line in done.stdout.split()]
            if done.returncode or done.stderr or len(got) != len(defined):
                stopped = min(len(got), len(defined) - 1)
                failures.append({"build": name, "stderr": done.stderr[:300],
                                 **_describe(kernels, defined[stopped], None)})
                continue
            failures += [{"build": name, **row} for row in check_defined(kernels, defined, got)]
            outputs = outputs or got
        first = {}                                  # one failure per function
        for failure in failures[:REPORT_LIMIT]:
            if "build" in failure:
                first.setdefault(failure["source"], failure)
        for failure in list(first.values())[:SHRINK_LIMIT]:
            failure["smallest"] = _shrink_failure(gcc, root, failure)
        controls = _controls(kernels, outputs, defined) if outputs else {}

        sample = random.Random(seed).sample(undefined, min(undefined_sample, len(undefined)))
        reported, silent = Counter(), Counter()
        if sample:
            binary = _build(gcc, root, "undefined", _program(kernels, sample), ["-O0", *SANITIZE])
            for n, (_, _, kind) in enumerate(sample):
                done = _run(binary, n, n + 1)
                (reported if done.returncode and "runtime error" in done.stderr else silent)[kind] += 1

    for name, count in controls.items():
        if not count:
            failures.append({"control": name, "message": "wrong arithmetic was not caught"})
    if not controls:
        failures.append({"control": "all", "message": "controls did not run"})
    target = subprocess.run([gcc, "-dumpmachine"], capture_output=True, text=True).stdout.strip()
    return {
        "schema": SCHEMA,
        "result": {
            "seed": seed,
            "functions": functions,
            "directed_functions": len(DIRECTED),
            "kernels_sha256": sha256_text("\n".join(k["source"] for k in kernels)),
            "generated_outside_subset": generated_refused,
            "defined": {"cases": len(defined), "builds": ["O0", "O2", "O0+ubsan"]},
            "undefined": {
                "cases": len(undefined),
                "kinds": dict(sorted(Counter(kind for _, _, kind in undefined).items())),
                "sampled": len(sample),
                "ubsan_reported": dict(sorted(reported.items())),
                "ubsan_silent": dict(sorted(silent.items())),
            },
            "refused": {"cases": len(REFUSED), "as_expected": refused},
            "controls_caught": controls,
            "failures": failures[:REPORT_LIMIT],
            "failure_count": len(failures),
            "passed": not failures,
        },
        "environment": {"gcc": gcc_version(gcc), "target": target},
        "scope": "generated integer kernels on one compiler and target; testing, not a proof",
    }


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--functions", type=int, default=1500)
    p.add_argument("--out", type=Path)
    args = p.parse_args(argv)
    try:
        receipt = run(args.seed, args.functions)
    except DifferentialError as exc:
        print(f"crust: {exc}", file=sys.stderr)
        return 3
    text = json.dumps(receipt, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0 if receipt["result"]["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
