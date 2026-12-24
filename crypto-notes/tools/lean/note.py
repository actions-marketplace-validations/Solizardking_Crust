"""Reads a note's claims.txt and basis.txt, and has Scan.lean report what the claims depend on."""
import collections, concurrent.futures, contextlib, ctypes, functools, glob, gzip, hashlib, json, multiprocessing, os, re
import resource, signal, subprocess, sys, tempfile, threading

HERE = os.path.dirname(os.path.realpath(__file__))
JOBS = int(os.environ.get("JOBS", os.cpu_count()))
SIZE = int(os.environ.get("SIZE", 4000))  # modules of ours that one process loads
FORK = multiprocessing.get_context("fork")
SCANS = FORK.Semaphore(max(1, JOBS // 2))  # shared by the processes that scan parts
STACK = {"LEAN_STACK_SIZE_KB": "4000000", "LEAN_ABORT_ON_PANIC": "1"}
resource.setrlimit(resource.RLIMIT_STACK, (resource.getrlimit(resource.RLIMIT_STACK)[1],) * 2)


class Part:
    """Modules that share a search path, with the claims about them."""

    def __init__(self, name, built, sources, first=None):
        self.name, self.built, self.sources = name, built, sources
        self.claims = []  # (claim or witness, module, name)
        self.modules = []  # loaded for the audit, claims or not
        self.words = collections.defaultdict(list, {k: list(v) for k, v in first.words.items()} if first else {})

    def add(self, word, rest):
        """Takes in a line of claims.txt."""
        if word == "part":
            self.built, self.sources = rest[0].split(":"), rest[1:] or ["."]
        elif word == "source":
            self.sources = self.sources + rest
        elif word in ("claim", "witness") and len(rest) > 1:
            self.claims += [(word, rest[0], name) for name in rest[1:]]
        elif word == "modules":
            for path in rest:
                files = glob.glob(f"{path}.lean") + glob.glob(f"{path}/**/*.lean", recursive=True)
                for file in files or sys.exit(f"modules {path}: no such file"):
                    names = [os.path.relpath(file, root) for root in self.sources]
                    inside = min((n for n in names if not n.startswith(".")), key=len)
                    self.modules.append(inside.removesuffix(".lean").replace("/", "."))
        elif word in ("library", "imports", "proofs", "spec", "options", "vectors", "skip", "heavy", "seal"):
            self.words[word] += rest
        else:
            sys.exit(f"claims: a line that begins with {word}")

    def path(self):
        return ":".join([*map(os.path.abspath, self.built), *filter(None, [library_path()])])

    def source(self, module):
        files = [f"{d}/{module.replace('.', '/')}.lean" for d in self.sources]
        return next(filter(os.path.exists, files), None)

    def key(self, name):
        return f"{self.name}:{name}" if self.name else name


@functools.cache
def library_path():
    lake = glob.glob("lakefile.*") and output(["lake", "env", "printenv", "LEAN_PATH"]).strip()
    path = lake or os.environ.get("LEAN_PATH", "")
    for package in glob.glob(".lake/packages/*/"):  # which Lake names by their targets if they are links
        path = path.replace(os.path.realpath(package) + "/", os.path.abspath(package) + "/")
    return path


@functools.cache
def sysroot():
    return output(["lean", "--print-prefix"]).strip()


def output(command, **more):
    r = subprocess.run(command, stdout=subprocess.PIPE, text=True, **more)
    if r.returncode:
        sys.exit(f"{' '.join(command)}: exit {r.returncode}\n{r.stdout[-2000:]}")
    return r.stdout


def lines(file):
    """The words and the reason of each line: WORD… -- REASON."""
    for line in open(file, encoding="utf-8") if os.path.exists(file) else []:
        words, _, why = line.partition(" -- ")
        if words.split() and not words.startswith("#"):
            yield words.split(), why.strip()


def parts(file, only=()):
    first = Part("", [], ["."])
    found, current = [first], [first]
    for (word, *words), _ in lines(file):
        if word == "part":
            current = [Part(name, [], [], first) for name in words.pop(0).split(",")]
            found += current
            words = list(map(os.path.expandvars, words))
        for part in current:
            part.add(word, [w.replace("%", part.name) for w in words])
    found = [p for p in found if p.claims or p.modules]
    for pattern in only:
        if not any(matches(pattern, p.name) for p in found):
            sys.exit(f"{file}: no part {pattern}")
    found = [p for p in found if not only or any(matches(pattern, p.name) for pattern in only)]
    return found or sys.exit(f"{file}: no claims")


def matches(pattern, name):
    return re.fullmatch(".*".join(map(re.escape, pattern.split("*"))), name) is not None


def under(module, prefixes):
    return any(module == p or module.startswith(p + ".") for p in prefixes)


def compiled(name, files):
    """Compiles Lean sources {module path: text}, the last with main, by the Lean of the current folder."""
    version = output(["lean", "--version"])
    key = hashlib.sha256((version + "".join(files.values())).encode()).hexdigest()[:16]
    cache = os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")) + "/crypto-notes"
    program = f"{cache}/{name}-{key}"
    if os.path.exists(program):
        return program
    os.makedirs(cache, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache) as work:
        for module, text in files.items():
            base = f"{work}/{module}"
            os.makedirs(os.path.dirname(base), exist_ok=True)
            open(base + ".lean", "w", encoding="utf-8").write(text)
            output(["lean", "-R", work, "-o", base + ".olean", "-c", base + ".c", base + ".lean"],
                   env=dict(os.environ, LEAN_PATH=work))
        output(["leanc", "-O2", "-rdynamic", "-o", work + "/main", *(f"{work}/{m}.c" for m in files)])
        os.replace(work + "/main", program)
    return program


class Clash(Exception):
    """Two modules declare the same name, so they cannot be loaded together."""


def ask(program, part, request, **more):
    text = "".join(f"{word} {' '.join(names)}\n" for word, names in request.items() if names)
    env = {"LEAN_NUM_THREADS": str(JOBS), **os.environ, "LEAN_PATH": part.path(), "LEAN_SYSROOT": sysroot(), **STACK}
    more.setdefault("stdout", subprocess.PIPE)
    r = subprocess.run(program, input=text, stderr=subprocess.PIPE, text=True, env=env, **more)
    if clash := re.search(r"import (\S+) failed, environment already contains '.*' from (\S+)", r.stderr):
        raise Clash(*clash.groups())
    if r.returncode:
        sys.exit(f"{part.name} {' '.join(request.get('load', [])[:3])}: exit {r.returncode}: {r.stderr[-2000:]}")
    return r.stdout


@functools.cache
def scanner():
    return [compiled("scan", {"Scan": open(HERE + "/Scan.lean", encoding="utf-8").read()})]


def imports(part, modules):
    """{module of ours: (compiled file, imports)}, each after its imports. One under a library counts as an import."""
    return ours(part, tuple(sorted(set(modules))))


@functools.cache
def ours(part, modules):
    found, nearest = {}, {}
    for m, (file, names) in graph(part, modules).items():
        below = set().union(*(nearest.get(i, ()) for i in names))
        if under(m, part.words["library"]):
            nearest[m] = below
        else:
            found[m], nearest[m] = (file, names + sorted(below.difference(names))), {m}
    return found


READ = collections.defaultdict(dict)  # part -> what graph has read


@functools.cache
def graph(part, modules):
    """The same with the libraries that claims.txt names."""
    known = READ[part]
    if not known.keys() >= set(modules):
        known.update(read_imports(part, modules))
    found, seen, way = {}, set(), [("", iter(modules))]  # depth first, as Scan.lean
    while way:
        m, rest = way[-1]
        if step := next((i for i in rest if i in known and i not in seen), None):
            seen.add(step)
            way.append((step, iter(known[step][1])))
        elif way.pop()[0]:
            found[m] = known[m]
    return found


def read_imports(part, modules):
    """An answer kept under SCANS holds while the search path and the files that it names are the same."""
    roots = [(d, sorted(os.listdir(d))) for d in part.path().split(":") if os.path.isdir(d)]
    key = hashlib.sha256(repr([scanner(), sysroot(), roots, modules]).encode()).hexdigest()
    file = f"{os.environ.get('SCANS', '/nonexistent')}/imports-{key}"
    if os.path.exists(file):
        found, hashes = json.load(open(file))
        if hashes == [contents(f) for f, _ in found.values()]:
            return found
    rows = map(json.loads, ask(scanner(), part, {"imports": modules}).splitlines())
    found = {r["name"]: (r["file"], r["imports"]) for r in rows}
    if os.access(os.path.dirname(file), os.W_OK):
        store(file, json.dumps([found, [contents(f) for f, _ in found.values()]]).encode())
    return found


def store(file, data):
    os.makedirs(os.path.dirname(file), exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=os.path.dirname(file), delete=False) as out:
        out.write(data)
    os.replace(out.name, file)


@functools.cache
def hashes():
    """The hashes of files by their state on disk, and the file under SCANS that keeps them for later runs."""
    if "SCANS" not in os.environ:
        return {}, os.devnull
    os.makedirs(os.environ["SCANS"], exist_ok=True)
    file = os.environ["SCANS"] + "/hashes"
    return {words[0]: words[1] for words, _ in lines(file) if len(words) == 3}, file


def file_hash(file):
    stat, (known, kept) = os.stat(file), hashes()
    key = f"{stat.st_dev}-{stat.st_ino}-{stat.st_size}-{stat.st_mtime_ns}-{stat.st_ctime_ns}"  # parts can share a file by links
    if key not in known:
        known[key] = hashlib.file_digest(open(file, "rb"), "sha256").hexdigest()
        with contextlib.suppress(OSError), open(kept, "a") as out:
            out.write(f"{key} {known[key]} .\n")
    return known[key]


COMPILED = {}  # until the next scan_all


def contents(file):
    """The hashes of a module's compiled files."""
    if file not in COMPILED:
        COMPILED[file] = [file_hash(file + end) for end in ("", ".server", ".private") if os.path.exists(file + end)]
    return COMPILED[file]


def inputs(part, modules, salt=""):
    """One hash per module of ours, over its compiled files and those under it. Lake's packages count by their pins."""
    pins = "".join(open(f).read() for f in glob.glob("lake-manifest.json"))
    keys = {}
    for m, (file, names) in graph(part, tuple(sorted(set(modules)))).items():
        text = [salt, pins, m, *(keys.get(i, i) for i in names), *contents(file)]
        keys[m] = hashlib.sha256(" ".join(text).encode()).hexdigest()
    return {m: keys[m] for m in imports(part, modules)}


def closures(part, modules):
    """One bit per module of ours, and the bits of the modules at or under it."""
    bit, below = {}, {}
    for m, (_, names) in imports(part, modules).items():
        below[m] = bit[m] = 1 << len(bit)
        for i in names:
            below[m] |= below.get(i, 0)
    return bit, below


def in_groups(part, modules, work, jobs):
    """Calls work on lists of modules that can be loaded together, and returns the results."""
    (bit, below), apart = closures(part, modules), set()

    def groups(ms):
        found = []  # [the modules under the group, as bits; the group]
        for m in ms:
            fits = lambda u: u.bit_count() <= SIZE and not any(u & bit[a] and u & bit[b] for a, b in list(apart))
            group = next((g for g in found[-8:] if fits(g[0] | below[m])), None)
            if group is None:
                found.append(group := [0, []])
            group[0] |= below[m]
            group[1].append(m)
        return [g[1] for g in found]

    if strange := set(modules) - set(bit):
        sys.exit(f"not modules of ours: {sorted(strange)}")
    results = []
    with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
        live = {pool.submit(work, g): g for g in groups(sorted(set(modules)))}
        while live:
            for done in concurrent.futures.wait(live, return_when="FIRST_COMPLETED").done:
                group = live.pop(done)
                try:
                    results.append(done.result())
                except Clash as clash:
                    if len(group) == 1:
                        sys.exit("%s and %s cannot be loaded together" % clash.args)
                    if ours := set(clash.args) <= set(bit):  # else a library has the name, and the group is halved
                        apart.add(clash.args)
                    live.update({pool.submit(work, g): g for g in (groups(group) if ours else (group[::2], group[1::2]))})
    return results


Mark = collections.namedtuple("Mark", "kind name ours via")
Place = collections.namedtuple("Place", "owner module first last")
Claim = collections.namedtuple("Claim", "kind top theorem place hash statement proof uses")
Definition = collections.namedtuple("Definition", "place hash uses")


class Facts:
    """What Scan.lean says about one part."""

    def __init__(self):
        self.claims, self.stated, self.definitions = {}, {}, {}
        self.declared = collections.defaultdict(dict)  # module -> name -> theorem, other or unsafe
        self.loaded = {}  # module -> marks under its declarations
        self.audited = set()  # the loaded modules, without those that are left to another part
        self.types, self.makers = {}, set()  # inductive type -> its definition; (types made, types needed), with their modules
        self.spec = set()  # marks in the modules named by spec
        self.idle = {}  # module -> declarations that no claim or witness uses
        self.proved = set()  # (module, name) of the propositions that are the type of a theorem
        self.faults = []

    def share(self, known):
        """Parts that share a module describe it identically; one copy is kept."""
        one = lambda x: known.setdefault(x, x)
        for m, names in self.declared.items():
            self.declared[m] = known.setdefault((m, *names.items()), names)
        self.definitions = {one(k): one(d._replace(uses=frozenset(d.uses))) for k, d in self.definitions.items()}
        self.makers = set(map(one, self.makers))

    def closure(self, *claims):
        """The definitions of ours under statements."""
        seen, todo = set(), [d for claim in claims for d in claim.uses]
        while todo:
            if (d := todo.pop()) not in seen:
                seen.add(d)
                todo += self.definitions[d].uses
        return seen

    def reaching(self, wanted):
        """(claim, definition under it) for the definitions that wanted accepts."""
        below = {}
        for key, d in self.definitions.items():  # each comes after those that it uses
            below[key] = frozenset([key] if wanted(key, d) else []).union(*(below[u] for u in d.uses))
        for name, claim in self.claims.items():
            if claim.kind != "extra":
                yield from ((name, key) for key in set().union(*(below[u] for u in claim.uses)))

    def read(self, said, kinds, stated=()):
        """kinds: {name, or module for all its theorems: (kind, module named in claims.txt)}."""
        rows, hashes = collections.defaultdict(list), Hashes()
        for row in map(json.loads, said.split("\n")[:-1]):
            rows[row["row"]].append(row)
        marks = collections.defaultdict(list)
        for r in rows["mark"]:
            marks[r["place"]].append(Mark(r["kind"], r["name"], r["ours"], r["via"]))
        pick = lambda place, bits: {marks[place][i] for i in bits}

        for r in rows["definition"]:
            key, definition = hashes.define(r)
            self.definitions.setdefault(key, definition)
            self.types.update(dict.fromkeys(r["types"], key))
        for r in rows["stated"]:
            digest, uses = hashes.of(r["text"])
            self.stated[r["name"]] = Claim("", "", "", Place(*r["place"]), digest, pick("statement", r["statement"]), set(), uses)
        for r in rows["claim"]:
            name, place, (digest, uses) = r["name"], Place(*r["place"]), hashes.of(r["text"])
            kind, top = kinds.get(name) or kinds[place.module]
            if name in self.claims and self.claims[name].hash != digest:
                self.faults.append(f"two statements have the name {name}")
            self.claims[name] = Claim(kind, top, r["theorem"], place, digest,
                                      pick("statement", r["statement"]), pick("proof", r["proof"]), uses)
        for r in rows["loaded"]:
            module = r["name"]
            self.loaded.setdefault(module, set()).update(pick("proof", r["marks"]))
            if not r["skipped"]:
                self.audited.add(module)
            if module not in stated:
                self.declared[module] = {n: tag for tag in ("theorem", "other", "unsafe") for n in r[tag]}
                self.idle[module] = self.idle.get(module, set(r["idle"])) & set(r["idle"])
        self.makers.update((frozenset(map(tuple, r["made"])), frozenset(map(tuple, r["needed"]))) for r in rows["makes"])
        self.spec.update(Mark(r["kind"], r["name"], True, r["module"]) for r in rows["spec"])
        self.proved.update(tuple(n) for r in rows["proved"] for n in r["names"])
        self.faults += [r["text"] for r in rows["fault"]]


class Hashes:
    """The hash of a text covers the hashes of the definitions of ours that it names."""

    def __init__(self):
        self.known = {}  # name -> (key of its definition, what stands for it in a hash)

    def of(self, text, own=()):
        rows, uses = [], set()
        for node in text:
            if isinstance(node, list):
                name, levels = node
                key, shown, inner = self.known.get(name) if name in self.known and name not in own else (None, f"@{name}", "")
                node = f"{shown} {levels}{inner}"
                uses.add(key)
            rows.append(node + "\n")
        return hashlib.sha256("".join(rows).encode()).hexdigest(), uses - {None}

    def define(self, row):
        names, place = row["names"], Place(*row["place"])
        # Lean names matchers and the like after the first definition that needs them, so these names do not count.
        made_up = row["unfolds"] and place.owner != names[0]
        digest, uses = self.of(["" if made_up else " ".join(names), *row["text"]], names)
        key = place.module, names[0]  # groups can have different constants of one name
        self.known.update({n: (key, "" if made_up else f"@{n}", digest) for n in names})
        return key, Definition(place, digest, uses)


def kept(key, make):
    """With SCANS set to a folder, answers are kept there under a hash of the request and of the files that it loads."""
    if "SCANS" not in os.environ:
        return make()
    file = f"{os.environ['SCANS']}/{hashlib.sha256(key.encode()).hexdigest()}.gz"
    if not os.path.exists(file):
        store(file, gzip.compress(make().encode(), 1))
    return gzip.open(file, "rt", encoding="utf-8", newline="").read()


def scan(part, extra=(), owners=None):
    """extra: theorems that basis.txt names, which are scanned where they are found. owners: as in scan_all."""
    facts, library, reading = Facts(), part.words["library"], threading.Lock()

    def read(request, kinds, stated=()):
        with SCANS:
            keys = inputs(part, request["load"]) if "SCANS" in os.environ else {}
            key = repr([os.path.basename(scanner()[0]), request, [keys.get(m) for m in request["load"]]])
            said = kept(key, lambda: ask(scanner(), part, request))
            with reading:
                facts.read(said, kinds, stated)

    wanted = collections.defaultdict(dict)  # module -> name -> kind
    for kind, top, name in part.claims:
        names = [name]
        if name.startswith("="):
            challenge, before = name[1:], set(facts.stated)
            graph = imports(part, [challenge])
            barred = [m for m in graph if under(m, part.words["proofs"]) and not under(m, part.words["spec"])]
            facts.faults += [f"{challenge} imports {m}" for m in barred]
            stated = [m for m in graph if under(m, [challenge])]
            read({"library": library, "load": [challenge], "stated": stated}, {}, stated)
            names = sorted(set(facts.stated) - before)
            if not names:
                facts.faults.append(f"{challenge} states nothing")
        facts.faults += [f"{n} is named twice" for n in names if wanted[top].get(n, kind) != kind]
        wanted[top].update(dict.fromkeys(names, kind))

    def work(group):
        every = {m: (wanted[m]["*"], m) for m in group if "*" in wanted[m]}
        named = {n: (kind, m) for m in group for n, kind in wanted[m].items() if n != "*"}
        loaded = functools.reduce(int.__or__, map(below.get, group))
        skip = [m for m in bit if loaded & bit[m] and (m in foreign or m in tops and m not in group)]
        read({"library": library, "load": group, "claim": list(named), "every": list(every),
              "spec": part.words["spec"], "skip": skip}, every | named)

    modules = [*wanted, *part.modules]
    (bit, below), tops = closures(part, modules), set(modules)
    foreign = {m for m, key in inputs(part, modules).items() if owners[key] != part.name} if owners else set()
    in_groups(part, modules, work, max(1, JOBS // 2))
    homes = collections.defaultdict(list)
    for m, names in facts.declared.items():
        for n in names:
            homes[n].append(m)
    more = {n: homes[n][0] for n in sorted(extra) if n in homes and n not in facts.claims}

    def work_on_more(group):
        named = {n: ("extra", m) for n, m in more.items() if m in group}
        read({"library": library, "load": group, "claim": list(named), "only": ["claims"]}, named)

    if more:
        in_groups(part, list(more.values()), work_on_more, max(1, JOBS // 2))

    for top, names in wanted.items():
        found = {n for n, c in facts.claims.items() if c.top == top}
        facts.faults += [f"no theorem {n} under {top}" for n in names if n not in facts.claims and not (n == "*" and found)]
    for n, c in facts.claims.items():
        tags = {facts.declared[m][c.theorem] for m in homes[c.theorem] if bit[m] & below[c.top]}
        if "theorem" not in tags and not (c.kind == "witness" and "other" in tags):
            facts.faults.append(f"no theorem {n} under {c.top}")
        if n in facts.stated and facts.stated[n].hash != c.hash:
            facts.faults.append(f"{n} is not as it is stated")
    return facts


def scan_all(found, extra=(), among=None):
    """A module that several parts share is followed to its axioms in the first of them (among: of these parts)."""
    scanner(), library_path(), sysroot(), COMPILED.clear()
    among, owners = among or found, {}  # hash of a module -> part
    if len(among) == 1:
        return [(found[0], scan(found[0], extra))]
    tops = lambda part: [top for _, top, _ in part.claims] + part.modules
    with concurrent.futures.ThreadPoolExecutor(max(1, JOBS // 2)) as pool:
        keys = dict(zip(among, pool.map(lambda part: inputs(part, tops(part)), among)))
    for part in among:
        owners = dict.fromkeys(keys[part].values(), part.name) | owners
    WORK[:] = [(part, extra, owners) for part in found]
    scans, shared = [], {}
    with concurrent.futures.ProcessPoolExecutor(max(1, min(JOBS // 2, len(found))), FORK, bound) as pool:
        for part, facts in zip(found, pool.map(forked, range(len(found)))):
            facts.share(shared)
            scans.append((part, facts))
    return scans


WORK = []  # the arguments of scan, which the forked processes inherit


def bound():
    """The process ends with its parent and at an interrupt."""
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    if sys.platform == "linux":
        ctypes.CDLL(None).prctl(1, signal.SIGKILL)


def forked(i):
    return scan(*WORK[i])
