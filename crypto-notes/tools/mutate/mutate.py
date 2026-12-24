#!/usr/bin/env python3
"""Do the tests notice small changes of the code? Run in a note's folder, which holds mutants.toml.

    mutate.py list SET [PATTERN]             the mutants, with their lines
    mutate.py run SET [K/N] [PATTERN]        all of them, or part K of N (from 0), or those that match
    mutate.py report SET [FILE...]           join the outcomes; fails if a survivor has no class
    mutate.py record SET [FILE...]           the same, stored as results/mutants-SET.txt
    mutate.py check                          the records are current and every survivor has a class

Outcomes go to $MUTANTS/SET/*.tsv (default ~/.cache/crypto-notes/mutants/NOTE), and a run resumes from there.
JOBS is the number of mutants at a time. README.md describes mutants.toml and mutants-survivors.txt.
"""
import ast, collections, contextlib, functools, glob, hashlib, json, os, queue, re, shutil, signal, subprocess, sys, threading, time, tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True
from sites import blank, executable, sites
import record

CARGO_MUTANTS = "27.1.0"
CLASSES = ("equivalent", "unreachable", "redundant", "performance", "display", "elsewhere", "untested")
KEYS = {"mutate", "files", "build", "test", "own", "same", "cargo", "items", "leave", "skip", "draw", "tables", "always", "share", "hand", "env", "repeat", "memory", "stop", "remarks"}
ORDER = ("killed", "survived", "timeout", "invalid", "same")
PATIENCE = 3  # a timeout has to repeat at so many times the limit
STOP = r"^test .* FAILED$| --- FAILED$"  # cargo test fails after such a line
NOTE = Path.cwd()
Mutant = collections.namedtuple("Mutant", "name kind item line edits")  # an edit: (file, start, end, new text)
short = lambda text, n=70: " ".join(text.split())[:n]
rank = lambda name: hashlib.sha256(name.encode()).digest()


def from_cargo(folder, sources, leave):
    if record.version("cargo", "mutants") != f"cargo-mutants {CARGO_MUTANTS}":
        sys.exit(f"needs: cargo install --locked cargo-mutants@{CARGO_MUTANTS}")
    listed = subprocess.check_output(["cargo", "mutants", "--list", "--json", "--workspace", "--no-config"], cwd=folder)
    kept = {file: executable(text, leave) for file, text in sources.items() if file.endswith(".rs")}
    for m in json.loads(listed):
        file = os.path.normpath(f"{folder}/{m['file']}")
        if file in sources:
            lines = sources[file].split("\n")
            start, end = (sum(map(len, lines[:p["line"] - 1])) + p["line"] + p["column"] - 2 for p in (m["span"]["start"], m["span"]["end"]))
            item = (m.get("function") or {}).get("function_name", "")
            what = re.sub(r"^\S+: | in \S.*$", "", m["name"])
            kind = "guard" if item.endswith("::drop") else "cargo"
            if kept[file][start:end].strip():
                yield file, start, end, m["replacement"], kind, item, False, what


