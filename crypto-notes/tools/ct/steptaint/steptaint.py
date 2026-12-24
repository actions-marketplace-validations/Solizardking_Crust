#!/usr/bin/env python3
"""Runs steptaint on every operation of the adapters: steptaint.py ADAPTER[:ARG]... [options]
The inputs are two random records, one of zeros (ones where zero is no value) and one for each case and relation.
Exit status 1 if anything is reported that is not accepted."""
import argparse, collections, os, random, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE + "/..")
import inputs

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("adapters", nargs="+")
ap.add_argument("--build", default=HERE + "/../build")
ap.add_argument("--inputs", help="the file of classes (inputs.py)")
ap.add_argument("--only", default=".", help="regular expression on 'lib set op'")
ap.add_argument("--accept", help="file with one regular expression a line, searched in 'lib set op: report: place'; # starts a comment")
ap.add_argument("--cleared", action="store_true", help="secrets left on the stack, on the heap or in registers are reports")
ap.add_argument("--once", action="store_true", help="the first random record alone: for long calls")
ap.add_argument("--cold", action="store_true", help="one run, with no call before: first-use work is followed too")
ap.add_argument("--one-path", action="store_true", help="the runs on other secrets have to take the same path with the same addresses, masks and conditions of cmov from memory, accepted reports or not")
ap.add_argument("--expect", action="store_true", help="the name of an operation begins with the report that it has to get (leaks.c)")
ap.add_argument("--workers", type=int, default=4)
a = ap.parse_args()
if a.cold:
    a.once, os.environ["STEPTAINT_COLD"] = True, "1"
if a.once and a.one_path:
    ap.error("--one-path needs more than one run")
given, PLACE = inputs.own(a.inputs), os.environ.get("STEPTAINT_PLACE")
accept = [line for line in (x.split("#")[0].strip() for x in (open(a.accept) if a.accept else ())) if line]
used = set()
COUNTS = ("plain load", "loaded word")  # listed on request, never a failure
OF_THE_CODE = ("branch", "target", "address", "mask", "cmov load", "variable time", "MXCSR", "unusual double", "stored", "left on the stack", "left on the heap", "left in registers")  # no other report can be accepted


def table(set, op, spec):
    args = list(inputs.draws(set, op, spec, random.Random(f"{set} {op}"), given))
    first = [c["random"]() for _, c in args]
    vary = lambda f: b"".join(f(c)() if name[0].isupper() else x for (name, c), x in zip(args, first))
    records = [b"\0" + b"".join(first), b"\0" + vary(lambda c: c["random"]), b"\0" + vary(lambda c: c.get("0") or c.get("1") or c["random"])]
    for i, item in enumerate(spec.split(",")):
        records += [b"\1" + b"".join(first[:i] + [bytes([k])] + first[i + 1:]) for k in range(1, item.count("|") + 1)]
    if hasattr(given, "relations"):
        plain = lambda: [c["random"]() for _, c in args]
        records += [b"\1" + b"".join(f()) for f in given.relations(set, op, plain, random.Random(f"{set} {op} 1")).values()]
    return inputs.pack(records[:1] if a.once else records)


def places(found):
    """(file, offset) -> function and line, with those that it is inlined in."""
    by_file, out = collections.defaultdict(list), {}
    for _, file, offset, _, _, home, site in found:
        by_file[file].append(offset)
        by_file[home].append(site)
    for file, offsets in by_file.items():
        text = subprocess.run(["addr2line", "-aCfispe", file], input="\n".join(2 * offsets), capture_output=True, text=True).stdout
        names = [x.split(": ", 1)[1] for x in text.replace("\n (inlined by)", " in").splitlines()][len(offsets):]  # the first answer in a unit can lack the line
        for offset, name in zip(offsets, names + ["??:?"] * len(offsets)):  # a stripped library gives the name of some exported neighbour
            out[file, offset] = os.path.basename(file) if name.endswith("??:?") else name
    return out


def run(job):
    adapter, (lib, set, op, spec) = job
    with tempfile.NamedTemporaryFile() as f:
        f.write(table(set, op, spec))
        f.flush()
        r = subprocess.run([a.build + "/steptaint", adapter, set, op, f.name], capture_output=True, text=True,
                           env={**os.environ, "STEPTAINT_LOADS": "1"} if a.expect and "loaded_" in op else None)
    if r.returncode or not r.stdout:
        print(f"FAIL {lib} {set} {op}: stopped, status {r.returncode}\n     {r.stderr.strip()}", flush=True)
        return 1, 0
    lines = r.stdout.splitlines()
    found = [x.split("\t") for x in lines if "\t" in x and (a.cleared or op.startswith("left") or not x.startswith("left"))]
    where, listed, kinds = places(found), collections.Counter(), []
    for what, file, offset, text, times, home, site in found:
        line = where[file, offset] + (f" called from {where[home, site]}" if site != "0x0" else "")
        place = f"{line} [{offset} {text}]"
        by = [e for e in accept if what in OF_THE_CODE and re.search(e, f"{lib} {set} {op}: {what}: {place}")]
        used.update(by)
        kinds += [] if by else [what]
        listed[f"accepted {what}: {line}" if by else f"{what}: {place}"] += int(times)
    if a.one_path and len({*re.search(r"(\d+)/(\d+) on one path", r.stdout).groups()}) > 1:
        kinds.append("path")
        listed["path: differs among the secrets"] += 1
    bad = any(k not in COUNTS for k in kinds)
    if a.expect:
        want = op.split("_")[0]
        want = ("branch" if PLACE else "clean") if want == "moved" else want
        if "loaded_" in op:  # loaded_, unloaded_: only this count is asked for
            kinds, want = [k for k in kinds if k == "loaded word"], want.replace("unloaded", "clean")
        if want == "left":  # left_stack_, left_heap_, left_registers_
            kinds = [k for k in kinds if not k.startswith("left") or k.endswith(op.split("_")[1])]
        first = [k.split()[0] for k in kinds]
        bad = bool(kinds) if want == "clean" else want not in first or "rule" in first or "another" in first
    head = next(x for x in lines if x.startswith(lib))
    rest = [f"     {x}, {n} times" for x, n in listed.items()] + [x for x in lines if x.startswith(" ")]
    print("\n".join([("FAIL " if bad else "ok   ") + head] + rest * (bad or not a.expect)), flush=True)
    return bad, int(re.search(r": (\d+) instructions", head)[1])


jobs = [(adapter, line.split()) for adapter in (x.replace("@", "0") for x in a.adapters)
        for line in subprocess.run([a.build + "/sample", adapter], check=True, capture_output=True, text=True).stdout.splitlines()
        if re.search(a.only, line.rsplit(None, 1)[0])]
with ThreadPoolExecutor(a.workers) as pool:
    results = list(pool.map(run, jobs))
for e in accept:
    if e not in used:
        print(f"not used: {e}")
print(f"{len(results)} operations, {sum(n for _, n in results)} instructions a run, {sum(bad for bad, _ in results)} "
      + ("not as expected" if a.expect else "with reports") + (f", placed {PLACE}" if PLACE else ""))
sys.exit(any(bad for bad, _ in results) or not results)
