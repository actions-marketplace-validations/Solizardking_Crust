#!/usr/bin/env python3
"""Runs taint.c under Valgrind on every operation of the adapters: taint.py ADAPTER[:ARG]... [options]
Two members of every class of inputs.py are tried.  Exit status 1 if anything is reported that is not accepted.
TAINT_LOADER, if set, goes between valgrind and the program: a dynamic linker with its symbols and its --library-path,
for a system whose own is stripped."""
import argparse, collections, os, re, subprocess, sys, tempfile
import xml.etree.ElementTree as xml
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE + "/..")
import inputs

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("adapters", nargs="+")
ap.add_argument("--build", default=HERE + "/../build")
ap.add_argument("--inputs", help="the file of classes (inputs.py)")
ap.add_argument("--classes", default="", help="regular expression: only these classes, beside random inputs")
ap.add_argument("--only", default=".", help="regular expression on 'lib set op'")
ap.add_argument("--accept", help="file with one regular expression a line, searched in 'lib set op: report: place'; # starts a comment")
ap.add_argument("--workers", type=int, default=4)
a = ap.parse_args()
given = inputs.own(a.inputs)
accept = [line for line in (x.split("#")[0].strip() for x in (open(a.accept) if a.accept else ())) if line]
used = set()


def kind(error):
    what = error.findtext("what") or error.findtext("xwhat/text")
    return ("branch" if error.findtext("kind") == "UninitCondition" else "floating point" if "size 754" in what else
            "value" if error.findtext("kind") == "UninitValue" else what)  # value: an address, a target or an operand of a division


def place(error):
    frames = [f"{f.findtext('fn', '?')} {f.findtext('file', '?')}:{f.findtext('line', f.findtext('ip'))}" for f in error.find("stack")]
    return " in ".join(frames).split(" in calls taint.c")[0]


def run(job):
    adapter, (lib, set, op, spec) = job
    data, names = inputs.table(set, op, spec, 1, given, a.classes, members=2)
    size = (len(data) - 8) // (2 * len(names))
    skip = 2 * (inputs.REFERENCE + len(inputs.DELAYS) - 1)  # two random records are enough
    with tempfile.TemporaryDirectory() as d:
        open(d + "/table", "wb").write(inputs.pack([data[i:i + size] for i in range(8 + skip * size, len(data), size)]))
        r = subprocess.run(["valgrind", "-q", "--command-line-only=yes", "--default-suppressions=no", "--num-callers=4", "--max-stackframe=8000000", "--error-limit=no", "--leak-check=no",
                            "--xml=yes", f"--xml-file={d}/xml", *os.environ.get("TAINT_LOADER", "").split(),
                            a.build + "/taint", adapter, set, op, d + "/table"], capture_output=True, text=True)
        try:
            items = list(xml.parse(d + "/xml").getroot())
            times = {x.findtext("unique"): int(x.findtext("count")) for c in items if c.tag == "errorcounts" for x in c}
            errors = [x for x in items[[x.tag for x in items].index("clientmsg"):] if x.tag == "error" and not x.findtext("kind").startswith("Leak_")]
        except (OSError, ValueError, xml.ParseError):
            errors, r.returncode = [], r.returncode or 2
    listed, bad = collections.Counter(), r.returncode != 0 or not r.stdout.startswith(f"{lib} {set} {op}: ")
    for e in errors:
        text = f"{kind(e)}: {place(e)}"
        by = [x for x in accept if re.search(x, f"{lib} {set} {op}: {text}")]
        used.update(by)
        bad |= not by
        listed["accepted " * bool(by) + text] += times.get(e.findtext("unique"), 1)
    head = r.stdout.strip() or f"{lib} {set} {op}: not run, status {r.returncode}"
    rest = [f"     {x}, {n} times" for x, n in list(listed.items())[:20]] + ["     " + x for x in r.stderr.splitlines()[:5]]
    print("\n".join([("FAIL " if bad else "ok   ") + head] + rest), flush=True)
    return bad


jobs = [(adapter, line.split()) for adapter in (x.replace("@", "0") for x in a.adapters)
        for line in subprocess.run([a.build + "/sample", adapter], check=True, capture_output=True, text=True).stdout.splitlines()
        if re.search(a.only, line.rsplit(None, 1)[0])]
with ThreadPoolExecutor(a.workers) as pool:
    results = list(pool.map(run, jobs))
for e in accept:
    if e not in used:
        print(f"not used: {e}")
print(f"{len(results)} operations, {sum(results)} with reports")
sys.exit(any(results) or not results)
