#!/usr/bin/env python3
"""landing.py read OBJECT... [--only REGEX] [--marks WORDS]: the functions of assembly begin with landing pads, and the objects have these marks.
landing.py step|real ADAPTER[:ARG]... [--only REGEX] [--data REGEX] [--inputs FILE] [--accept FILE] [--run EMULATOR]: each operation under the rules (land.c).
landing.py step|real --program [--accept FILE] [--run EMULATOR] -- PROGRAM ARGUMENT...: a whole program.
Exit status 1 on a fault, 77 if nothing can be enforced here."""
import argparse, functools, os, re, struct, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
TOP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOP)
import inputs
from listing import Code, out, tool

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("mode", choices=["read", "step", "real"])
ap.add_argument("files", nargs="+")
ap.add_argument("--only", default=".", help="regular expression on the name of a function (read) or on 'lib set op'")
ap.add_argument("--program", action="store_true")
ap.add_argument("--marks", help="such as 'IBT SHSTK', 'BTI' or ''; words of the other architecture are ignored")
ap.add_argument("--data", default="^$", help="regular expression on the names of tables in executable sections")
ap.add_argument("--inputs", help="the note's classes (inputs.py)")
ap.add_argument("--first", action="store_true", help="one call of each operation")
ap.add_argument("--accept", help="one regular expression a line, searched in 'lib set op: report'")
ap.add_argument("--run", default="", help="such as 'qemu-aarch64 -cpu max'")
ap.add_argument("--build", default=TOP + "/build")
ap.add_argument("--workers", type=int, default=4)
a = ap.parse_intermixed_args()
a.build = os.path.abspath(a.build)
accepted = [r for l in open(a.accept or os.devnull) if (r := l.split("#")[0].strip())]
code = functools.cache(lambda adapter: Code(adapter.split(":")[0], a.data))
X86, ARM = {"IBT", "SHSTK"}, {"BTI", "PAC", "GCS"}
assert set((a.marks or "").split()) <= X86 | ARM, "unknown mark"
SYMBOL = r"(?m)^ *\d+: (\w+) +\w+ (\w+) +(\w+) +\S+ +(?:\[\w+\] +)?(\d+) ([^$\n].*)"


def marked(data, text, arm):
    """The marks in notes of the form that linkers and loaders read."""
    m = re.search(r"\] \.note\.gnu\.property +NOTE +\w+ (\w+) (\w+)", text)
    notes, bits = data[int(m[1], 16):][:int(m[2], 16)] if m else b"", 0
    while len(notes) >= 16:
        name, size, kind = struct.unpack("<III", notes[:12])
        start = 12 + name + -(12 + name) % 8
        properties, valid = notes[start:start + size], (name, notes[12:16], kind, size % 8) == (4, b"GNU\0", 5, 0)
        while valid and len(properties) >= 16:
            what, length, value = struct.unpack("<III", properties[:12])
            bits |= value * ((what, length) == (0xc0000000 if arm else 0xc0000002, 4))
            properties = properties[8 + length + -length % 8:]
        notes = notes[start + size + -size % 8:]
    return {word for i, word in enumerate(["BTI", "PAC", "GCS"] if arm else ["IBT", "SHSTK"]) if bits >> i & 1}


def read(path):
    """An object's faults and its function count.  On AArch64 the count includes local functions, since a linker may reach them through a veneer."""
    data, text = open(path, "rb").read(), out(tool("readelf"), "-hSsW", "-C", path)
    assert data[:4] == b"\x7fELF", path + ": not an object"
    arm = "AArch64" in text
    where = {m[1]: int(m[3], 16) - int(m[2], 16) for m in re.finditer(r"(?m)^ *\[ *(\d+)\] \S+ +\S+ +(\w+) (\w+) \w+ \w+ +\w*X", text)}
    pads = ("5f2403d5", "df2403d5", "3f2303d5", "7f2303d5") if arm else ("f30f1efa",)
    functions = [m for m in re.finditer(SYMBOL, text) if m[4] in where and (m[3] != "LOCAL" or arm and "FUNC" in m[2]) and re.search(a.only, m[5])]
    faults = [f"no pad in {m[5]}" for m in functions if data[where[m[4]] + int(m[1], 16):][:4].hex() not in pads]
    words = ARM if arm else X86
    marks = marked(data, text, arm)
    if a.marks is not None and marks != words & set(a.marks.split()):
        faults.append(f"marked '{' '.join(sorted(marks))}'")
    return [f"FAIL {path}: {x}" for x in faults], len(functions)


