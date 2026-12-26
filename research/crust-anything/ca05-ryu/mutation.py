"""Change one token at a time and check that the comparison notices.

Rust mutants change one of the 17 function bodies before translation. Helper mutants change the
two support helpers. Every mutant must be refused by the translator, or disagree with a recorded
Rust row, or appear by name in the list of survivors. Linux only (fork).
"""
import multiprocessing
import os
import re

import lower as translator
from compare import matches, python_backend

SWAP = {">=": ">", ">": ">=", "<=": "<", "<": "<=", "==": "!=", "!=": "==",
        "+": "-", "-": "+", "*": "+", "/": "%", "%": "/", "+=": "="}
STATE = {}


def mutants(text):
    """(description, changed text) for each literal +1 / -1 and each swapped operator."""
    for word, at in translator.tokenize(text):
        number = re.fullmatch(r"(\d[\d_]*?)(_?(?:u32|u64|i32))?", word)
        if number:
            n = int(number[1].replace("_", ""))
            new = [f"{n + step}{number[2] or ''}" for step in (1, -1) if n + step >= 0]
        else:
            new = [SWAP[word]] if word in SWAP else []
        for other in new:
            line, column = text.count("\n", 0, at) + 1, at - text.rfind("\n", 0, at)
            yield f"{line}:{column} {word} -> {other}", text[:at] + other + text[at + len(word):]


def plan(files):
    jobs = []
    for file, names in translator.SELECTED.items():
        tokens = translator.tokenize(files[file])
        for name in names:
            start, end = translator.find(files[file], tokens, name)
            for what, text in mutants(files[file][start:end]):
                jobs.append((name, what, file, files[file][:start] + text + files[file][end:]))
    for name, source in translator.HELPERS.items():
        jobs += [(name, what, None, text) for what, text in mutants(source)]
    return jobs


def _start(files, normal, traps):
    STATE.update(files=files, rows={})
    for row in traps:
        if min(row[1]) >= 0:
            STATE["rows"].setdefault(row[0], []).append(row)
    for row in normal:
        STATE["rows"].setdefault(row[0], []).append(row)


def _run(job):
    name, what, file, text = job
    if file:
        try:
            source, _ = translator.lower({**STATE["files"], file: text})
        except translator.Unsupported as error:
            return name, what, "refused", str(error)
        targets = [name]
    else:
        source = translator.lower(STATE["files"])[0].replace(translator.HELPERS[name], text)
        targets = {"pow2": ["multiple_of_power_of_2", "multiple_of_power_of_2_32", "mul_shift_32"],
                   "wrapping_mul_u64": ["pow5_factor", "multiple_of_power_of_5"]}[name]
    space, traps = python_backend(source)
    # Without its exit, a recursive function runs until Python's recursion limit.
    run = lambda function, args: space[function](*args)
    for target in targets:
        for row in STATE["rows"][target]:
            try:
                same, got = matches(run, traps, row)
            except RecursionError:
                same, got = False, "no end"
            if not same:
                return name, what, "detected", f"{target}{tuple(row[1])}: Rust {row[2]}, Crust {got}"
    return name, what, "survived", ""


def run(files, normal, traps):
    jobs = plan(files)
    workers = max(1, (os.cpu_count() or 2) // 2)
    with multiprocessing.get_context("fork").Pool(workers, _start, (files, normal, traps)) as pool:
        return pool.map(_run, jobs, chunksize=1)
