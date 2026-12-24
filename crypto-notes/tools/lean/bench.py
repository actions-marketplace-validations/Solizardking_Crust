"""Compiles a changed module and its dependents and reports what notices the change (for mutate.py)."""
import collections, contextlib, functools, glob, json, os, queue, re, signal, subprocess, sys, tempfile, threading, time
import note
from kernels import HEAVY, heavy
from changes import blank, command, statement_end

LIMIT = re.compile(r"number of heartbeats|maximum recursion depth|deep recursion|\) time ?out|excessive memory|out of memory")
FOLLOWS = re.compile(r"sorry|[Uu]nknown (constant|identifier)|^undecided")  # a consequence of an earlier error
# What decide and #guard say of a false statement.
REFUTED = re.compile(r"\s(is|to) .?(isF|f)alse|did not evaluate to .true|negation is proved")
# A failed decide +kernel does not say why, so the kernel is asked for the negation.
DECIDE = ("(first | decide +kernel | focus (refine Classical.byContradiction fun negation => ?_; have : type_of% negation := ?_;"
          ' rotate_left; (first | decide +kernel | fail "undecided"); fail "the negation is proved"))')
EVALUATING = ("#guard", "#guard_msgs", "#eval")
EXHAUSTED = re.compile(r"out of memory|[Ss]tack overflow|bad_alloc")
STOPPED = {124, *(c for s in (signal.SIGKILL, signal.SIGTERM, signal.SIGXCPU) for c in (-s, 128 + s))}  # 124: by timeout
BROKEN = {c for s in (signal.SIGSEGV, signal.SIGBUS) for c in (-s, 128 + s)}  # as a stack without a limit ends
UNREAD = re.compile(r"unexpected (token|identifier|end of input)|expected (token|')")  # what Lean's parser says
Result = collections.namedtuple("Result", "returncode stdout exhausted")
Declaration = collections.namedtuple("Declaration", "name kind first last")


def reach(start, step):
    seen, todo = set(start), list(start)
    while todo:
        new = set(step(todo.pop())) - seen
        seen |= new
        todo += new
    return seen


def memory(pid):
    """The GB that a process and those under it have allocated, where /proc tells."""
    try:
        own = re.search(r"RssAnon:\s*(\d+)", open(f"/proc/{pid}/status").read())
        children = [c for f in glob.glob(f"/proc/{pid}/task/*/children") for c in open(f).read().split()]
    except OSError:
        return 0
    return (int(own[1]) / 1e6 if own else 0) + sum(map(memory, children))


def bounded(command, env, seconds, gigabytes):
    """Runs the command, stopping it at either limit. With no seconds there is no limit."""
    pipe, start = subprocess.PIPE, time.time()
    with subprocess.Popen(command, stdout=pipe, stderr=pipe, text=True, env=env, start_new_session=True) as p:
        while True:
            try:
                out, err = p.communicate(timeout=1)
                break
            except subprocess.TimeoutExpired:
                if seconds and (time.time() - start > seconds or memory(p.pid) > gigabytes):
                    os.killpg(p.pid, signal.SIGKILL)
    exhausted = p.returncode in STOPPED or (p.returncode and EXHAUSTED.search(err))
    return Result(p.returncode, out, bool(exhausted))


def modules(part, facts, mutants):
    """The modules that changes can touch, and those that can notice them."""
    named = {e[0] for m in mutants for e in m.edits} | {m.expect.split(":")[0] for m in mutants}
    return note.imports(part, [*facts.loaded, *part.words["vectors"], *filter(part.source, named)])


def firm(verdict, by):
    """The change has altered a value rather than merely breaking a proof."""
    return verdict in ("vector", "witness", "proof") and by.endswith((", refuted", ", evaluated"))


def around(line, declared, lines, plain):
    """The smallest declaration that contains the line. If there is none, the command at that line, unnamed."""
    if found := [d for d in declared if d.first <= line <= d.last]:
        return min(found, key=lambda d: d.last - d.first)
    first = next(i for i in range(line, 0, -1) if i == 1 or lines[i - 1][:1].strip())
    begun = next((i for i in range(first - 1, len(lines)) if plain[i].strip()), first)
    last = next((i for i in range(max(line, begun), len(lines)) if not lines[i].strip()), len(lines))
    return Declaration("", "", first, last)