@functools.cache
def stops(adapter):
    at = [x for x, text in code(adapter).text.items() if re.match("call|jmp|i?ret|bl|br", text)]
    return struct.pack(f"<{len(at)}Q", *at)


def run(adapter, lib, set_, op, kinds):
    data, names = inputs.table(set_, op, kinds, 1, inputs.own(a.inputs), members=1)
    size, cases = (len(data) - 8) // len(names), [n + ":" for n in re.findall(r"(\w+):[^,]*\|", kinds)]
    some = [0] + [i for i, n in enumerate(names) if n.startswith((*cases, "rel:")) and not n.endswith(":random")] * (not a.first)
    with tempfile.NamedTemporaryFile() as f:
        f.write(inputs.pack([data[8 + i * size:][:size] for i in some]))
        f.flush()
        p = subprocess.run([*a.run.split(), a.build + "/land", adapter, set_, op, a.mode, f.name], capture_output=True, input=stops(adapter))
    return judge(adapter, f"{lib} {set_} {op}", p, p.stdout)


def program(path, *arguments):
    accepted.append(r"nopad: (_start|_init|_fini) \(from outside")  # the system's start files
    preload = {"LD_PRELOAD": a.build + "/land.so", "LD_BIND_NOW": "1"}
    if a.run:
        preload = {"QEMU_SET_ENV": ",".join(f"{k}={v}" for k, v in preload.items())}
    with tempfile.TemporaryFile() as at, tempfile.TemporaryFile("a+b") as log:
        at.write(stops(path) * (a.mode == "step"))
        at.flush()
        os.dup2(at.fileno(), 98), os.dup2(log.fileno(), 99)
        p = subprocess.run([*a.run.split(), path, *arguments], pass_fds=[98, 99], capture_output=True, env=os.environ | preload)
        log.seek(0)
        return judge(path, os.path.basename(path), p, log.read())


def judge(path, title, p, log):
    if p.returncode or b"done" not in log:
        return True, f"FAIL {title}: not run: {p.stderr.decode().strip()}"
    *lines, (_, indirect, returns, signs, status) = (l.split() for l in log.decode().splitlines())
    if ["unguarded", "0", "0"] in lines:
        return None, ""
    counts = f"{indirect} indirect branches, {returns} returns" if a.mode == "step" else "guarded"
    counts += ", pointers authenticated" * (signs == "1")

    def place(x):
        x, c = int(x, 16), code(path)
        return c.symbols[c.start(x)] + f"+{x - c.start(x)}" * (x != c.start(x)) if x else "outside"
    reports = sorted({f"{what}: {place(x)} ({'from' if what == 'nopad' else 'to'} {place(y)})" for what, x, y in lines})
    reports += [f"status: {status}"] * (status != "0") + ["empty: no return"] * (a.mode == "step" and returns == "0")
    reports = ["accepted " * any(re.search(r, f"{title}: {x}") for r in accepted) + x for x in reports]
    bad = any(not x.startswith("accepted") for x in reports)
    return bad, f"{'FAIL' if bad else 'ok  '} {title}: {counts}" + "".join("\n     " + x for x in reports)


if a.mode == "read":
    results = [read(f) for f in a.files]
    faults, n = sum((x for x, _ in results), []), sum(n for _, n in results)
    print(*faults, f"{len(results)} objects, {n} functions, {len(faults)} faults", sep="\n")
    sys.exit(bool(faults) or not n)
if a.program:
    results = [program(*a.files)]
else:
    jobs = [(x, *l.split()) for x in a.files for l in out(*a.run.split(), a.build + "/land", x).splitlines() if re.search(a.only, l)]
    [stops(x) for x in a.files]
    with ThreadPoolExecutor(a.workers) as pool:
        results = list(pool.map(lambda j: run(*j), jobs))
if any(bad is None for bad, _ in results):
    print("SKIP nothing is enforced here")
    sys.exit(77)
print("\n".join(text for _, text in results))
print(f"{len(results)} operations, {sum(bad for bad, _ in results)} with reports")
sys.exit(any(bad for bad, _ in results) or not results)
