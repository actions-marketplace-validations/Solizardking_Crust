#!/usr/bin/env python3
"""armtaint.py PROGRAM[:ARG]... [--only REGEX] [--inputs FILE] [--accept FILE] [--dit] [--callers] [--one-path] [--forms] [--kernel]: follows secrets through each operation of
a static AArch64 program (main.c and an adapter).  RUN is put before each command (an emulator); STEP holds options of ../armstep/step.h.
Exit status 1 on a report that FILE does not accept."""
import argparse, collections, itertools, os, re, struct, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE + "/..")
import inputs

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("programs", nargs="+")
ap.add_argument("--only", default=".", help="regular expression on 'lib set op'")
ap.add_argument("--inputs", help="the file of classes (inputs.py)")
ap.add_argument("--accept", help="one regular expression a line, searched in 'lib set op: kind: function file:line ...'")
ap.add_argument("--dit", action="store_true", help="report functions that work on secrets while DIT is clear")
ap.add_argument("--callers", action="store_true", help="with --dit: one report for each line of source, outside Rust's library, from which the function was reached")
ap.add_argument("--one-path", action="store_true", help="calls on other secrets have to take the same path with the same addresses, accepted reports or not")
ap.add_argument("--forms", action="store_true", help="list the instructions that met secrets")
ap.add_argument("--kernel", action="store_true", help="compare each step with the kernel's single step (slow)")
ap.add_argument("--build", default=HERE + "/../build")
ap.add_argument("--workers", type=int, default=4)
a = ap.parse_args()
accepted = inputs.expressions(a.accept)
OF_THE_CODE, used = ("branch:", "target:", "address:", "shift count:", "variable time:", "system call:", "mode:", "DIT off:"), set()  # no other report can be accepted
given, scratch = inputs.own(a.inputs), tempfile.TemporaryDirectory()
RUN = os.environ.get("RUN", "").split()
TOOL = [a.build + "/armtaint", *os.environ.get("STEP", "").split(), *["kernel=1"] * a.kernel, *["callers=1"] * a.callers]
ENV = {"PATH": os.environ["PATH"], "GLIBC_TUNABLES": "glibc.malloc.mmap_max=0"}  # a heap that grows by brk


class Program:
    def __init__(self, path):
        self.path, self.rules = os.path.abspath(path), f"{scratch.name}/{len(os.listdir(scratch.name))}"
        subprocess.run([sys.executable, HERE + "/rules.py", self.path, self.rules], check=True)
        self.callers = {}
        self.text = {int(p[0], 16): p[1:] for p in (l.rstrip("\n").split("\t") for l in open(self.rules + ".txt"))}

    def places(self, pcs):
        lines = subprocess.run(["llvm-symbolizer", "--obj=" + self.path, "--no-inlines"], input="".join(f"{pc:#x}\n" for pc in pcs), capture_output=True, text=True).stdout
        text = lambda pc: self.text.get(pc, ("?", hex(pc), ""))
        return {pc: f"{text(pc)[0]} {os.path.basename(l).rsplit(':', 1)[0]} [{' '.join(text(pc)[1:])}]" for pc, l in zip(pcs, lines.split("\n")[1::3])}

    def caller(self, chain):
        """The first line among the calls that led here, inlined ones included, that is known and not in Rust's library or the entries of Rust's allocator."""
        if chain not in self.callers:
            out = subprocess.run(["llvm-symbolizer", "--obj=" + self.path], input="".join(f"{pc:#x}\n" for pc in chain if pc), capture_output=True, text=True, check=True).stdout
            own = [l for f, l in re.findall(r"^(.*)\n(.*):\d+$", out, re.M) if not re.match(r"\?\?|/rustc/|.*/rustlib/src/|.*:0$", l) and not re.search(r"__rust_\w*alloc", f)]
            self.callers[chain] = os.path.basename(own[0]) if own else "?"
        return self.callers[chain]

    def call(self, job, table, public, secret, *more):
        out = f"{table}.{public}.{secret}"
        p = subprocess.run(RUN + TOOL + [f"rules={self.rules}", f"out={out}", f"tape={table}.{public}", *more, "--", self.path, *job, table, str(public), str(secret)],
                           env=ENV, capture_output=True, text=True)
        lines = [l.split(None, 9) for l in open(out)] if os.path.exists(out) else []
        return (lines, p.stdout.strip()) if lines and not p.returncode else (None, p.stderr.strip()[-200:])

    def parting(self, job, table, public, secrets):
        """The first instructions at which two calls differ in what is not tainted."""
        for s in secrets:
            self.call(job, table, public, s, f"trace={table}.t{s}")
        steps = zip(*(struct.iter_unpack("<QQ", open(f"{table}.t{s}", "rb").read()) for s in secrets))
        return list(itertools.islice((x[0] for x, y in steps if x != y), 8)) or [0]