class Bench:
    """Copies of the compiled modules of a part, as links, in which changed modules are compiled."""

    def __init__(self, part, facts, work, mutants, mine):
        self.part, self.mine, self.graph = part, mine, modules(part, facts, mutants)
        self.force = note.compiled("force", {"Force": open(note.HERE + "/Force.lean", encoding="utf-8").read()})
        self.options = [o[2:] for o in part.words["options"] if o.startswith("-D")]
        self.text = {m: open(f, encoding="utf-8").read() for m in self.graph if (f := part.source(m))}
        self.importers = collections.defaultdict(list)
        for m, (_, names) in self.graph.items():
            for i in names:
                self.importers[i].append(m)
        # Modules of named libraries are not compiled again, but they have to be found, and can lead to ours.
        every = note.graph(part, tuple(sorted(self.graph)))
        roots = {m.split(".")[0] for m in self.graph}
        self.beside = {m: row for m, row in every.items() if m not in self.graph and m.split(".")[0] in roots}
        self.between = {}
        for m, row in every.items():
            if m not in self.graph and any(i in self.graph or i in self.between for i in row[1]):
                self.between[m] = row
        self.read_constants(facts)
        self.confirmed, self.seals, self.lines = set(), {}, {}
        self.limits, self.locks, self.unstable, self.free = {}, {}, set(), queue.Queue()
        self.denied = {m.expect.split(" by ")[0].rpartition(":")[2] for m in mutants if " by " in m.expect}
        for i in range(note.JOBS):
            for m in self.graph | self.beside:
                self.link(f"{work}/{i}", m)
            self.free.put(f"{work}/{i}")

    def read_constants(self, facts):
        module = {file: m for m, (file, _) in (self.graph | self.between).items()}
        self.home, self.readers, self.told, under = (collections.defaultdict(set) for _ in range(4))
        defined, self.type = set(), {}
        for row in note.output([self.force], input="".join(f + "\n" for f in module)).split("\n")[:-1]:
            file, c, proves, type, value = row.split("\t")
            self.home[c].add(module[file])
            self.type[c] = type.split()
            under[c].update(type.split(), value.split())
            for d in under[c]:
                self.readers[d].add(c)
            if proves == "false":
                defined.add(c)
            for d in type.split() if proves == "true" else under[c]:
                self.told[d].add(c)  # the meaning of c changes with that of d
        self.theorems = self.home.keys() - defined
        self.types = {c.removesuffix(".rec") for c in defined if c.endswith(".rec")}
        self.short = {c.split(".")[-1] for c in self.home.keys() - defined}
        proved = lambda kind: {c.theorem for c in facts.claims.values() if c.kind == kind}
        below = lambda names: reach(names, under.__getitem__)
        self.listed = below(proved("witness") | proved("claim"))
        lemmas = below(proved("witness")) - below(proved("claim"))
        if self.mine.no_proofs:  # the proofs of the claims are not loaded, so their lemmas are known by their modules
            lemmas = {c for c in lemmas if not any(note.under(m, self.part.words["proofs"]) for m in self.home[c])}
        self.witnesses = proved("witness") | lemmas
        self.vectors = {m for m in self.text if note.under(m, self.part.words["vectors"])}
        evaluates = re.compile(r"^(#guard |#eval|example)|in\s+#eval", re.M)
        self.evaluating = self.vectors | {m for m, text in self.text.items() if evaluates.search(text)}
        self.tests = self.evaluating | {m for c in self.witnesses for m in self.home[c]}
        # On the way to a test, tactic proofs are left out in modules that prove nothing which a definition or csimp needs.
        needed = defined | {c for c, ms in self.home.items() if any("csimp" in self.text.get(m, "") for m in ms)}
        self.proving = set(self.text) - {m for c in below(needed) - defined for m in self.home[c]}

    def link(self, root, module, restore=True):
        base, built = f"{root}/{module.replace('.', '/')}", (self.graph.get(module) or self.beside[module])[0].removesuffix(".olean")
        os.makedirs(os.path.dirname(base), exist_ok=True)
        for end in (".olean", ".olean.server", ".olean.private", ".ir", ".ir.sig", ".lean", ".c"):
            if os.path.lexists(base + end):
                os.remove(base + end)
            if restore and end not in (".lean", ".c") and os.path.exists(built + end):
                os.symlink(os.path.abspath(built + end), base + end)

    def run(self, root, command, limit, changed=(), code=False):
        env = dict(os.environ, LEAN_PATH=f"{root}:{self.part.path()}", LEAN_SYSROOT=note.sysroot(), LEAN_NUM_THREADS="2",
                   LEAN_STACK_SIZE_KB="1000000", MUTANT_ROOT=root, MUTANT_MODULES=" ".join(changed),
                   MUTANT_C="1" if code else "")
        return bounded(command, env, limit, self.mine.memory)

    def command(self, root, test, limit, changed=()):
        return self.run(root, ["sh", "-c", self.mine.vectors, "sh", *test.split()], limit, changed)

    @functools.cache
    def plain(self, module):
        return blank(self.text[module])

    def compile(self, root, module, text, limit, quick=False, path=None, aim="", code=False):
        """Returns {verdict: what fails}, the constants that differ from the built ones, and the declarations."""
        self.link(root, module, restore=False)
        base, built = f"{root}/{module.replace('.', '/')}", self.graph[module][0]
        open(base + ".lean", "w", encoding="utf-8").write(re.sub(r"decide \+kernel(?! *[-+(\w])", DECIDE, text))
        setup = re.sub(r"/lib/lean/(.*)\.olean$", r"/ir/\1.setup.json", built)  # Lake's options and plugins for the module
        options = self.options + (["debug.byAsSorry=true"] if quick else [])
        force = [self.force, base + ".lean", self.part.source(module), module, built, base + ".olean", setup, *options]
        with HEAVY if heavy(self.part, [module]) else contextlib.nullcontext():
            r = self.run(path or root, force, limit, code=code)
        if r.returncode:
            self.link(root, module)
            stopped = "limit" if r.exhausted else "crash"
            return {stopped: f"{module}: exit {r.returncode}"}, [], []
        rows = r.stdout.split("\n")[:-1]
        said = lambda word: [row.split("\t")[1:] for row in rows if row.startswith(word + "\t")]
        declared = [Declaration(name, kind, int(first), int(last)) for name, kind, first, last in said("declared")]
        unproved = {name for name, in said("unproved")}
        lines = text.split("\n")
        for d in declared:
            if d.name in unproved:  # compiled code would run the other side of the equation
                for i in range(d.first - 1, d.last):
                    lines[i] = re.sub(r"@\[csimp\] *|csimp, |, csimp", "", lines[i])
        if "\n".join(lines) != text:
            return self.compile(root, module, "\n".join(lines), limit, quick, path, aim, code)
        found, plain = {}, blank(text).split("\n")
        for message in (json.loads(row) for row in rows if row.startswith("{")):
            if message["severity"] == "error" and (meaning := self.meaning(message, module, declared, lines, plain, aim)):
                verdict, by = meaning
                if verdict not in found or firm(verdict, by):
                    found[verdict] = by
        if any(d.name.split(".")[-1] == "denied" and d.name not in unproved and d.last == len(lines) for d in declared):
            found["denied"] = aim
        if code and "lean_sorry(" in open(base + ".c", encoding="utf-8").read():
            found.setdefault("uncoded", module)
        if "uncoded" in found:
            found.setdefault("proof", found["uncoded"])
        return found, [name for name, in said("changed")], declared

    def meaning(self, error, module, declared, lines, plain, aim):
        """An error's verdict and what fails."""
        line, column, said = error["pos"]["line"], error["pos"]["column"], error["data"]
        d = around(line, declared, lines, plain)
        code = "\n".join(plain[d.first - 1:d.last])
        written, edited = command(code.lstrip()), code not in self.plain(module)
        if UNREAD.match(said) and (edited or "'#eval'" in said or not lines[line - 1][column:].startswith("#eval")):  # not thrown by the program
            return "ill-formed", f"{module}:{line}"
        kind = written if written in ("def", "abbrev") else d.kind or written  # Lean keeps an axiom for a refused definition
        if not d.name and (short := re.match(r"\s*(?:theorem|lemma) (\S+)", code)):  # Lean has dropped it
            full = [c for c, ms in self.home.items() if module in ms and ("." + c).endswith("." + short[1])]
            away = lambda c: (abs(self.lines.get((module, c), (-1e9,))[0] - d.first), len(c))  # namespaces can repeat a name
            d = d._replace(name=min(full, key=away, default=""))
        if kind == "#guard_msgs" and re.search(r"in\s+#(check|print)", code):
            return None  # a copy of the printed statement, which does what claims.lock does
        if not edited and "compiler IR check failed" in said:
            return None  # compiled code that was shared with a module which has not been compiled again
        in_tactic = plain[line - 1][column:column + 1] != lines[line - 1][column:column + 1]
        if kind in ("theorem", "lemma"):
            at = sum(len(l) + 1 for l in lines[d.first - 1:line - 1]) + column
            in_statement = re.search(r"(theorem|lemma|instance) \S*|\Z", code).end() < at < statement_end(code)
            verdict = "ill-formed" if edited and in_statement else "proof"
        elif kind in EVALUATING or kind == "example":
            verdict = "vector"
        else:
            verdict = "proof" if in_tactic else "ill-formed"
        refuted = REFUTED.search(said)
        if d.name in self.witnesses and (verdict == "proof" or not edited and kind not in ("theorem", "lemma")):
            verdict = "witness"
        if module in self.vectors and self.mine.vectors and d.name != aim and kind not in ("theorem", "lemma", "example", *EVALUATING):
            return "uncoded", d.name or module  # a test program that is not compiled decides nothing
        if module in self.vectors and (verdict != "proof" or refuted):
            verdict = "vector"
        if aim and verdict != "ill-formed":
            hit = d.name == aim or (verdict == "vector" and aim in (module, "vector"))
            verdict = "aim" if hit else "proof"
        by = d.name or f"{module}:{line}"
        if LIMIT.search(said):
            return "limit", by
        if verdict == "aim" and d.name == aim and said.startswith("undecided"):
            return verdict, by
        local = re.search(r"nknown identifier .([^.\s]+).$", said, re.M)  # a name that a pattern no longer binds
        if not edited and FOLLOWS.search(said) and not (local and local[1] not in self.short):
            return "proof", by
        if refuted:
            return verdict, by + ", refuted"
        return verdict, by + (", evaluated" if kind in EVALUATING else "")

    def denial(self, module, text, dropped, aim, tactic):
        """The text without the proofs of the theorems dropped, and after the theorem aim its negation."""
        lines = text.split("\n")
        for name in dropped:
            first, last = self.lines.get((module, name), (0, len(lines) + 1))
            if last <= len(lines):
                old = "\n".join(lines[first:last])
                new = old[:statement_end(blank(old))] + " := sorry"
                lines[first:last] = (new + "\n" * (old.count("\n") - new.count("\n"))).split("\n")
        if module in self.home[aim]:
            scopes = [[]]  # the variables that include has put in force
            for line in blank("\n".join(lines)).split("\n"):
                if re.match(r"(\w+ )*(section|namespace|mutual)\b", line):
                    scopes.append([])
                elif re.match(r"end\b", line):
                    scopes.pop()
                elif re.fullmatch(r"include .*(?<! in)", line.rstrip()):
                    scopes[-1] += line.split()[1:]
            omit = f"omit {' '.join(sum(scopes, []))} in " * any(scopes)
            lines.append(f"{omit}theorem denied : ¬type_of% @_root_.{aim} := by {tactic}")
        return "\n".join(lines)

    def attempt(self, root, built, texts, expect, haste=True, alone=False):
        """Compiles the changed modules first, next the way to the tests, and last the proofs up to the first that fails."""
        failed, changed, steps, stopped, stale = {}, set(), [], [], list(self.between)
        expect, _, tactic = expect.partition(" by ")
        test = expect.removeprefix("vector ") if expect.startswith("vector ") else ""
        aim = expect if test else "" if expect == "same" else expect.rpartition(":")[2]
        commanded = self.mine.vectors and (test or aim in ("", "vector"))

        def settled(m, quick=False):
            """Compiles m. A verdict ends the search, but with --strict not that of a broken witness or example."""
            built.add(m)
            steps.append((m, quick))
            limit, text = self.limit(m), texts.get(m, self.text[m])
            if m in self.home[aim] and m not in texts:  # what follows the theorem is not needed
                text = "\n".join(text.split("\n")[:self.lines.get((m, aim), (0, None))[1]])
            if tactic:
                text = self.denial(m, text, () if m in texts else [aim] if alone else self.denied, aim, tactic)
            found, names, _ = self.compile(root, m, text, limit, quick, aim=aim, code=commanded)
            if tactic and "aim" in found:  # in a changed module the old proof stands, and may break
                found["proof" if m in texts else "ill-formed"] = found.pop("aim")
            stale.extend(by for by in found.values() if ": exit " in by)
            if "denied" in found and not stale:  # the old file of a stopped module proves what may no longer hold
                found["aim"] = aim + ", refuted"
            if "limit" in failed:  # a module that was stopped keeps its old file, which may not load beside the new ones
                found.pop("crash", None)
            changed.update(set(names) - self.unstable)
            changed.update(n.rsplit(".", 2)[0] for n in names if n.endswith("._default"))  # no term names a default value
            stopped.extend(by.split(":")[0] for v, by in found.items() if v == "limit")
            failed.update({v: by for v, by in found.items() if v not in failed or firm(v, by)})
            for v in ("crash", "ill-formed", "aim", "vector", "witness"):
                if v in failed and (v not in ("vector", "witness") or not self.mine.strict or firm(v, failed[v])):
                    return v, failed[v]

        reached = reach(texts, self.importers.__getitem__)
        above = [m for m in self.graph if m in reached]
        for m in above[:max(map(above.index, texts)) + 1]:
            if m in texts or texts.keys() & reach([m], self.importers.__getitem__):
                if verdict := settled(m):
                    return verdict
        if not changed and not failed:
            return "same", ""
        reading = {m for c in reach(changed, self.told.__getitem__) for d in self.readers[c] for m in self.home[d]}
        reading |= self.evaluating | self.home[aim] | {aim}
        # COMMAND may link the C code, which needs all that lies between.
        again = [m for m in above if m not in built and (m in reading or commanded)]
        if test:
            tests = self.vectors
        elif aim == "vector":
            tests = self.evaluating
        elif aim:
            tests = self.home[aim] or {aim}
        else:
            tests = self.tests
        hasty = self.proving - tests if haste else set()
        if tactic and haste:  # the proofs beside the theorem are likely to serve the tactic
            folder = lambda m: m.rpartition(".")[0]
            hasty = {m for m in self.text if folder(m) not in map(folder, tests)}
        below = lambda test: reach([test], lambda m: self.graph[m][1] if m in self.graph else []).intersection(again)
        ways = sorted((below(m) for m in again if m in tests), key=lambda way: (heavy(self.part, way), len(way)))  # the nearest test first
        way = set().union(*ways)
        for near in ways:
            for m in again:
                if m in near and m not in built and (verdict := settled(m, m in hasty)):
                    return verdict
        if tactic and not alone:  # the negation may need a proof that was left out, or that another change denies
            while built:
                self.link(root, built.pop())
            return self.attempt(root, built, texts, f"{expect} by {tactic}", False, not haste)
        if commanded and "uncoded" not in failed:
            r = self.command(root, test, self.limit((test,)), texts)
            if r.exhausted or r.returncode in BROKEN or (r.returncode and EXHAUSTED.search(r.stdout)):
                failed.setdefault("limit", "command")
                stopped.append("command")
            elif r.returncode:
                self.confirm(root, test, texts, steps)
                return "vector", "command, evaluated"
        if not self.mine.no_proofs and not expect:
            for m in again:
                if failed.keys() & {"vector", "witness", "proof"}:
                    break
                if m in reading and (m in hasty or m not in way) and (verdict := settled(m)):
                    return verdict
        if aim and "limit" in failed:
            return "limit", failed["limit"]
        order = sorted(("vector", "witness", "proof", "limit"), key=lambda v: not firm(v, failed.get(v, "")))
        verdict, by = next(((v, failed[v]) for v in order if v in failed), ("survived", ""))
        tested = [s for s in stopped if s in self.witnesses or s == "command" or self.tests & (self.home.get(s, set()) | {s})]
        if verdict == "proof" and not firm(verdict, by) and tested:
            by += f", limit in {tested[0]}"
        return verdict, by

    def confirm(self, root, test, changed, steps):
        """COMMAND has to pass if the same modules are compiled in the same place without the change."""
        key = test, *sorted(changed)
        with self.locks.setdefault(("confirm", key), threading.Lock()):
            if key not in self.confirmed:
                for m, quick in steps:
                    self.compile(root, m, self.text[m], 0, quick, code=True)
                if (r := self.command(root, test, 0, changed)).returncode:
                    sys.exit(f"COMMAND fails without the change in {' '.join(changed)}; a module that it imports may be"
                             f" missing under the word vectors\n{r.stdout[-2000:]}")
                self.confirmed.add(key)

    def limit(self, module):
        """The unchanged module, or COMMAND with the words (TEST,), must pass when first encountered. Its time sets the limit."""
        with self.locks.setdefault(module, threading.Lock()):
            if module not in self.limits:
                start = time.time()
                if fault := self.unchanged(module):
                    sys.exit(f"the unchanged tree does not pass: {module}: {fault}")
                self.limits[module] = int(self.mine.time * (time.time() - start) + 60)
        return self.limits[module]

    def unchanged(self, module):
        if module not in self.text and not isinstance(module, tuple):
            return "no source"
        with tempfile.TemporaryDirectory() as aside:
            if isinstance(module, tuple):
                return self.command(aside, module[0], 0).returncode
            found, changed, declared = self.compile(aside + "/out", module, self.text[module], 0, path=aside)
        self.lines.update({(module, d.name): (d.first - 1, d.last) for d in declared})
        self.unstable.update(changed)  # auxiliary constants, whose numbers depend on the order of Lean's threads
        stale = [d.name for d in declared if d.name in changed and "_aux_" not in d.name]  # DECIDE changes macros
        return found or (stale and f"the compiled file is not of this source: {' '.join(stale[:5])}")

    def sealed(self, module, theorem):
        """The definitions under the word seal that the unchanged proof of the theorem does not need to unfold."""
        with self.locks.setdefault(("seal", theorem), threading.Lock()):
            if theorem not in self.seals:
                first, last = self.lines[module, theorem]
                lines = self.text[module].split("\n")[:last]

                def passes(names):
                    line = f"set_option debug.byAsSorry false in seal {' '.join(names)} in {lines[first]}"
                    with tempfile.TemporaryDirectory() as aside:
                        text = "\n".join([*lines[:first], line, *lines[first + 1:]])
                        return not self.compile(aside + "/out", module, text, self.limit(module), True, path=aside)[0]

                def grown(kept, names):
                    if not names or passes(kept + names):
                        return kept + names
                    half = len(names) // 2
                    return grown(grown(kept, names[:half]), names[half:]) if half else kept

                words = self.part.words["seal"]
                below = reach([module], lambda m: self.graph[m][1] if m in self.graph else [])
                named = [c for c in words if c not in self.types and (not self.home[c] or self.home[c] & below)]
                typed = [c for c in self.type[theorem] if c not in words and self.types.intersection(words, self.type[c])]
                self.seals[theorem] = grown([], named + typed)
        return self.seals[theorem]

    def judge(self, mutant):
        """After a limit in a theorem, Lean tries once more with sealed definitions."""
        verdict, by = self.once(mutant)
        theorem = mutant.owner.rpartition(":")[2] if ":" in by else by  # only the module is known
        proved = lambda m: "sorry" not in "".join(self.text[m].split("\n")[slice(*self.lines[m, theorem])])  # not in a Challenge
        module = min((m for m in self.home[theorem] if (m, theorem) in self.lines and proved(m)), default="")
        if verdict == "limit" and theorem in self.theorems and by.split(":")[0] in (theorem, module):
            if module and (names := self.sealed(module, theorem)):
                at = sum(len(line) + 1 for line in self.text[module].split("\n")[:self.lines[module, theorem][0]])
                seal = module, at, "", f"seal {' '.join(names)} in "
                verdict, by = self.once(mutant._replace(edits=(*mutant.edits, seal)))
                by += ", sealed" * (by == theorem and verdict != "limit")
        return verdict, by

    def once(self, mutant):
        texts = {}
        for m, start, old, new in sorted(mutant.edits, reverse=True):
            text = texts.get(m, self.text[m])
            texts[m] = text[:start] + new + text[start + len(old):]
        root, built = self.free.get(), set()
        try:
            verdict, by = self.attempt(root, built, texts, mutant.expect)
        finally:
            for m in built:
                self.link(root, m)
            self.free.put(root)
        if verdict == "aim":
            aim = mutant.expect.split(" by ")[0].rpartition(":")[2]
            if self.mine.strict and not self.mine.no_proofs and self.home[aim] and aim not in self.listed:
                return "unexpected", f"{aim} lies under no claim or witness"
            return "witness" if aim in self.witnesses else "proof" if self.home[aim] else "vector", by
        if mutant.expect == "same" and verdict in ("same", "survived", "proof"):
            return "same", ""
        if mutant.expect and mutant.expect != "same" and verdict in ("vector", mutant.expect):
            return verdict, by
        if mutant.expect and verdict not in ("limit", "crash"):
            return "unexpected", f"{verdict} {by}"
        return verdict, by
