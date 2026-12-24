#!/usr/bin/env python3
"""The timing test: run.py OUT ADAPTER[:ARG]... [options]

Every operation of every adapter is a cell, and so is every control.  A cell is sampled by several processes, each
pinned to one CPU, with a table of inputs and a seed of its own.  Cells with flags are sampled again in new processes.
Writes OUT/cells.csv (a line per cell) and OUT/figures.csv.gz (a line per class and figure), and continues an
interrupted run of the same code.  The last line is PASS, FAIL (a difference, or a control that misbehaved) or INCOMPLETE.
"""
import argparse, csv, gzip, hashlib, multiprocessing, os, pickle, platform, re, shutil, subprocess, sys, tempfile, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import inputs, judge

HERE = os.path.dirname(os.path.abspath(__file__))
ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("out")
ap.add_argument("adapters", nargs="*", help="an @ in the path picks one of the eight links of link.sh")
ap.add_argument("--inputs", help="a file of classes (see inputs.py)")
ap.add_argument("--accept", help="file of regular expressions, each on the whole of 'lib set op class': classes that may differ and are left out ('finer': that test)")
ap.add_argument("--only", default=".", help="regular expression on 'lib set op'")
ap.add_argument("--classes", default="", help="regular expression: only these classes")
ap.add_argument("--build", default=HERE + "/build", help="where sample and the controls are")
ap.add_argument("--no-controls", action="store_true")
ap.add_argument("--planted", action="store_true", help="for the self-test: operations named leak_ have to differ, and a number in a name is a time in cycles")
ap.add_argument("--cpus", help="e.g. 1,2,3; default: all but the first (on macOS: only their number counts)")
ap.add_argument("--processes", type=int, default=8, help="per round")
ap.add_argument("--rounds", type=int, default=3, help="most rounds, until the limit meets the target")
ap.add_argument("--target", type=float, default=0.0005, help="limit wanted, as a share of the call (0.5 to 30 cycles)")
ap.add_argument("--calls", type=int, default=20000, help="wanted per class, history and process")
ap.add_argument("--seconds", type=float, default=30, help="most time per process, once it has the least calls")
ap.add_argument("--least", type=int, default=200, help="calls per class, history and process, however long they take")
ap.add_argument("--finer", type=float, default=15, help="seconds per process of the finer test; 0 leaves it out")
ap.add_argument("--probe", action="store_true", help="sort the calls by whether the core's other thread ran")
ap.add_argument("--ssbd", action="store_true", help="disable speculative store bypass")
ap.add_argument("--dit", action="store_true", help="set PSTATE.DIT for the calls (AArch64)")
ap.add_argument("--options", default="", help="passed on to sample")
ap.add_argument("--label", help="name of the processor; default: from /proc/cpuinfo")
ap.add_argument("--seed", type=int, default=int(time.time()), help="a run that is continued needs another")
ap.add_argument("--keep", help="directory for the raw files, which are otherwise deleted")
a = ap.parse_intermixed_args()
allowed = sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else list(range(os.cpu_count()))
cpus = [int(c) for c in a.cpus.split(",")] if a.cpus else allowed[1:]
if sys.platform == "darwin" and "-k" not in a.options:  # keep to the performance cores
    a.options += " -k W" + subprocess.run([a.build + "/sample", "-k", "W0"], check=True, capture_output=True, text=True).stdout
given = inputs.own(a.inputs)
accepted = [l.split("#")[0].strip() for l in open(a.accept) if l.split("#")[0].strip()] if a.accept else []
switch = "+".join(["SSBD"] * a.ssbd + ["DIT"] * a.dit) or "none"
EXPECTED = {"clean": "pass", "branch": "differs", "branch_rare": "differs", "lookup_large": "differs"}
RECORDS = 256  # of the finer test