def mutants(config):
    sources = {f: Path(f).read_text() for pattern in config["mutate"] for f in sorted(glob.glob(pattern, recursive=True))}
    files = set(record.files(config["files"]))
    if missing := [p for p in config["mutate"] if not glob.glob(p, recursive=True)] + sorted(set(sources) - files):
        sys.exit(f"mutants.toml: {missing[0]} does not exist or is not under files")
    if "cargo" not in config and any(f.endswith(".rs") for f in sources):
        sys.exit("mutants.toml: Rust needs the key cargo")
    tests = {os.path.join(os.path.dirname(file), *[Path(file).stem] * (Path(file).stem not in ("lib", "main", "mod")), name)
             for file, text in sources.items() for name in re.findall(r"#\[cfg\((?:test|kani)\)\]\s*(?:pub\S* )?mod (\w+);", text)}
    sources = {f: text for f, text in sources.items() if not any(f == t + ".rs" or f.startswith(t + "/") for t in tests)}
    leave = config.get("leave", "^$")
    found = list(from_cargo(config["cargo"], sources, leave)) if "cargo" in config else []
    for file, text in sources.items():
        code = blank(text, Path(file).suffix)
        for start, end, new, kind, item, data in sites(file, text, leave):
            line = code[code.rfind("\n", 0, start) + 1:code.find("\n", end)]
            what = f"{short(code[start:end])} -> {short(new).strip('; ') or 'nothing'}"
            what += f" in {short(line)}" * (short(line) != short(code[start:end]))
            if config.get("remarks"):
                remark = text[end:text.find("\n", end)][len(code[end:code.find("\n", end)].rstrip()):]
                what += " // " + short(re.sub(r"^\W*\d* ?", "", remark))
            found.append((file, start, end, new, kind, item, data, what))
    groups, seen = collections.defaultdict(list), collections.Counter()
    for file, start, end, new, kind, item, data, what in found:
        name = f"{file} {item}: {what}"
        seen[name] += 1
        name += f" #{seen[name]}"
        if re.fullmatch(config.get("items", ".*"), item) and not re.search(config.get("skip", "^$"), f"{kind} {name}"):
            text = sources[file]
            edit = file, start, end, new + "".join(re.findall(r"\\?\n", text[start:end])) * (file[-3:] != ".py")  # lines keep their numbers
            groups[file, item, data].append(Mutant(name, kind, item, text.count("\n", 0, start) + 1, [edit]))
    always = "^(check|guard) |" + config.get("always", "^$")
    chosen = []
    for (_, _, data), group in groups.items():
        count = config.get("tables", 8) if data else config.get("draw", len(group))
        drawn = set(sorted((m.name for m in group), key=rank)[:count])
        chosen += [m for m in group if (m.name in drawn or re.search(always, f"{m.kind} {m.name}"))
                   and int.from_bytes(rank(m.name)[8:12]) < config.get("share", 1) * 2**32]
    if none := [p for p in config["mutate"] if not set(glob.glob(p, recursive=True)) & {m.edits[0][0] for m in chosen}]:
        sys.exit(f"mutants.toml: no mutants in {none[0]}")
    yield from chosen
    for name, changes in config.get("hand", {}).items():
        edits = []
        for file, *texts in changes if isinstance(changes[0], list) else [changes]:
            text = Path(file).read_text().partition("#[cfg(test)]\nmod tests {")[0]
            for old, new in zip(texts[::2], texts[1::2], strict=True):
                if text.count(old) != 1 or file not in files:
                    sys.exit(f"mutants.toml: {name}: {old!r} occurs {text.count(old)} times in {file}, or that is not under files")
                edits.append((file, text.index(old), text.index(old) + len(old), new))
        file, start = edits[0][:2]
        yield Mutant(f"{file} by hand: {name}", "hand", changes, Path(file).read_text().count("\n", 0, start) + 1, edits)


@functools.lru_cache(1)
def resident(_):
    """The memory of each session in bytes. All jobs share one reading for each value of the argument."""
    sizes = collections.Counter()
    for path in glob.glob("/proc/[0-9]*/stat"):
        with contextlib.suppress(OSError):
            fields = Path(path).read_text().rpartition(")")[2].split()
            sizes[int(fields[3])] += int(fields[21]) * os.sysconf("SC_PAGE_SIZE")
    return sizes


