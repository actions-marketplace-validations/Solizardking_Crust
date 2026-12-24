"""check.py kernels [--all | --slices | --names PATTERN…] [--split-numerals [BITS]] [--passed DIR]
                 [--write DIR | --read EXPORT… | --controls]

Exports the theorems of claims.txt with all they rely on, down to Mathlib and Lean's own library, and has con-leche
and nanoda, two kernels other than Lean's, check each export from scratch. LEAN435 is the unpacked release of Lean
4.35.0, which contains both and the source of the exporter. The exporter is compiled with the note's Lean, whose
files it reads. An export passes if the kernels accept it, it declares every name that was asked for, and it has no
axiom but propext, Classical.choice and Quot.sound. Each run begins with planted faults, which need to be refused.

  --all             every safe declaration of the loaded modules, and not the claims alone
  --slices          the same in small exports: a theorem is checked under the theorems that its proof names, each of
                    which has to come earlier and be checked in its turn (nanoda gets them as axioms of new names)
  --names PATTERN…  these claims alone
  --split-numerals  numerals of more than BITS (512) bits are exported in halves, since reading them takes quadratic time
  --passed DIR      records the modules that have passed, by a hash of all that went in, and skips them next time;
                    records the accepted exports too, which are not checked again when they come out the same
  --write DIR       writes the exports, checks none, and ends with WRITTEN and status 77
  --read EXPORT…    checks exports written so, on any machine; the names, kernels and hypotheses are those that
                    were written beside each, and are not compared with claims.txt
  --controls        the planted files alone

JOBS / 2 exports are under way at a time, plus JOBS / (2 THREADS) more for con-leche only, HEAVY (2) of them with a
heavy module. THREADS (4) is the number of threads of con-leche, NANODA (1) that of nanoda, SLICE (20e6) the bytes of
compiled modules in a slice, and WIDER (1) the factor by which con-leche's slices are larger. A kernel that has not
ended after LIMIT seconds (no limit) has refused."""
import argparse, collections, concurrent.futures, contextlib, functools, glob, graphlib, hashlib, itertools, json, os
import re, subprocess, tempfile, threading, time
import check, note