def run(program, arg, lib, set, op, kinds):
    data, names = inputs.table(set, op, kinds, 1, given, members=1)
    cases = [n + ":" for n in re.findall(r"(\w+):[^,]*\|", kinds)]
    found, met, job, first, apart = collections.Counter(), [], (arg, set, op), None, 0
    with tempfile.TemporaryDirectory() as d:
        open(d + "/t", "wb").write(data)
        for public in [0] + [i for i, n in enumerate(names) if n.startswith((*cases, "rel:")) and not n.endswith(":random")]:
            secrets = public, 1, -1
            calls = [program.call(job, d + "/t", public, s) for s in secrets]
            if any(c[0] is None for c in calls):
                return True, f"FAIL {lib} {set} {op}: not run: {next(c[1] for c in calls if c[0] is None)}", []
            first = first or calls[0]
            for s, (lines, _) in zip(secrets, calls):
                (path, chosen, whole, followed, bits), (path0, chosen0, whole0, *_) = lines[0][9].split(), calls[0][0][0][9].split()
                seen.update({"followed": int(followed), "steps": int(lines[0][1]), f"SVE at {bits} bits" if bits != "0" else "no SVE": 0})
                if lines[0][2] != calls[0][0][0][2] or chosen == chosen0 and whole != whole0:
                    found.update(("rule", pc) for pc in program.parting(job, d + "/t", public, (public, s)))
                apart += path != path0
                for l in lines[1:]:
                    if l[0] == "met":
                        met.append(" ".join(program.text[int(l[1], 16)][1:]))
                    elif l[9].strip() != "DIT off":
                        found[l[9].strip(), int(l[2], 16)] += int(l[1])
                    elif a.dit:
                        found["DIT off", program.text[int(l[2], 16)][0] + (" from " + program.caller(tuple(int(x, 16) for x in l[3:9])) if a.callers else "")] += int(l[1])
    _, steps, _, told, output, status, registers, stack, memory, _ = first[0][0]
    places = program.places([at for kind, at in found if kind != "DIT off"])
    reports = [f"{kind}: {places.get(at, at)} {n} times" for (kind, at), n in sorted(found.items(), key=lambda x: x[0][0] == "DIT off")]
    reports += ["empty: no secret reached the output or the status"] * (output == status == "0" and told == "0/0")
    reports += [f"empty: status {first[1]} on random inputs"] * (first[1] != "0")
    by = {x: [r for r in accepted if x.startswith(OF_THE_CODE) and re.search(r, f"{lib} {set} {op}: {x}")] for x in reports}
    used.update(*by.values())
    reports = ["accepted " * bool(by[x]) + x for x in reports]
    reports += [f"path: {apart} calls differ"] * (a.one_path and apart > 0)
    bad = any(not x.startswith("accepted") for x in reports)
    alike = collections.defaultdict(list)  # one line for each kind and function
    for x in reports:
        alike[re.match(r"[^:]*: (.* from )?\S*", x)[0]].append(x)
    reports = [v[0] + f", and {len(v) - 1} more places" * (len(v) > 1) for v in alike.values()]
    return bad, (f"{'FAIL' if bad else 'ok  '} {lib} {set} {op}: {steps} instructions, output {output} bytes tainted, {told[2:]} made public, left: registers {registers}, stack {stack}, "
                 f"memory {memory}" + "".join("\n     " + x for x in reports)), met


jobs, programs, seen = [], {}, collections.Counter()
for path, _, arg in (x.partition(":") for x in a.programs):
    p = programs[path] = programs.get(path) or Program(path)
    jobs += [(p, arg, *l) for l in inputs.chosen(f"{path}:{arg}", subprocess.check_output(RUN + [p.path, arg], text=True), a.only)]
failed, forms = 0, set()
with ThreadPoolExecutor(a.workers) as pool:
    for bad, text, met in pool.map(lambda j: run(*j), jobs):
        print(text, flush=True)
        failed += bad
        forms |= {re.sub(r"#\S+?(?=[],]|$)|0x\w+", "#", re.sub(r"\b([xwvqdshbzp])\d+", r"\1", m)) for m in met}
if a.forms:
    print("\n".join("form " + f for f in sorted(forms)))
for r in accepted:
    if r not in used:
        print(f"not used: {r}")
print(", ".join([k for k in seen if "SVE" in k] + [f"{seen['followed']} of {seen['steps']} steps as the kernel's"] * a.kernel))
if a.kernel and not seen["followed"]:
    print("FAIL no step was compared with the kernel's")
print(f"{len(jobs)} operations, {failed} with reports")
sys.exit(failed != 0 or not jobs or a.kernel and not seen["followed"])