def shell(command, folder, config, limit, lines=100):
    """The exit code (None after the limit) and the output. Stops at the first failed test, or at too much memory."""
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "RUST_BACKTRACE": "0", "TMPDIR": str(folder.parent.parent / "tmp"),
           **config.get("env", {})}
    child = subprocess.Popen(command, shell=True, cwd=folder, env=env, start_new_session=True, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    out, failed, stop = collections.deque(maxlen=lines), threading.Event(), re.compile(config.get("stop", STOP).encode())
    def read():
        for line in iter(lambda: child.stdout.readline(4096), b""):
            out.append(line)
            if stop.search(line.rstrip()):
                failed.set()
    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    start, code = time.monotonic(), None
    while time.monotonic() - start < limit:
        try:
            code = child.wait(0.2)
            break
        except subprocess.TimeoutExpired:
            if failed.is_set() or resident(int(3 * time.monotonic()))[child.pid] > config.get("memory", 4) * 1e9:
                code = 1
                break
    subprocess.run(["pkill", "-9", "-s", str(child.pid)], check=False)
    child.wait()
    reader.join(5)
    return code or failed.is_set() if code is not None else None, b"".join(out).decode(errors="replace")


def parses(text):
    try:
        return ast.parse(text)
    except SyntaxError:
        return False


class Copy:
    """A folder with only the files that the record names."""

    def __init__(self, root, config, first=None):
        shutil.rmtree(root, ignore_errors=True)
        self.stretch, self.began = os.urandom(4).hex(), time.monotonic()
        self.root, self.folder, self.config = root, root / "notes" / NOTE.name, config
        if first:
            plain = lambda path: path.is_symlink() or path.is_dir() or path.is_file()  # tests may leave pipes and sockets
            shutil.copytree(first.root, root, symlinks=True, ignore=lambda d, names: [n for n in names if not plain(Path(d, n))])
        else:
            record.copy(config["files"], root)
            (root / "tmp").mkdir()
        times = self.unchanged({} if first else config["test"])
        self.limits = first.limits if first else {stage: 4 * seconds + 20 for stage, seconds in times.items()}
        self.built, self.files = self.products(), {name: self.state(name) for name in record.files(config["files"])}
        if self.built and (self.built[0] != 0 or not self.built[1]):
            sys.exit(f"{self.built[1]}\nsame fails or prints nothing")

    def unchanged(self, stages):
        """Builds and tests the code as it is, and gives the times."""
        times = {}
        for stage, command in {"build": self.config.get("build", "true"), **stages}.items():
            start = time.monotonic()
            code, out = shell(command, self.folder, self.config, 7200)
            if code != 0:
                sys.exit(f"{out[-3000:]}\n{stage} fails without a change")
            times[stage] = time.monotonic() - start
        return times

    def state(self, name):
        path = self.folder / name
        return path.exists() and (path.stat().st_size, path.stat().st_mtime_ns)

    def sound(self):
        """Whether the unchanged code still builds and passes, in one of two tries."""
        for _ in range(2):
            try:
                return self.unchanged(self.config["test"])
            except SystemExit as error:
                print(error, file=sys.stderr)

    def products(self):
        return "same" in self.config and shell(self.config["same"], self.folder, self.config, 600, None)

    def judge(self, mutant, patience=1.0):
        for file, start, end, new in sorted(mutant.edits, reverse=True):
            text = (self.folder / file).read_text()
            (self.folder / file).write_text(text[:start] + new + text[end:])
        try:
            if not all(parses((self.folder / file).read_text()) for file, *_ in mutant.edits if file.endswith(".py")):
                return "invalid"
            code, _ = shell(self.config.get("build", "true"), self.folder, self.config, patience * self.limits["build"])
            if code and (folders := list(self.root.rglob("incremental"))):  # incremental builds of Rust can leave objects that do not fit
                for folder in folders:
                    shutil.rmtree(folder, ignore_errors=True)
                code, _ = shell(self.config["build"], self.folder, self.config, patience * self.limits["build"])
            if code != 0:
                return "invalid" if code else "timeout"
            if self.built and self.products() == self.built:
                return "same"
            for stage, command in self.config["test"].items():
                code, _ = shell(command, self.folder, self.config, patience * self.limits[stage])
                if code and self.config.get("repeat", True):  # load can disturb a test
                    code, _ = shell(command, self.folder, self.config, patience * self.limits[stage])
                if code != 0:
                    return f"killed {stage}" if code else "timeout"
            return "survived"
        finally:
            for name in self.files:
                if self.state(name) != self.files[name] or any(name == file for file, *_ in mutant.edits):
                    (self.folder / name).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy(name, self.folder / name)
                    self.files[name] = self.state(name)


def stamp(value):
    return hashlib.sha256(json.dumps(value).encode()).hexdigest()[:16]


def grounds(config):
    """For each outcome, a hash of what it depends on: a kill depends on the common files and those of its stage."""
    own = config.get("own", {})
    apart = set(record.files([path for paths in own.values() for path in paths]))
    if set(own) - set(config["test"]) or apart - set(record.files(config["files"])) or any(apart & set(glob.glob(p, recursive=True)) for p in config["mutate"]):
        sys.exit("mutants.toml: own names stages, and files that are under files and not under mutate")
    common = record.digest(config["files"], leave=apart.__contains__), [config.get(k) for k in ("build", "same", "env", "memory", "repeat", "stop")]
    found = {f"killed {stage}": stamp([common, command, stage in own and record.digest(own[stage])])
             for stage, command in config["test"].items()}
    return found | {"survived": stamp(found), "timeout": stamp([found, PATIENCE])} | dict.fromkeys(("same", "invalid"), stamp(common))


def change(mutant):
    return mutant.item if mutant.kind == "hand" else [new for *_, new in mutant.edits]


def outcomes(paths, config, every):
    """The strongest outcome of each mutant among those that hold for the present files, and the machines."""
    best, machines, present, edits = {}, set(), grounds(config), {m.name: change(m) for m in every}
    for path in paths:
        rows = [row.split("\t") for row in Path(path).read_text().split("\n")[:-1]]
        sound = {row[1] for row in rows if row[0] == "sound"}
        for outcome, name, ground, *stretch in rows:
            if outcome == "run":
                machine = name, ground
            elif ground == stamp([present.get(outcome), edits.get(name)]) and set(stretch) <= sound:
                machines.add(machine)
                if name not in best or ORDER.index(outcome.split()[0]) < ORDER.index(best[name].split()[0]):
                    best[name] = outcome
    return best, machines


def run(name, config, work, part, pattern):
    k, n = map(int, part.split("/"))
    path = work / f"{os.uname().machine}-{k}-{n}.tsv"
    work.mkdir(parents=True, exist_ok=True)
    every, present = list(mutants(config)), grounds(config)
    done = {m for m, outcome in outcomes(work.glob("*.tsv"), config, every)[0].items() if outcome.startswith("killed")}
    done |= set(outcomes(work.glob(f"{os.uname().machine}-*.tsv"), config, every)[0])
    left = [m for m in every if int.from_bytes(rank(m.name)[-4:]) % n == k and re.search(pattern, f"{m.kind} {m.name}") and m.name not in done]
    jobs, copies = min(int(os.environ.get("JOBS", os.cpu_count())), len(left)), queue.Queue()
    print(f"{name}: {len(left)} mutants, {len(done)} done before", flush=True)
    with ThreadPoolExecutor(max(jobs, 1)) as pool, path.open("a") as file:
        row = lambda *words: print(*words, sep="\t", file=file, flush=True)
        setting, spoiled = record.setting(), []
        row("run", f"{setting['machine']}; {setting['versions']}", setting["tools"])
        first = jobs and Copy(work / f"copy-{k}-0", config)
        used = [first, *pool.map(lambda j: Copy(work / f"copy-{k}-{j}", config, first), range(1, jobs))][:jobs]
        for copy in used:
            copies.put(copy)

        def one(mutant, again=False):
            copy = copies.get()
            try:
                if spoiled:
                    return None
                outcome = copy.judge(mutant, PATIENCE if again else 1)
                if outcome == "timeout" and not again:
                    return mutant
                row(outcome, mutant.name, stamp([present[outcome], change(mutant)]), copy.stretch)
                if outcome == "survived":
                    print(f"survived, line {mutant.line}: {mutant.name}", flush=True)
                if time.monotonic() - copy.began > max(1200, 3 * sum(copy.limits.values())):
                    row("sound", copy.stretch, "") if copy.sound() else spoiled.append(copy)
                    copy.stretch, copy.began = os.urandom(4).hex(), time.monotonic()
            finally:
                copies.put(copy)

        list(pool.map(lambda mutant: one(mutant, again=True), list(filter(None, pool.map(one, left)))))
        # Outcomes count once their copy has passed unchanged: a mutant may have spoiled it. A copy that passes
        # only when it runs alone shows that the copies disturb one another.
        spoiled += [copy for copy, sound in zip(used, pool.map(Copy.sound, used)) if not sound]
        if not any(copy.sound() for copy in spoiled):
            [row("sound", copy.stretch, "") for copy in used if copy not in spoiled]
        if spoiled:
            sys.exit("a copy no longer passes without a change; the outcomes in doubt do not count")
    for j in range(jobs):
        shutil.rmtree(work / f"copy-{k}-{j}")


def classes():
    """The class of each mutant in mutants-survivors.txt."""
    listed, now = {}, None
    for line in Path("mutants-survivors.txt").read_text().splitlines() if Path("mutants-survivors.txt").exists() else []:
        if m := re.fullmatch(r"# (\w+): \S.*", line):
            now = m[1] if m[1] in CLASSES else sys.exit(f"mutants-survivors.txt: {m[1]} is not one of {', '.join(CLASSES)}")
        elif line and line[0] != "#":
            if " " not in line.split("…")[0]:
                sys.exit(f"mutants-survivors.txt: no file in {line}")
            listed[line] = now or sys.exit(f"mutants-survivors.txt: no class for {line}")
        elif not line:
            now = None
    return listed


def classed(survived):
    """The class of each survivor that has one, and the lines of the list that match none."""
    listed, survived = classes(), set(survived)
    matches = {line: {line} & survived or {name for name in survived if re.fullmatch(re.escape(line).replace("…", ".*"), name)}
               for line in listed}
    found = {name: listed[line] for line in listed for name in matches[line]}
    if twice := [name for line in listed for name in matches[line] if found[name] != listed[line]]:
        sys.exit(f"mutants-survivors.txt: two classes for {twice[0]}")
    return found, [line for line in listed if not matches[line]]


def report(name, config, paths, store):
    every = list(mutants(config))
    best, machines = outcomes(paths, config, every)
    if missing := [m.name for m in every if m.name not in best]:
        sys.exit(f"{name}: {len(missing)} of {len(every)} mutants have not run on the present files, such as {missing[0]}")
    if idle := {m.edits[0][0] for m in every} - {m.edits[0][0] for m in every if best[m.name] != "same"}:
        sys.exit(f"{name}: no mutant of {min(idle)} changed the program")
    if all(best[m.name] in ("same", "invalid") for m in every):
        sys.exit(f"{name}: no mutant reached the tests")
    columns = ["invalid", "same", *(f"killed {stage}" for stage in config["test"]), "timeout", "survived"]
    body = []
    for title, key in ("file", lambda m: m.edits[0][0]), ("kind", lambda m: m.kind):
        counts = collections.Counter((key(m), best[m.name]) for m in every)
        body += ["\t".join([title, "mutants", *columns])]
        body += ["\t".join([row, str(sum(key(m) == row for m in every)), *(str(counts[row, c]) for c in columns)])
                 for row in sorted({key(m) for m in every})] + [""]
    body += [f"{outcome}\t{m.name}" for outcome in ("timeout", "survived") for m in every if best[m.name] == outcome]
    if store:
        record.write(f"results/mutants-{name}.txt", "mutants", "PASS", config["files"], "\n".join(body), config=stamp(config),
                     tools=" ".join(sorted({t for _, t in machines})), machine=" | ".join(sorted({m for m, _ in machines})), versions=None)
    found = classed(m.name for m in every if best[m.name] == "survived")[0]
    faults = [f"no class: {m.name}" for m in every if best[m.name] == "survived" and m.name not in found]
    print(*body, *faults, f"COUNT {len(every)} mutants: {dict(collections.Counter(best[m.name] for m in every))}", sep="\n")
    return not faults


def check(sets):
    survived, faults = set(), []
    for name, config in sets.items():
        path = Path(f"results/mutants-{name}.txt")
        head, body, _ = path.exists() and record.read(path) or ({"files": "", "config": ""}, [], "")
        if f"{head['files'].split(' ')[0]} {head['config']}" != f"{record.digest(config['files'])} {stamp(config)}":
            faults.append(f"{path} is missing, or was made from other files or settings")
        survived |= {line.split("\t")[1] for line in body if line.startswith("survived\t")}
    found, idle = classed(survived)
    faults += [f"no class: {name}" for name in sorted(survived - set(found))]
    faults += [f"listed, but not a survivor: {line}" for line in idle]
    counts = collections.Counter(found.values())
    if counts["untested"]:
        print(f"SKIP {counts['untested']} mutants are untested")
    print(*faults, f"COUNT {len(survived)} survivors: " + ", ".join(f"{n} {c}" for c, n in counts.most_common() if n), sep="\n")
    return not faults


def main():
    sets = tomllib.loads(Path("mutants.toml").read_text())
    for name, config in sets.items():
        if wrong := set(config) - KEYS or {"mutate", "files", "test"} - set(config):
            sys.exit(f"mutants.toml: {name}: unknown or missing {', '.join(wrong)}")
    cache = os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache"))
    work = Path(os.environ.get("MUTANTS", f"{cache}/crypto-notes/mutants/{NOTE.name}")).resolve()
    match sys.argv[1:]:
        case ["list", name, *pattern]:
            for m in mutants(sets[name]):
                if re.search("".join(pattern), f"{m.kind} {m.name}"):
                    print(m.line, m.kind, m.name, sep="\t")
        case ["run", name, *rest]:
            part = rest.pop(0) if rest and re.fullmatch(r"\d+/\d+", rest[0]) else "0/1"
            run(name, sets[name], work / name, part, "".join(rest))
        case ["report" | "record" as what, name, *paths]:
            sys.exit(not report(name, sets[name], paths or sorted((work / name).glob("*.tsv")), what == "record"))
        case ["check"]:
            sys.exit(not check(sets))
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    main()