RELEASE = os.path.abspath(os.environ.get("LEAN435") or "/nonexistent")
AXIOMS = ["Classical.choice", "Quot.sound", "propext"]
BOTH = ["con-leche", "nanoda"]
THREADS = int(os.environ.get("THREADS", max(1, min(4, note.JOBS - 1))))
NANODA = int(os.environ.get("NANODA", 1))  # further threads have small stacks, which deep terms overflow
EXPORTS = threading.Semaphore(max(1, note.JOBS // 2))  # in work at one time
LECHE = threading.Semaphore(max(1, note.JOBS // (THREADS + 1)))
WIDE = threading.Semaphore(max(1, note.JOBS // (2 * THREADS)))  # exports that con-leche alone checks
HEAVY = threading.Semaphore(int(os.environ.get("HEAVY", 2)))
SLICE = float(os.environ.get("SLICE", 20e6))  # bytes of compiled modules
WIDER = float(os.environ.get("WIDER", 1))  # con-leche's slices against nanoda's

# Changes to the exporter's source: (old, new, how many times). The names and brackets of bound variables mean
# nothing to a kernel, and the exporter gives a term those of the first equal term that it meets.
PLAIN = [('("name", ← dumpName n),\n        ("type"', '("name", (0 : Nat)),\n        ("type"', 3),
         ("bi.toJson", '"default"', 2)]
# n = r * (n / r) + n % r with r = 2 ^ k + 1. As literals, many long numerals would have the same hash.
SPLIT = [('return .mkObj [("natVal", s!"{i}")]', "dumpNumeral i", 1), ('getIdx e "ie"', 'getIdx (numeralKey e) "ie"', 1),
         ("\nmutual\n", """
def numeralKey : Expr → Expr
  | e@(.lit (.natVal i)) => if i.log2 < 64 then e else mkFVar ⟨.num (.num .anonymous (i % (2 ^ 61 - 1))) i⟩
  | e => e

mutual

partial def dumpNumeral (i : Nat) : M Json := do
  if i.log2 < BITS then return .mkObj [("natVal", s!"{i}")]
  dumpConstant ``Nat.add; dumpConstant ``Nat.mul; dumpConstant ``Nat.pow
  let app (f a : Nat) : Json := .mkObj [("app", .mkObj [("fn", f), ("arg", a)])]
  let part (f a : Nat) : M Nat :=
    getIdx (mkFVar ⟨.num (.num `app f) a⟩) "ie" (·.visitedExprs) ({ · with visitedExprs := · }) (pure (app f a))
  let k := i.log2 / 2
  let radix := mkApp2 (mkConst ``Nat.add) (mkApp2 (mkConst ``Nat.pow) (mkRawNatLit 2) (mkRawNatLit k)) (mkRawNatLit 1)
  let high ← part (← dumpExprAux (mkApp (mkConst ``Nat.mul) radix)) (← dumpExprAux (mkRawNatLit (i / (2 ^ k + 1))))
  return app (← part (← dumpExprAux (mkConst ``Nat.add)) high) (← dumpExprAux (mkRawNatLit (i % (2 ^ k + 1))))
""", 1)]


def exporter(split):
    text = open(RELEASE + "/src/lean/LeanExport/Basic.lean", encoding="utf-8").read()
    for old, new, times in PLAIN + SPLIT if split else PLAIN:
        assert text.count(old) == times, f"the exporter's source is not that of Lean 4.35.0: {old}"
        text = text.replace(old, new.replace("BITS", str(split)))
    own = open(note.HERE + "/Export.lean", encoding="utf-8").read()
    return note.compiled("export", {"LeanExport/Basic": text, "Export": own})


def export(program, part, request, file, names, kernels):
    """Writes FILE.ndjson, and beside it FILE.json: the kernels that are to check it, and for each name the names
    under which a theorem may stand, or none for another declaration."""
    with open(file + ".ndjson", "w") as out:
        note.ask([program], part, request, stdout=out)
    assumed = json.load(open(request["closed"][0])) if "closed" in request else []
    json.dump({"names": names, "kernels": kernels, "assumed": assumed}, open(file + ".json", "w"))


def components(name):
    """The parts of a name as Lean prints it, where «a.b» is one part."""
    return tuple(part.strip("«»") for part in re.findall(r"«[^»]*»|[^.]+", name))


def declared(file):
    """{components of a name: thm, axiom, def, …} for the declarations in an export."""
    names, found = {0: ()}, {}
    command = ["grep", "-aE", r'^\{"(in|def|thm|opaque|axiom|quot|inductive)"', file]
    with subprocess.Popen(command, stdout=subprocess.PIPE, env=dict(os.environ, LC_ALL="C")) as rows:
        for row in map(json.loads, rows.stdout):
            if "in" in row:
                n = row.get("str") or row["num"]
                names[row["in"]] = names[n["pre"]] + (str(n.get("str", n.get("i"))),)
                continue
            (kind, d), = row.items()
            members = d["types"] + d["ctors"] + d["recs"] if kind == "inductive" else [d]
            found.update((names[c["name"]], kind) for c in members)
    return found


def kernel(name, file, axioms):
    """Returns the complaint, or nothing, and what the run cost."""
    if name == "nanoda":
        json.dump(dict(export_file_path=file + ".ndjson", use_stdin=False, num_threads=NANODA, print_success_message=True,
                       print_axioms=False, permitted_axioms=axioms, unpermitted_axiom_hard_error=True,
                       nat_extension=True, string_extension=True), open(file + ".nanoda", "w"))
        command = [RELEASE + "/bin/nanoda_bin", file + ".nanoda"]
    else:
        command = [RELEASE + "/bin/con-leche", "--verified", f"--jobs={THREADS}", file + ".ndjson"]
    with LECHE if name == "con-leche" else contextlib.nullcontext():
        start = time.time()
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace") as p:
            limit = threading.Timer(float(os.environ.get("LIMIT") or 1e9), p.kill)
            limit.daemon = True
            limit.start()
            said = p.stdout.read()
            limit.cancel()
            _, status, use = os.wait4(p.pid, 0)  # as p.wait(), with the memory used
            p.returncode = os.waitstatus_to_exitcode(status)
    complaint = f"exit {p.returncode}: {' '.join(said[-400:].split())}" if p.returncode else ""
    return complaint, f"{name} {time.time() - start:.0f} s {use.ru_maxrss / 2**20:.1f} GB"


def remembered(name, file, axioms, passed):
    """As kernel, which is not run again on an export that it has accepted."""
    if not passed:
        return kernel(name, file, axioms)
    program = RELEASE + ("/bin/nanoda_bin" if name == "nanoda" else "/bin/con-leche")
    text = hashlib.file_digest(open(file + ".ndjson", "rb"), "sha256").hexdigest()
    mark = f"{passed}/export-" + hashlib.sha256(repr((note.file_hash(program), axioms, text)).encode()).hexdigest()
    if os.path.exists(mark):
        return "", f"{name} earlier"
    complaint, cost = kernel(name, file, axioms)
    if not complaint:
        open(mark, "w").close()
    return complaint, cost


def judge(file, passed=None):
    """Returns {who refuses: why}, and a summary."""
    asked, found = json.load(open(file + ".json")), declared(file + ".ndjson")
    axioms = AXIOMS + [a for a in asked.get("assumed", []) if re.fullmatch(r"assumed_\d+", a)]
    faults, allowed = {}, set(map(components, axioms))
    for name, forms in asked["names"].items():
        if not (any(found.get(components(f)) == "thm" for f in forms) if forms else components(name) in found):
            faults.setdefault("names", name)
    for name, kind in found.items():
        if kind == "axiom" and name not in allowed:
            faults.setdefault("axioms", ".".join(name))
    if not asked["names"] or asked["kernels"] not in (BOTH, BOTH[:1], BOTH[1:]):
        return {"request": "no names or no kernels"}, ""
    with concurrent.futures.ThreadPoolExecutor(2) as two:
        said = list(two.map(lambda k: remembered(k, file, axioms, passed), asked["kernels"]))
    faults.update((k, complaint) for k, (complaint, _) in zip(asked["kernels"], said) if complaint)
    size = os.path.getsize(file + ".ndjson") >> 20
    return faults, f"{len(asked['names'])} names, {len(found)} declarations, {size} MB, " + ", ".join(c for _, c in said)


def targets(facts, mode, names, only):
    """{kernels: {module to load: {name: the names a theorem may appear under}}}"""
    found = collections.defaultdict(lambda: collections.defaultdict(dict))

    def kernels_for(*names):
        alone = [k for k, pattern in only if any(note.matches(pattern, n) for n in names)]
        return tuple(alone[:1] or BOTH)

    if mode:
        claims = collections.defaultdict(list)  # theorem -> the claims that it proves
        for name, claim in facts.claims.items():
            claims[claim.theorem].append(name)
        for m, declared in facts.declared.items():
            here = found[kernels_for(m, *(c for n in declared for c in claims.get(n, [])))][m]
            for n, tag in declared.items():
                if tag == "theorem":
                    here[n] = [n, f"{n}.under.{m}"] if mode == "slices" else [n]
                elif tag != "unsafe":
                    here[n] = []
        return found
    others = {n for declared in facts.declared.values() for n, tag in declared.items() if tag != "theorem"}
    for name, claim in facts.claims.items():
        top = claim.top or claim.place.module  # a theorem of basis.txt is loaded from its own module
        if not names or any(note.matches(p, name) for p in names):
            definition = claim.kind == "witness" and claim.theorem in others
            found[kernels_for(name, top)][top][claim.theorem] = [] if definition else [claim.theorem]
    return found


def batches(part, modules, todo, limit, most):
    """The modules of todo in the order of import, in runs of about limit bytes and at most most modules, since a
    small file can hold a long computation. A heavy module is alone."""
    found, size = [], limit + 1
    for m, (file, _) in note.imports(part, modules).items():
        if m in todo:
            more = limit + 1 if heavy(part, [m]) else os.path.getsize(file)
            if size + more > limit or len(found[-1]) == most:
                found.append([])
                size = 0
            found[-1].append(m)
            size += more
    return found


def slices(part, files, limit):
    """As batches, in the order of the names. A slice also ends where the hash of a name says so, which keeps the
    other slices as they were when a module changes."""
    found, size, most = [], limit + 1, int(limit / 4e5) + 1
    for m in sorted(files):
        more = limit + 1 if heavy(part, [m]) else os.path.getsize(files[m])
        if size + more > limit or len(found[-1]) == most or int(hashlib.sha256(m.encode()).hexdigest(), 16) % most == 0:
            found.append([])
            size = 0
        found[-1].append(m)
        size += more
    return found


def heavy(part, modules):
    return any(note.matches(p, m) for p in part.words["heavy"] for m in modules)


def halving(work, group):
    """Calls work on the group, or on its halves if it cannot be loaded as one."""
    try:
        work(group)
    except note.Clash as clash:
        if len(group) == 1:
            raise SystemExit(f"{group[0]} cannot be loaded: {clash}")
        halving(work, group[:len(group) // 2])
        halving(work, group[len(group) // 2:])


def out_of_order(part, rows, theorems):
    """rows: module, theorem, hypothesis, the hypothesis's module. Returns the faults, and the hypotheses that are
    theorems of libraries."""
    bit, below = note.closures(part, list(theorems))
    holders, faults, library = collections.defaultdict(int), [], set()
    for m, names in theorems.items():
        for n in names:
            holders[n] |= bit[m]
    within = collections.defaultdict(set)
    for m, t, h, home in rows:
        if home not in bit:
            library.add((home, h))
        elif m not in bit:
            continue  # a whole theorem of ours
        elif not holders[h] & below[m]:
            faults.append(f"{t} rests on {h}, which no module under {m} proves")
        elif holders[h] & below[m] == bit[m]:
            within[m, t].add((m, h))
    try:
        graphlib.TopologicalSorter(within).prepare()
    except graphlib.CycleError as e:
        faults.append(f"a circle of theorems: {e.args[1]}")
    return faults, library


class Run:
    def __init__(self, program, out, passed, basis="basis.txt", write=False, size=SLICE, quiet=False):
        self.program, self.out, self.passed, self.write, self.size, self.quiet = program, out, passed, write, size, quiet
        self.listed = check.Listed(basis)
        self.whole = [name for kind, name, _ in self.listed.rows if kind == "whole"]
        self.held = [name for kind, name, _ in self.listed.rows if kind == "held"]
        self.only = [(words[0], name) for (kind, *words), _ in note.lines(basis) if kind == "only" for name in words[1:]]
        self.faults, self.count = [], itertools.count()
        self.theorems = {}  # part -> module -> theorems
        self.assumed = {}  # (module, theorem, key) of a library -> a part that finds the module
        tools = [program, RELEASE + "/bin/con-leche", RELEASE + "/bin/nanoda_bin", __file__, *glob.glob("lake-manifest.json")]
        self.salt = hashlib.sha256(" ".join([*map(note.file_hash, tools), *self.whole, "", *self.held]).encode()).hexdigest()[:16]
        for folder in out, passed:
            os.makedirs(folder, exist_ok=True)

    def verdict(self, file, label):
        refused, summary = judge(file, self.passed)
        if not self.quiet:
            reasons = [f"\n  {who}: {why}" for who, why in refused.items()]
            print("refused" if refused else "accepted", label, summary, *reasons, flush=True)
        self.faults += [f"{label} refused ({who})" for who in refused]
        return not refused

    def checked(self, part, request, names, who, label, order=None):
        """Exports and checks, and reports whether the export passed."""
        file = f"{self.out}/{os.getpid()}-{next(self.count)}"
        if order:
            request["slice"] = [file + ".assumed"]
            if who == ("nanoda",):
                request["closed"] = [file + ".closed"]
        try:
            export(self.program, part, request, file, names, list(who))
            faults = order(list(map(json.loads, open(file + ".assumed", encoding="utf-8")))) if order else []
            self.faults += faults
            return not faults and not self.write and self.verdict(file, label)
        except SystemExit as stopped:
            self.faults.append(f"{label} not exported: {stopped}")
            return False
        finally:
            if not self.write:
                for f in glob.glob(file + ".*"):
                    os.remove(f)

    def assume(self, part, library):
        """A library named in claims.txt counts by its compiled files, the rest by the pins in the salt."""
        plain = note.Part(part.name, part.built, [])  # to which such a library is a module like ours
        keys = note.inputs(plain, sorted({m for m, _ in library})) if part.words["library"] else {}
        for m, n in library:
            self.assumed.setdefault((m, n, keys.get(m, "")), plain if m in keys else None)

    def group(self, part, tops, who, marks, mode, group):
        names = {n: forms for m in group for n, forms in tops[m].items()}
        if not names:  # half of a slice can be empty
            return
        request = {"load": group, "every": group} if mode else {"load": group, "claim": sorted(names)}
        library = set()

        def order(rows):
            faults, more = out_of_order(part, rows, self.theorems[part])
            library.update(more)
            self.assume(part, more)
            return faults

        if mode == "slices":
            ours = {n for names in self.theorems[part].values() for n in names} if self.whole else []
            request["whole"] = [p for p in self.whole if "*" not in p]
            request["whole"] += [n for p in self.whole if "*" in p for n in ours if note.matches(p, n)]
            if "con-leche" in who:
                request["whole"] += [n for m in group for n in self.theorems[part][m] if any(note.matches(p, n) for p in self.held)]
        weighty = heavy(part, group if mode == "slices" else note.imports(part, group))
        with HEAVY if weighty else contextlib.nullcontext(), WIDE if who == ("con-leche",) else EXPORTS:
            label = f"{part.key(group[0])} ({len(group)} modules, {' and '.join(who)}):"
            if self.checked(part, request, names, who, label, order if mode == "slices" else None):
                for m in group:
                    json.dump(sorted(library), open(marks[m], "w"))

    def library(self):
        """Checks the theorems of libraries that slices have assumed, with everything they depend on."""
        done = {tuple(x) for f in glob.glob(f"{self.passed}/library-{self.salt}-*") for x in json.load(open(f))}
        todo, pinned = collections.defaultdict(list), note.Part("", [], [])
        for entry in sorted(set(self.assumed) - done):
            todo[self.assumed[entry] or pinned].append(entry)

        def work(part, chunk):
            request = {"load": sorted({m for m, _, _ in chunk}), "claim": [n for _, n, _ in chunk]}
            with EXPORTS:
                if self.checked(part, request, {n: [n] for _, n, _ in chunk}, BOTH, f"libraries from {chunk[0][0]}:"):
                    name = hashlib.sha256(repr(chunk).encode()).hexdigest()
                    json.dump(chunk, open(f"{self.passed}/library-{self.salt}-{name}", "w"))

        with concurrent.futures.ThreadPoolExecutor(note.JOBS) as pool:
            jobs = [pool.submit(work, part, entries[i:i + 5000])
                    for part, entries in todo.items() for i in range(0, len(entries), 5000)]
            for job in jobs:
                job.result()


def examine(run, found, mode, names, every_part):
    """Returns the faults and the number of names per choice of kernels."""
    faults = [f"basis.txt: no kernel {k}" for k, _ in run.only if k not in BOTH]
    seen, count, claims, modules = set(), collections.Counter(), set(), set()
    with concurrent.futures.ThreadPoolExecutor(note.JOBS) as pool, concurrent.futures.ThreadPoolExecutor(note.JOBS) as other:
        jobs, pools = [], collections.defaultdict(lambda: pool, nanoda=other)
        scans = note.scan_all(found, run.listed.theorems)
        for part, facts in scans:
            faults += facts.faults
            claims |= set(facts.claims)
            modules |= set(facts.declared)
            run.theorems[part] = {m: [n for n, tag in d.items() if tag == "theorem"] for m, d in facts.declared.items()}
        # Parts can share a module. Its slice lies in the part that names it, whichever parts are checked with it.
        for first, (part, facts) in itertools.product([True, False] if mode == "slices" else [False], scans):
            choices, named = targets(facts, mode, names, run.only), set(part.modules)
            asked = {m: both for both, tops in choices.items() for m in tops}
            if mode == "slices":  # each kernel gets slices of its own
                choices = {(k,): {m: choices[both][m] for m, both in asked.items() if k in both} for k in BOTH}
            for who, tops in choices.items():
                keys, marks, todo = note.inputs(part, list(tops), run.salt), {}, set()
                for m, wanted in tops.items():
                    key = hashlib.sha256(repr((keys[m], who, sorted(wanted.items()))).encode()).hexdigest()
                    if key in seen or first and m not in named:
                        continue
                    seen.add(key)
                    both = asked[m] if mode == "slices" else who
                    if wanted and who[0] == both[0]:
                        count[" and ".join(both)] += len(wanted)
                    marks[m] = f"{run.passed}/{key}"
                    if os.path.exists(marks[m]):
                        run.assume(part, set(map(tuple, json.load(open(marks[m])))))
                    elif wanted:
                        todo.add(m)
                work = functools.partial(run.group, part, tops, who, marks, mode)
                if mode == "slices" and todo:
                    files = {m: file for m, (file, _) in note.imports(part, list(tops)).items() if m in marks}
                    groups = slices(part, files, run.size * (WIDER if who == ("con-leche",) else 1))
                    jobs += [pools[who[0]].submit(halving, work, g) for g in groups if todo.intersection(g)]
                elif todo:
                    jobs.append(pool.submit(note.in_groups, part, sorted(todo), work, note.JOBS))
        for job in jobs:
            job.result()
    run.library()

    def idle(patterns, known):
        return [p for p in patterns if not any(note.matches(p, n) for n in known)]

    faults += [f"{p} names no claim" for p in idle(names, claims)]
    if every_part:
        faults += [f"basis.txt: only {p} names nothing" for p in idle([p for _, p in run.only], claims | modules)]
        theorems = {n for d in run.theorems.values() for names in d.values() for n in names} if run.whole or run.held else set()
        lost = idle(run.whole, theorems | {n for _, n, _ in run.assumed})
        # Only the slices look for a theorem of a library.
        faults += [f"basis.txt: whole {p} names nothing" for p in lost if mode == "slices" or "*" in p]
        faults += [f"basis.txt: held {p} names nothing" for p in idle(run.held, theorems)]
    if not count:
        faults.append("nothing to check")
    return faults + run.faults, count


def kernels(args, more, work):
    """Returns the last word, the faults and a summary."""
    parser = argparse.ArgumentParser(usage=__doc__)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--all", dest="mode", action="store_const", const="all")
    choice.add_argument("--slices", dest="mode", action="store_const", const="slices")
    choice.add_argument("--names", nargs="+", default=[])
    parser.add_argument("--split-numerals", nargs="?", type=int, const=512, default=0)
    parser.add_argument("--passed", default=work + "/passed")
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--write")
    choice.add_argument("--read", nargs="+")
    choice.add_argument("--controls", action="store_true")
    ours = parser.parse_args(more)
    program = exporter(ours.split_numerals)
    import planted  # which imports this module
    faults, cases = planted.wrong(program, work, ours.mode == "slices" or ours.controls)
    if faults or ours.controls:
        return "PASS", faults, f"{cases} planted cases"
    print(f"{cases} planted cases are judged rightly", flush=True)

    run = Run(program, os.path.abspath(ours.write or work), ours.passed, write=bool(ours.write))
    if ours.read:
        def read(file):
            with EXPORTS:
                run.verdict(os.path.abspath(file).removesuffix(".ndjson"), file)
        with concurrent.futures.ThreadPoolExecutor(note.JOBS) as pool:
            list(pool.map(read, ours.read))
        return "PASS", run.faults, f"{len(ours.read)} exports, with the names and kernels written beside them"
    faults, count = examine(run, note.parts(args.claims, args.part), ours.mode, ours.names, not args.part)
    what = "declarations" if ours.mode else "theorems"
    summary = [f"{n} {what} in {who}" for who, n in sorted(count.items())]
    if ours.mode == "slices":
        summary.append(f"{len(run.assumed)} theorems of libraries apart")
    return "WRITTEN" if ours.write else "PASS", faults, ", ".join(summary)


def main(args, more):
    if not os.path.exists(RELEASE + "/bin/con-leche"):
        print("SKIP kernels: LEAN435 is not an unpacked Lean 4.35.0")
        return 77
    with tempfile.TemporaryDirectory() as work:
        word, faults, summary = kernels(args, more, work)
    print(*faults, f"{'FAIL' if faults else word} kernels: {summary}", sep="\n")
    return 1 if faults else 0 if word == "PASS" else 77
