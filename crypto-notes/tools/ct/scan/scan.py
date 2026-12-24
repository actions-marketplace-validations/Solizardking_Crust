#!/usr/bin/env python3
"""scan.py ADAPTER[:ARG]... [--only REGEX] [--inputs FILE] [--accept FILE] [--cold]: what each operation leaves in registers and
memory, on one member of every class of inputs.py.  Exit status 1 on a report that FILE does not accept."""
import argparse, os, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
TOP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, TOP)
import inputs

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("adapters", nargs="+")
ap.add_argument("--only", default=".", help="regular expression on 'lib set op'")
ap.add_argument("--inputs", help="the file of classes (inputs.py)")
ap.add_argument("--accept", help="one regular expression a line, searched in 'lib set op: place: ...'")
ap.add_argument("--cold", action="store_true", help="no call before: first-use work is scanned too")
ap.add_argument("--build", default=TOP + "/build")
ap.add_argument("--workers", type=int, default=4)
a = ap.parse_args()
accepted = [r for l in open(a.accept or os.devnull) if (r := l.split("#")[0].strip())]
given, used = inputs.own(a.inputs), set()
SCAN = os.environ.get("RUN", "").split() + [a.build + "/scan"]  # RUN: an emulator


def allowed(head, report):
    """A report that names several registers or symbols is searched once for each, without the others."""
    many = re.fullmatch(r"((?:unsteady-)?(?:registers|vectors|heap|data|input): [^:]*: )(.*?)( \(.*\))?", report)
    parts = [many[1] + w + (many[3] or "") for w in many[2].split()] if many else [report]
    by = [[r for r in accepted if re.search(r, head + x)] for x in parts]
    used.update(*by)
    return all(by) and not report.startswith("empty")


def run(adapter, lib, set, op, kinds):
    data, names = inputs.table(set, op, kinds, 1, given, members=1)
    size, cases = (len(data) - 8) // len(names), [n + ":" for n in re.findall(r"(\w+):[^,]*\|", kinds)]
    reports, seen = [], None
    tables = [0] + [i for i, n in enumerate(names) if n.startswith((*cases, "rel:")) and not n.endswith(":random")]
    for i in tables:
        with tempfile.NamedTemporaryFile() as f:  # with the public inputs of record i
            f.write(data[:8] + data[8 + i * size:][:size] + data[8 + size:])
            f.flush()
            p = subprocess.run(SCAN + [adapter, set, op, f.name] + ["cold"] * a.cold, capture_output=True, text=True)
        if p.returncode or not p.stdout:
            return True, f"FAIL {lib} {set} {op}: not run: {p.stderr.strip()}"
        head, *left = (l.split(None, 4) for l in p.stdout.splitlines())
        _, n, _, deep, _, status, _, public = " ".join(head).split()
        reports += [f"empty: status {status} on random inputs"] * (i == 0 and status != "0")
        reports += [f"few: fewer than eight calls were compared ({names[i]})"] * (i > 0 and int(n) < 8)
        calls, depth, told = seen = seen or (n, deep, public)
        reports += [f"{place}: " + f"{n} bytes, {copies} copy the secret: " * (n != "0") + where + f" ({names[i]})" * (i > 0) for _, place, n, copies, where in left]
    idle = [x for x in reports if x.startswith("empty: no secret")]
    reports = [x for x in reports if x not in idle] + idle[:1] * (len(idle) == len(tables))  # a comparison may show its secret in one case only
    reports += ["empty: fewer than eight calls were compared"] * (int(calls) < 8)
    reports = ["accepted " * allowed(f"{lib} {set} {op}: ", x) + x for x in reports]
    bad = any(not x.startswith("accepted") for x in reports)
    return bad, f"{'FAIL' if bad else 'ok  '} {lib} {set} {op}: {calls} calls, stack {depth} bytes deep, {told} made public" + "".join("\n     " + x for x in reports)


listed = lambda x: subprocess.run(SCAN + [x], check=True, capture_output=True, text=True).stdout.splitlines()
jobs = [(x, *l.split()) for x in (y.replace("@", "0") for y in a.adapters) for l in listed(x) if re.search(a.only, l.rsplit(None, 1)[0])]
with ThreadPoolExecutor(a.workers) as pool:
    results = list(pool.map(lambda j: run(*j), jobs))
print("\n".join(text for _, text in results))
for r in accepted:
    if r not in used:
        print(f"not used: {r}")
print(f"{len(results)} operations, {sum(bad for bad, _ in results)} with reports")
sys.exit(any(bad for bad, _ in results) or not results)
