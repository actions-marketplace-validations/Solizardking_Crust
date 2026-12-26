"""Compare generated Crust with the output of the original Rust functions.

Both Crust backends run every row: the reference interpreter and generated Python.
Trap rows with a negative i32 argument cannot be written as u64. They are counted, not run.
Rows are split over worker processes. The report does not depend on the split. Linux only (fork).
"""
import multiprocessing
import os
from collections import Counter

from compiler.codegen_py import generate_python
from compiler.interp import CrustTrap, call, load_module

CHUNK = 5000
STATE = {}


def rows(text):
    result = []
    for line in text.splitlines():
        name, args, value = line.split("\t")
        result.append((name, [int(a) for a in args.split(",")], value))
    return result


def value(text):
    return {"true": True, "false": False}[text] if text in ("true", "false") else int(text)


def python_backend(source):
    """Functions of the generated Python and the exceptions that mean a Crust trap."""
    space = {}
    exec(compile(generate_python(load_module(source), {}), "<generated>", "exec"), space)
    traps = tuple(v for v in space.values() if isinstance(v, type) and issubclass(v, Exception))
    if not traps:
        raise ValueError("generated Python declares no trap type")
    return space, traps


def backends(source):
    module = load_module(source)
    space, traps = python_backend(source)
    return {
        "interpreter": (lambda name, args: call(module, name, *args), (CrustTrap,)),
        "python": (lambda name, args: space[name](*args), traps),
    }


def matches(run, trap_types, row):
    """Whether one Crust call agrees with Rust, and what it did."""
    name, args, text = row
    try:
        got = run(name, args)
    except trap_types as error:
        return text == "panic", f"trap: {error}"
    want = None if text == "panic" else value(text)
    return type(got) is type(want) and got == want, str(got)


def _start(source, normal, traps):
    STATE.update(run=backends(source), normal=normal, traps=traps)


def _part(job):
    label, kind, start = job
    run, trap_types = STATE["run"][label]
    good, bad = Counter(), []
    for row in STATE[kind][start:start + CHUNK]:
        same, got = matches(run, trap_types, row)
        if same:
            good[row[0]] += 1
        else:
            bad.append([*row, got])
    return label, kind, good, bad


def compare(source, normal, traps):
    if any(r[2] == "panic" for r in normal) or any(r[2] != "panic" for r in traps):
        raise ValueError("a normal row panics or a trap row does not")
    negative = Counter(r[0] for r in traps if min(r[1]) < 0)
    usable = [r for r in traps if min(r[1]) >= 0]
    jobs = [(label, kind, start) for label in ("interpreter", "python")
            for kind, data in (("normal", normal), ("traps", usable))
            for start in range(0, len(data), CHUNK)]
    total = {(label, kind): Counter() for label, kind, _ in jobs}
    bad = {"interpreter": [], "python": []}
    workers = max(1, (os.cpu_count() or 2) // 2)
    with multiprocessing.get_context("fork").Pool(workers, _start, (source, normal, usable)) as pool:
        for label, kind, good, wrong in pool.imap(_part, jobs):
            total[label, kind].update(good)
            bad[label] += wrong
    return {label: {
        "equal": sum(total[label, "normal"].values()),
        "equal_by_function": dict(sorted(total[label, "normal"].items())),
        "trapped": sum(total[label, "traps"].values()),
        "trapped_by_function": dict(sorted(total[label, "traps"].items())),
        "negative_i32_not_representable": sum(negative.values()),
        "mismatches": len(wrong), "first_mismatches": wrong[:10],
    } for label, wrong in bad.items()}