def processor():
    if not os.path.exists("/proc/cpuinfo"):
        return platform.processor()
    info = dict(re.findall(r"^(.*?)\s*: (.*)$", open("/proc/cpuinfo").read().split("\n\n")[0], re.M))
    keys = "model name", "cpu family", "model", "stepping", "microcode", "CPU implementer", "CPU part"
    return " ".join(f"{k} {info[k]}" for k in keys if k in info)


def fail(why):
    sys.exit(print("FAIL", why) or 1)


def left_out(c, name):
    return any(re.fullmatch(x, f"{c['line']} {name}") for x in accepted)


def table(c, seed):
    data, names = inputs.table(c["set"], c["op"], c["inputs"], seed, None if c["control"] else given, "" if c["control"] else a.classes,
                               skip=lambda name: left_out(c, name) or name == "all:fixed" and c["varies"])
    with open(f"{scratch}/{seed}.table", "wb") as f:
        f.write(data)
    return names


def sample(c, jobs, seconds, calls, least):
    """jobs: (seed, table) per process.  Returns the raw files and the probe's reading on a quiet core."""
    mxcsr = lambda n: ("1f80", "1fa0")[n // 8 % 2 ^ n % 2]  # of a fresh thread; after an inexact result
    raws = [f"{scratch}/{c['key']}.{seed}.raw" for seed, _ in jobs]
    for i in range(0, len(jobs), len(cpus)):
        running = [subprocess.Popen([a.build + "/sample", "-s", str(seconds), "-n", str(calls), "-l", str(least), "-r", str(seed), "-c", str(cpu),
                                     "-m", mxcsr(seed if t == "finer" else t)]
                                    + ["-p"] * (not a.probe) + ["-b"] * a.ssbd + ["-d"] * a.dit + a.options.split()
                                    + [c["adapter"], c["set"], c["op"], f"{scratch}/{t}.table", raw])
                   for (seed, t), raw, cpu in zip(jobs[i:], raws[i:], cpus)]
        if any([r.wait() for r in running]):
            fail(f"sample failed on {c['key']}")
    return raws, judge.alone(raws) if a.probe else np.inf


def drop(raws):
    for r in raws:
        shutil.move(r, a.keep) if a.keep else os.remove(r)


def stored(key, series):
    path = f"{a.out}/cells/{key}.{series}.pickle"
    return pickle.load(open(path, "rb")) if os.path.exists(path) else ([], None)


def store(key, series, processes, names):
    with open(f"{a.out}/cells/new", "wb") as f:
        pickle.dump((processes, names), f)
    os.replace(f"{a.out}/cells/new", f"{a.out}/cells/{key}.{series}.pickle")


def fresh(n, used=[0]):
    used[0] += n
    return range(a.seed * 100000 + used[0] - n, a.seed * 100000 + used[0])


def more(c, series, tables=()):
    """One more round of processes, on these tables as long as they last."""
    processes, _ = stored(c["key"], series)
    jobs = [(seed, (list(tables)[len(processes) + i:] or [seed])[0]) for i, seed in enumerate(fresh(a.processes))]
    names = list(pool.map(table, [c] * len(jobs), [t for _, t in jobs]))[0]
    raws, quiet = sample(c, jobs, a.seconds / c["short"], 2 * a.calls * len(names) // c["short"], 2 * a.least * len(names))
    new = list(pool.map(judge.reduce, raws, [len(names)] * len(raws), [quiet] * len(raws)))
    for (h, _), (_, t) in zip(new, jobs):
        h["table"] = t
        os.remove(f"{scratch}/{t}.table")
    drop(raws)
    store(c["key"], series, processes + new, names)


def judged(c):
    rows, cell = judge.judge(*stored(c["key"], 1))
    if stored(c["key"], 2)[0]:
        judge.confirm(rows, judge.judge(*stored(c["key"], 2))[0])
    return rows, cell


def classes(c):
    done = lambda series: len(stored(c["key"], series)[0])
    while done(1) < a.rounds * a.processes:  # flags play no part in the first series
        if done(1):
            cell = judged(c)[1]
            if cell["limit_shift_quiet"] <= np.clip(a.target * cell["cycles"], 0.5, 30) and np.isfinite(
                    cell["limit_late_quiet"] + (0 if c["varies"] else cell["limit_scatter_quiet"])):
                break
        more(c, 1)
    rows = judge.judge(*stored(c["key"], 1))[0]
    tables = dict.fromkeys([r["table"] for r in rows if r["flag"] and "table" in r] + [h["table"] for h, _ in stored(c["key"], 1)[0]])
    while done(2) < max(8, a.rounds * a.processes):  # eight processes or more, and on while a flag is open
        flags = {r["flag"] for r in judged(c)[0]}
        if not flags & {"flagged", "open"} and not 0 < done(2) < 8 or c["short"] > 1 and "stands" in flags:
            break
        more(c, 2, tables)


def finer(c):
    """Random inputs alone, the same in all processes; again in new processes if they seem to differ."""
    with open(f"{scratch}/finer.table", "wb") as f:
        f.write(inputs.randoms(c["set"], c["op"], c["inputs"], RECORDS, None if c["control"] else given))
    while True:
        one, two = (stored(c["key"], s)[0] for s in ("finer1", "finer2"))
        if one and (judge.finer_flag(one, two) != "open" or len(two) >= a.rounds * a.processes):
            return
        raws, quiet = sample(c, [(seed, "finer") for seed in fresh(a.processes)], a.finer / c["short"], a.calls * RECORDS // 2, a.least * RECORDS // 2)
        store(c["key"], "finer2" if one else "finer1", two + list(pool.map(judge.means, raws, [quiet] * len(raws))), None)
        drop(raws)


def result(c):
    rows, cell = judged(c)
    verdict = judge.verdict(rows, cell)
    one, two = (stored(c["key"], s)[0] for s in ("finer1", "finer2"))
    flag, tried, one = judge.finer_flag(one, two), bool(one), judge.finer(one)
    special = [n for n in stored(c["key"], 1)[1] if not n.startswith(("ref:", "delay:", "all:")) and not n.endswith(":random")]
    if c["line"] == "control - clean":
        pass  # its finer test shows what the machine adds (README.md)
    elif flag == "stands" or flag == "open" and verdict != "differs":
        verdict = {"stands": "differs", "open": "open"}[flag]
    elif verdict.startswith("pass") and (not special or tried and not np.isfinite(one["z"])):
        verdict = "noisy" if special else "no classes"
    elif verdict.startswith("pass") and not tried and not c["varies"]:
        verdict += ", no finer test"
    found = sorted((r for r in rows if r["flag"] not in ("", "cleared")), key=lambda r: (r["flag"] != "stands", -abs(r["z"])))
    largest = [f"{r['cls']} {r['history']} {r['state']} {r['figure']} {r['estimate']:+.3g} ({r['error']:.2g}) {r['flag']}" for r in found[:3]]
    alone = float(np.median([h["call"] for h, _ in stored(c["key"], 1)[0]]))  # timed without the delay: closer for short calls
    state = "shared" if "shared only" in verdict else "quiet"
    return rows, dict(processor=a.label or processor(), lib=cell["lib"], set=cell["set"], op=cell["op"], switch=switch, verdict=verdict,
                      cycles=cell["cycles"] if alone > 2000 else alone, **{f"limit_{k}": cell[f"limit_{k}_{state}"] for k in ("shift", "late", "scatter", "single")},
                      finer=one["differ"], finer_limit=one["limit"], finer_z=one["z"], finer_flag=flag, varying=one["varying"],
                      **{k: cell[k] for k in "classes figures flags processes calls step quiet null_sd null_max welch_max counter".split()},
                      links=8 if "@" in c["adapter"] else 1, left_out=" ".join(x for x in accepted if re.match(x.rsplit(" ", 1)[0] + "$", c["line"])),
                      largest="; ".join(largest))


os.makedirs(a.out + "/cells", exist_ok=True)
cells, wrong, unsure = [], [], []
for adapter in [a.build + "/@/controls.so"] * (not a.no_controls) + a.adapters:
    for line in subprocess.run([a.build + "/sample", "-u", adapter], check=True, stdout=subprocess.PIPE, text=True).stdout.splitlines():
        lib, set, op, kinds, flags = line.split()
        line = f"{lib} {set} {op}"
        if kinds == "-":  # does not run here
            unsure += [f"{lib}.{set}.{op}.{switch}"] * bool(re.search(a.only, line))
            continue
        if lib == "control" and (op in EXPECTED or adapter in a.adapters) or lib != "control" and re.search(a.only, line):
            cells.append(dict(adapter=adapter, set=set, op=op, inputs=kinds, control=lib == "control", varies=int(flags) & 1, line=f"{lib} {set} {op}",
                              key=f"{lib}.{set}.{op}.{switch}", short=4 if lib == "control" and EXPECTED.get(op) == "differs" else 1))
keys = [c["key"] for c in cells if not c["control"]]
if len(keys) > len(dict.fromkeys(keys)):
    fail("two operations have the same library, set and name")
cells = list({c["key"]: c for c in cells}.values())
for c in cells:  # a run is continued only with the code, the classes and the options that it began with
    files = [c["adapter"].split(":")[0].replace("@", str(i)) for i in range(8)] + [a.build + "/sample"] + [a.inputs] * bool(a.inputs)
    mark = hashlib.sha256(repr((c["adapter"].partition(":")[2], a.classes, accepted, a.probe, a.options * (sys.platform != "darwin"), a.label or processor())).encode()
                          + b"".join(open(x, "rb").read() for x in files)).hexdigest()
    path = f"{a.out}/cells/{c['key']}.of"
    if os.path.exists(path) and open(path).read() != mark:
        fail(f"{a.out} holds a run of other code or with other options ({c['key']})")
    open(path, "w").write(mark)

number = lambda v: f"{v:.4g}" if isinstance(v, float) else v
COLUMNS = "cls history state figure estimate error z processes flag repeat repeat_error note".split()
with tempfile.TemporaryDirectory() as scratch, ProcessPoolExecutor(len(cpus), multiprocessing.get_context("fork")) as pool, \
        open(a.out + "/cells.csv", "w") as f, gzip.open(a.out + "/figures.csv.gz", "wt") as g:
    out, figures = csv.writer(f, lineterminator="\n"), csv.writer(g, lineterminator="\n")
    figures.writerow(["cell"] + COLUMNS)
    for c in cells:
        classes(c)
        if a.finer and not c["varies"] and not left_out(c, "finer"):
            finer(c)
        rows, r = result(c)
        if c is cells[0]:
            out.writerow(r.keys())
        out.writerow(map(number, r.values()))
        f.flush()
        figures.writerows([c["key"]] + [number(x.get(k, "")) for k in COLUMNS] for x in rows)
        want = EXPECTED.get(c["op"], "") if c["control"] else "differs" if a.planted and c["op"].startswith("leak_") else "pass"
        if not r["verdict"].startswith(want):
            (unsure if r["verdict"] in ("noisy", "open", "no classes") else wrong).append(c["key"])
        elif a.planted and c["op"][-4:].isdigit() and not 0.97 < r["cycles"] / int(c["op"][-4:]) < 1.05:
            wrong.append(c["key"])
        elif c["control"] and c["op"] == "branch_rare" and a.finer and r["finer_flag"] != "stands":
            unsure.append(c["key"] + ".finer")
        print(f"{c['key']:40} {r['verdict']:19} {r['cycles']:9.0f} cycles, limit {r['limit_shift']:.2g}, finer {r['finer_limit']:.2g} {r['finer_flag']} {r['largest']}", flush=True)
short = unsure or not cells or a.adapters and all(c["control"] for c in cells)
print("FAIL" if wrong else "INCOMPLETE" if short else "PASS without controls" if a.no_controls else "PASS", *wrong, *unsure)
sys.exit(1 if wrong else 3 if short else 0)
