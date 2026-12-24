"""check.py mutate [OPTION]…

Makes one small change at a time to the definitions under the claims and to their statements, compiles what depends
on the change, and names what notices it:

  ill-formed  a definition or the statement is no longer accepted
  vector      a #guard, #eval or example, a module under the word vectors, or COMMAND fails
  witness     a witness fails, or a proof that lies under a witness and under no claim
  proof       another proof fails
  limit       nothing fails, but Lean or COMMAND meets a limit of time, memory or depth, or COMMAND is killed, timed out or ends by SIGSEGV or SIGBUS
  same        the change gives the same term
  survived    nothing notices
  unexpected  a written change has another outcome than mutants.txt names
  crash       the compiler stops for another reason

The last column names what fails. It adds "refuted" if Lean has evaluated a statement to false, and "evaluated" if a
computed value differs. Without either word, a proof has broken; that shows only that it used the old text.
It adds "limit in" and a name if a proof has broken and a witness, a module with tests or COMMAND has met a limit.
It adds "sealed" if the proof met a limit and then failed with the definitions under the word seal kept folded.

The check fails on unexpected and crash, and on survived and limit unless survivors.txt explains them. Its rows have
the first two columns as printed and then the reason, between tabs.

mutants.txt adds written changes: [PART:]MODULE, what it does, old text, new text, between tabs, with \n for a new
line. Rows that say the same in the second column are one change. A fifth column names the outcome:
  [MODULE:]THEOREM  this theorem fails; only the way to it is compiled
  [MODULE:]THEOREM by TACTIC  the tactic proves the negation of this theorem from the three standard axioms
  MODULE            a vector in this module fails
  vector [WORD…]    a vector fails; with words, COMMAND with these arguments
  same              no vector or witness notices
  ill-formed        without this word, a written change that is ill-formed or the same is a fault

  --list             prints the changes and runs none
  --lists NAME       reads mutants-NAME.txt and survivors-NAME.txt in place of the two files
  --only PATTERN     changes in these declarations or modules; can be repeated
  --under NAME       changes what lies under these witnesses, such as programs that COMMAND runs, and not the claims
  --sample N         N of the generated changes (--seed S draws others), and all written ones
  --own              generated changes alone, each in the part whose word modules names its file, if there is one.
                     A run on all parts fails if that part has no claim over a change; with --sample it counts these
  --strict           a broken proof, witness or example has to be explained too, and a theorem named in mutants.txt
                     has to lie under a claim or witness
  --no-proofs        compiles only the way to vectors and witnesses, and reads =Challenge without its proofs
  --vectors COMMAND  a shell command that tests the changed modules. It finds them through LEAN_PATH, their names in
                     MUTANT_MODULES, and their text and C code under MUTANT_ROOT. It has to pass there without the change
  --reads PATH       a file or folder that COMMAND reads, for --resume and --record; can be repeated
  --time F           the limit is F (4) times the time of the unchanged module, and a minute
  --memory GB        the limit of memory for one module or COMMAND (8)
  --share K/N        every Nth change from the Kth on, K from 1 to N
  --resume FILE      keeps the verdicts, and takes those that FILE holds for the same sources and options. A run on the
                     joined files of all shares sums them up
  --keep-limits      takes the verdicts with a limit from FILE too, which are otherwise tried again
  --record FILE      stores the run by tools/check/record.py, but not that of one share
  --selftest         runs the small project in mutate-test
The paths of --record and --reads start at the folder in which the command is given."""
import argparse, collections, concurrent.futures, glob, hashlib, os, re, shutil, subprocess, sys, tempfile
import note
from bench import Bench, firm, modules
from changes import blank, generated, operands, places, statement_end, written


def table(file):
    rows = open(file, encoding="utf-8").read().split("\n") if os.path.exists(file) else []
    return [row.split("\t") for row in rows if row.strip() and row[0] != "#"]


def digest(*things):
    return hashlib.sha256(repr(things).encode()).hexdigest()[:16]


def scanned(part, no_proofs):
    """The facts of a part. With no_proofs, what a Challenge states is read from it alone."""
    stating = set()
    if no_proofs:
        stating = {name[1:] for kind, _, name in part.claims if kind == "claim" and name[0] == "="}
        part.claims = [(kind, name[1:] if name[1:] in stating else top, name) for kind, top, name in part.claims]
        part.modules = []
    facts = note.scan(part)
    for name, claim in facts.stated.items():
        if note.under(claim.place.module, stating):
            facts.claims[name] = claim._replace(kind="claim", theorem=name)
            facts.faults = [f for f in facts.faults if not f.startswith((f"no theorem {name} ", f"sorry in {name} "))]
    if facts.faults:
        sys.exit("\n".join(facts.faults))
    return facts


def chosen(every, by_hand, mine):
    wanted = lambda m: any(note.matches(p, name) for p in mine.only or ["*"] for name in (m.owner, m.edits[0][0]))
    every, by_hand = list(filter(wanted, every)), list(filter(wanted, by_hand))
    if mine.sample is not None:  # by a hash, so that the draw stays if other text changes
        every = sorted(every, key=lambda m: digest(mine.seed, m.owner, m.what))[:mine.sample]
    return sorted(every + by_hand, key=lambda m: m.edits)


def tree(args, mine, sources):
    """A hash of all that a verdict depends on, but the change."""
    files = [*sources, args.claims, *glob.glob("lake*"), *(f"{note.HERE}/{f}" for f in ("bench.py", "Force.lean"))]
    for path in mine.reads:
        path = os.path.join(args.start, path)
        files += [path, *glob.glob(path + "/**", recursive=True)]
    texts = [hashlib.sha256(open(f, "rb").read()).hexdigest() for f in files if os.path.isfile(f)]
    return digest(sorted(texts), note.output(["lean", "--version"]), mine.vectors, mine.no_proofs, mine.strict, mine.under)


class Fixed(dict):
    """Gains no key when threads ask for an unknown name while others go through the names."""

    def __missing__(self, key):
        return set()


def verdicts(part, facts, mutants, mine, key):
    """Yields the verdict on each change and what fails, in order."""
    kept = open(mine.resume, "a+", encoding="utf-8")
    kept.seek(0)
    rows = [row.rstrip("\n").split("\t") for row in kept]
    done = {r[0]: (r[3], r[4]) for r in rows if len(r) == 5 and r[3] != "crash"
            and (mine.keep_limits or r[3] != "limit" and ", limit in " not in r[4])}

    def judge(mutant):
        if key(mutant) in done:
            return done[key(mutant)]
        found = bench.judge(mutant)
        kept.write("\t".join([key(mutant), mutant.owner, mutant.what, *found]) + "\n")
        kept.flush()
        return found

    with tempfile.TemporaryDirectory() as work, concurrent.futures.ThreadPoolExecutor(note.JOBS) as pool:
        bench = Bench(part, facts, work, mutants, mine) if any(key(m) not in done for m in mutants) else None
        if bench:
            bench.home = Fixed(bench.home)
        yield from pool.map(judge, mutants)


def fault(mutant, verdict, by, by_hand, explained, strict):
    broken = verdict in ("vector", "witness", "proof") and not firm(verdict, by)
    if verdict == "crash":
        return f"the compiler stopped ({by}): {mutant.what}"
    if verdict == "unexpected" or (by_hand and verdict in ("ill-formed", "same") and verdict != mutant.expect):
        return f"mutants.txt: not as written: {mutant.what}"
    if explained:
        needless = not broken and verdict not in ("survived", "limit")
        return f"survivors.txt: the verdict is {verdict}: {mutant.what}" if needless else None
    if verdict in ("survived", "limit") or (strict and broken and not mutant.expect):
        return f"not explained: {mutant.owner}\t{mutant.what}"


def options(more):
    parser = argparse.ArgumentParser(usage=__doc__)
    parser.add_argument("--sample", type=int)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--only", action="append")
    parser.add_argument("--under", action="append")
    parser.add_argument("--vectors")
    parser.add_argument("--time", type=float, default=4)
    parser.add_argument("--memory", type=float, default=8)
    parser.add_argument("--lists")
    parser.add_argument("--record")
    parser.add_argument("--reads", action="append", default=[])
    parser.add_argument("--resume", default=os.devnull)
    parser.add_argument("--share", default="1/1")
    for flag in ("--strict", "--own", "--keep-limits", "--no-proofs", "--list", "--selftest"):
        parser.add_argument(flag, action="store_true")
    mine = parser.parse_args(more)
    if not (share := re.fullmatch(r"(\d+)/(\d+)", mine.share)) or not 1 <= int(share[1]) <= int(share[2]):
        sys.exit("--share K/N counts K from 1 to N")
    if mine.record and share[2] != "1":
        sys.exit("--record is for a run on all shares")
    return mine


def shown(mine, parts):
    """The options that choose or judge changes, for the record."""
    given = {k: getattr(mine, k) for k in ("only", "under", "sample", "own", "strict", "no_proofs", "vectors")}
    given |= {"seed": None if mine.seed == 1 else mine.seed, "part": parts or None}
    return ", ".join(k if v is True else f"{k} {v}" for k, v in given.items() if v is not None and v is not False)


def main(args, more):
    mine = options(more)
    if mine.selftest:
        return selftest()
    changes, reasons = (name + (f"-{mine.lists}" if mine.lists else "") + ".txt" for name in ("mutants", "survivors"))
    if mine.lists and not (os.path.exists(changes) or os.path.exists(reasons)):
        sys.exit(f"neither {changes} nor {reasons} exists")
    explained = {(r[0], r[1]) for r in table(reasons) if len(r) > 2 and r[2].strip()}
    report, counts, faults, known, files = [], collections.Counter(), [], set(), set()
    real = lambda part, m: os.path.realpath(part.source(m))
    owned = {real(part, m) for part in note.parts(args.claims) for m in part.modules} if mine.own else set()
    drawn, idle = collections.Counter(), set(mine.only or [])
    for part in note.parts(args.claims, args.part):
        named = set(part.modules)
        facts = scanned(part, mine.no_proofs)
        if mine.under:
            kind = lambda name: "claim" if any(note.matches(u, name) for u in mine.under) else "witness"
            facts.claims = {name: c._replace(kind=kind(name)) for name, c in facts.claims.items()}
        every, by_hand = list({m[:2]: m for m in generated(part, facts)}.values()), written(part, changes)
        known |= {m[:2] for m in every + by_hand}
        faults += [f"no source of {m}, which lies under a claim" for m in sorted({p.module for p in places(part, facts)}) if not part.source(m)]
        if mine.own:
            place = {m: (real(part, m.edits[0][0]), m.edits) for m in every}
            drawn.update(dict.fromkeys(place.values(), 0))
            every, by_hand = [m for m in every if m.edits[0][0] in named or place[m][0] not in owned], []
            drawn.update(place[m] for m in every)
        idle -= {p for p in idle if any(note.matches(p, n) for m in every + by_hand for n in (m.owner, m.edits[0][0]))}
        mutants = chosen(every, by_hand, mine)
        if mine.list:
            print(*(f"{m.owner}\t{m.what}" for m in mutants), sep="\n")
            continue
        sources = {m: part.source(m) for m in modules(part, facts, by_hand) if part.source(m)}
        for m, source in sources.items():  # for the record: the top folder or file; outside the start folder, the file
            outside = os.path.relpath(source, args.start).startswith("..")
            files.add(source if outside or "." not in m else source[:-len(m + ".lean")] + m.split(".")[0])
        k, n = map(int, mine.share.split("/"))
        mutants, rest = mutants[k - 1::n], tree(args, mine, sources.values())
        for mutant, (verdict, by) in zip(mutants, verdicts(part, facts, mutants, mine, lambda m: digest(rest, m))):
            excused = mutant[:2] in explained
            faults.append(fault(mutant, verdict, by, mutant in by_hand, excused, mine.strict))
            counts[verdict] += 1
            counts["firm"] += firm(verdict, by)
            report.append("\t".join([mutant.owner, mutant.what, verdict + (", explained" if excused else ""), by]))
            print(report[-1], flush=True)
    if mine.list:
        return 0
    every_part, whats = note.parts(args.claims), {what for _, what in known}
    aside = [p for p in every_part if args.part and not any(note.matches(pattern, p.name) for pattern in args.part)]
    for r in table(changes):
        only, _, module = r[0].rpartition(":")
        if r[1] not in whats and not any(only in ("", p.name) and p.source(module) for p in aside):
            faults.append(f"mutants.txt: no source of {r[0]}")
    faults += [f"survivors.txt: no such change: {what}" for owner, what in sorted(explained - known)
               if not owner.startswith(tuple(p.key("") for p in aside))]
    faults += [f"--only {p} names nothing" for p in sorted(idle)]
    lost = [] if args.part else [e[0][0] for (_, e), n in drawn.items() if not n]
    if mine.sample is None:
        faults += [f"--own: text in {m} lies under no claim of its part" for m in sorted(set(lost))]
    faults = list(filter(None, faults))
    verdict = "FAIL" if faults or not report else "PASS"
    evaluated = counts.pop("firm", 0)
    listed = ", ".join(f"{n} {k}" for k, n in sorted(counts.items()))
    summary = f"{verdict} mutate: {len(report)} of {len(known)} changes: {listed}; {evaluated} refuted or evaluated"
    summary += f"; {len(lost)} under no claim of their part" * bool(lost)
    print(*faults, summary, sep="\n")
    if mine.record:
        files.update(filter(os.path.exists, [args.claims, changes, reasons]))
        files = sorted({os.path.relpath(f, args.start) for f in files} | set(mine.reads))
        sys.path.append(note.HERE + "/../check")
        import record
        os.chdir(args.start)
        record.write(mine.record, "lean-mutants", verdict, files, "\n".join([*report, summary]), options=shown(mine, args.part))
    return verdict == "FAIL"


def selftest():
    """The project in mutate-test has written changes for each verdict, each named after it."""
    with tempfile.TemporaryDirectory() as work:
        shutil.copytree(note.HERE + "/mutate-test", work, dirs_exist_ok=True)
        env = dict(os.environ, LEAN_PATH=work + "/out", PATH=f"{note.sysroot()}/bin:{os.environ['PATH']}")
        os.makedirs(work + "/out")
        for m in ("Spec", "Proof", "Witness"):
            note.output(["lean", "-o", f"out/{m}.olean", f"{m}.lean"], cwd=work, env=env)
        wrong = []

        def run(*words, part="*", **files):
            """Runs mutate with these files in place of mutants.txt, survivors.txt, Witness.lean or claims.txt."""
            names = {"mutants": "mutants.txt", "survivors": "survivors.txt", "witness": "Witness.lean", "claims": "claims.txt"}
            for name, file in names.items():
                stored = f"{note.HERE}/mutate-test/{file}"
                text = files.get(name, open(stored, encoding="utf-8").read() if os.path.exists(stored) else "")
                open(f"{work}/{file}", "w", encoding="utf-8").write(text)
            r = subprocess.run([sys.executable, note.HERE + "/check.py", *["--part", part] * (part != "*"), "mutate", *words], cwd=work, env=env,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            return r.stdout

        def expect(words, said):
            if words not in said:
                wrong.append(f"expected {words!r} in:\n{said[-1500:]}")

        said = run("--sample", "0")
        rows = [row.split("\t") for row in said.split("\n") if row.count("\t") == 3]
        wrong += [f"wrong verdict: {r}" for r in rows if r[1].split(":")[0] != r[2]]
        if len({r[2] for r in rows}) != 9:
            wrong.append("verdicts are missing")
        expect("FAIL", said)
        expect("the compiler stopped", said)

        expect("\n  b := 2", blank("def s : S where\n  a := by\n    simp\n  b := 2"))
        expect("P x :=   \n      \n", blank("theorem t :\n    P x := by\n  simp\n"))
        for code in ("theorem t : match x with\n    | 0 => f (fun y =>\n y)\n    | _ => b §:= p", "theorem t : ∀ x, match x with\n    | 0 => a\n    | _ => b§\n  | 0 => p\n  | _ => q",
                     "theorem t (h : a ≤\n    |(f fun x => b) - f fun x => c|) : d §:= p", "theorem t : ∀ x, match x with | 0 => a | _ => b§\n  | 0 => p\n  | _ => q",
                     "theorem t : a →\n    |f fun x => b| ≤ c §:= p",
                     "theorem t : ∀ x, a§\n  | 0 => p\n  | _ => match x with\n    | _ => q"):
            if statement_end(code.replace("§", "")) != code.index("§"):
                wrong.append(f"end of the statement in {code!r}")
        for code, *parts in [
                (":= if a ∧ b then c else d", "a", "b"), (":= a ∧ if b then c else d ∨ e", "a", "d", "e", "if b then c else d ∨ e"),
                (":=\n  let x := f\n    y\n  a ∧ b", "a", "b"), (":= ∀ s, let c := f s\n  a → b", "a", "b"),
                ("\n  | 0 => a ∧ b\n  | _ => c", "a", "b"), (":= {x | a ∧ b}", "a", "b"), ("(x : {y // a ∧ b})", "a", "b", "{y // a ∧ b}"),
                (":= a ∧ match x with\n  | 0 => b\n  | _ => c", "a", "match x with\n  | 0 => b\n  | _ => c"),
                (":= match x with\n  | 0 => a ∧ match y with\n    | 0 => b\n  | _ => c", "a", "match y with\n    | 0 => b"),
                (":= a ∧ ∀ x : T, b", "a", "∀ x : T, b"), ("(h : ∃ x, b)", "∃ x, b"), (":= a ∧ ∑ i, f i = 3", "a", "∑ i, f i = 3"),
                (":= a ∧ f fun x => b", "a", "f fun x => b"), (":= x :: l = m ∧ |y| ≤ 1", "x :: l = m", "|y| ≤ 1"),
                (":= do\n  let t ← f fun x => a ∧ b\n  if ← g then\n    t := c ∨ d\n    h\n  else\n    return e ∧ f", *"abcdef"),
                (":= do\n  while a ∧ b do\n    h\n  g <| c ∨ d", *"abcd"), (":= { p := a ∧ b\n     q x := c }", "a", "b"),
                (":= do\n  if a then\n    b\n  else if c then\n    t := a ∧ b\n    e\n  else\n    x := c ∧ d\n  g", *"abcd"),
                (":= do\n  for h : i in l do\n    x := a ∨ b\n  try\n    y := c ∧ d\n  catch e =>\n    z := e ∧ f\n  g", *"abcdef"),
                (":= ⨆ _ : a ∧ b, c", "a", "b"), (":= ∀ s, let c := a ∧\n    b\n  c → d", *"abcd"), (":= ⋃₀ S = U ∧ b", "⋃₀ S = U", "b"),
                ("where\n  p : a ∧ b\n  q {x : T} : c", *"abc"), (":= a <+: b ∧ c <:+ d", "a <+: b", "c <:+ d"),
                (":=\n  let f : T\n    | 0 => a ∧ b\n    | _ => c\n  d ∨ e", *"abde"), (":= {x|a ∧ b}", "a", "b"), (":= a ∧ 1 ≤ 𝔼 x ∈ s, f x", "a", "1 ≤ 𝔼 x ∈ s, f x"), (":= {x : T|a ∧ b}", "a", "b"),
                (":= a ∧ | x - y | ≤ 1", "a", "| x - y | ≤ 1"), (":= 1 ≤ | x | → b", "1 ≤ | x |", "b"), ("{h : a ∧ 1 ≤ |x|}", "a", "1 ≤ |x|")]:
            if (got := sorted(code[start:end].strip() for start, end, *_ in operands(code))) != sorted(parts):
                wrong.append(f"operands {got} in {code!r}")
        one = lambda *row: "\t".join(row) + "\n"
        for old, new in ("n ≠ 7", "7 ≠ n"), (":= 6", ":= double 3"), (":= 3", ":= 30"):  # a witness, an example, a proof
            row = one("Spec", "w", old, new)
            expect("PASS", run("--sample", "0", mutants=row))
            expect("not explained", run("--sample", "0", "--strict", mutants=row))
            expect("PASS", run("--sample", "0", "--strict", mutants=row, survivors=one("Spec", "w", "why")))
        for row in (one("Spec", "w", "n < 10", "n < 8"), one("Spec", "w", "n + n", "n + n + 1")):
            expect("PASS", run("--sample", "0", "--strict", mutants=row))
            expect("the verdict is", run("--sample", "0", mutants=row, survivors=one("Spec", "w", "why")))
        step, spare = one("Spec", "w", ":= 3", ":= 30"), one("Spec", "w", ":= 5", ":= 7")
        expect("w\tsurvived", run("--sample", "0", "--no-proofs", mutants=step))
        seven = '! grep -qs ":= 7" "$MUTANT_ROOT/Spec.lean"'
        expect("w\tvector", run("--sample", "0", "--vectors", seven, mutants=spare))
        expect("fails without the change", run("--sample", "0", "--vectors", 'test -z "$MUTANT_MODULES"', mutants=spare))
        slow = 'test -z "$MUTANT_MODULES" || sleep 9'
        expect("w\tlimit", run("--sample", "0", "--memory", "1e-6", "--vectors", slow, mutants=spare))
        late = ("--sample", "0", "--vectors", slow, "--resume", "late")
        expect("w\tproof\tclaim, limit in command\n", run(*late, "--memory", "1e-6", mutants=step))
        expect("w\tproof\tclaim\n", run(*late, mutants=step))
        named = ("--sample", "0", "--vectors", 'test "$*" != "a b" || ' + seven)
        expect("w\tvector", run(*named, mutants=spare.replace("\n", "\tvector a b\n")))
        expect("w\tsurvived", run(*named, mutants=spare))
        expect("no source of Nowhere", run("--sample", "0", mutants=step + one("Nowhere", "x", "a", "b")))
        expect("no such change", run("--sample", "0", mutants=step, survivors=one("Spec", "x", "why")))

        limited = ("--sample", "0", "--vectors", slow, "--resume", "limits")
        expect("w\tlimit", run(*limited, "--memory", "1e-6", mutants=spare))
        expect("w\tlimit", run(*limited, "--keep-limits", mutants=spare))
        expect("w\tsurvived", run(*limited, mutants=spare))

        deep = "def deep (n : Nat) : Nat := Nat.rec 0 (fun _ k => k + 1) (n * 10 ^ 6)\ntheorem big : deep 1 = deep 1 := by rfl\n"
        os.makedirs(work + "/deep")
        open(work + "/deep/Deep.lean", "w").write(deep)
        note.output(["lean", "-R", "deep", "-o", "out/Deep.olean", "deep/Deep.lean"], cwd=work, env=env)
        row, claims = one("Deep", "w", "= deep 1", "= deep 2"), "source deep\nclaim Deep big\n"
        expect("w\tlimit", run("--sample", "0", mutants=row, claims=claims))
        expect("w\tproof\tbig, sealed", run("--sample", "0", mutants=row, claims=claims + "seal deep\n"))
        lines = deep.split("\n")  # the same theorem in a Challenge
        for m, text in ("Def", lines[0]), ("Ask", "import Def\n\n" + lines[1].replace("rfl", "sorry")), ("Say", "import Def\n" + lines[1]):
            open(f"{work}/deep/{m}.lean", "w").write(text.replace("deep 1 =", "deep one =") + "\ndef one := 1\n" * (m == "Def"))
            note.output(["lean", "-R", "deep", "-o", f"out/{m}.olean", f"deep/{m}.lean"], cwd=work, env=env)
        row, claims = one("Def", "w", "one := 1", "one := 2"), "source deep\nclaim Say =Ask\nseal deep\n"
        expect("w\tproof\tbig, sealed", run("--sample", "0", mutants=row, claims=claims))
        twins = "structure Box (n : Nat)\ndef z : Box (deep 1) := {}\ntheorem A.big : True := trivial\nnamespace Long\n"
        open(work + "/deep/Twin.lean", "w", encoding="utf-8").write(f"{lines[0]}\n{twins}theorem big : (z : Box (deep 1)) = z := rfl\nend Long\n")
        note.output(["lean", "-R", "deep", "-o", "out/Twin.olean", "deep/Twin.lean"], cwd=work, env=env)
        row = one("Twin", "w", "(z : Box (deep 1", "(z : Box (deep 2")  # Lean drops the theorem
        expect("w\tlimit\tLong.big", run("--sample", "0", mutants=row, claims="source deep\nclaim Twin Long.big\n"))

        witness = open(note.HERE + "/mutate-test/Witness.lean", encoding="utf-8").read()
        both = one("Spec", "w", ":= 4", ":= 40000") + one("Spec", "w", ":= 3", ":= 30")
        expect("w\tproof\tclaim, limit in sum\n", run("--sample", "0", mutants=both))
        kept = ("--sample", "0", "--resume", "kept")
        expect("w\tvector", run(*kept, mutants=spare, witness=witness + "#guard spare == 5\n"))
        expect("w\tsurvived", run(*kept, mutants=spare))
        expect("w\tvector", run("--sample", "0", mutants=spare, witness=witness + "#guard spare == 5\n" * 120))
        program = dict(claims="claim Proof claim\nvectors Witness\n")  # as a test program for COMMAND
        fast = '! test -e "$MUTANT_ROOT/Spec.c" || ! grep -q 999 "$MUTANT_ROOT/Spec.lean"'
        expect("w\tvector", run("--sample", "0", "--vectors", fast, mutants=one("Spec", "w", "n + n", "n + n + n / 999"), **program))
        undecided = one("Spec", "w", "n < 10", "∃ m, n < m", "vector a b")
        expect("w\tunexpected", run(*named, mutants=undecided, **program))
        stuck = ("Spec", "w", "n + n", "n + n + System.Platform.numBits % 32")  # the kernel decides neither side
        expect("w\tproof\teven\n", run("--sample", "0", mutants=one(*stuck, "even")))
        expect("; 0 refuted", run("--sample", "0", mutants=one(*stuck)))
        expect("w\tproof\teven, refuted\n", run("--sample", "0", mutants=one("Spec", "w", "n + n", "n + n + 2", "even")))
        false = ("Witness", "w", "eight : small 8", "eight : small 12")  # the theorem that is denied lies in the changed module
        expect("\teight, refuted\n", run("--sample", "0", mutants=one(*false, "eight by unfold small; decide")))
        expect("w\tunexpected", run("--sample", "0", mutants=one(*false, "eight by exact fun _ => absurd eight.1 (by decide)")))
        two = one("Spec", "w", ":= 11", ":= 12", "eleven by have := eight; intro h; exact this.2 (absurd h (by decide))")
        expect("w\twitness\televen, refuted\n", run("--sample", "0", mutants=two + one("Spec", "v", "n < 10", "n < 6", "eight by unfold small; decide")))
        for m, text in ("K", "def k := 1"), ("Inc", "import K\nvariable (h : 1 = 2)\ninclude h\ntheorem inc : k = 1 := rfl"), (
                "Ins", "import K\nvariable [Inhabited Empty]\ntheorem ins : k = 1 := rfl"), ("Tru", "import K\nvariable (h : 1 = 1)\ninclude h\ntheorem tru : k = 1 := rfl"):
            open(f"{work}/deep/{m}.lean", "w").write(text + "\n")
            note.output(["lean", "-R", "deep", "-o", f"out/{m}.olean", f"deep/{m}.lean"], cwd=work, env=env)
        for found, aim in ("unexpected", "inc by exact absurd h (by decide)"), ("unexpected", "ins by exact (default : Empty).elim"), (
                "proof\ttru, refuted", "tru by exact fun t => absurd (t rfl) (by decide)"):  # variables of a section are no premises of the negation
            expect("w\t" + found, run("--sample", "0", mutants=one("K", "w", ":= 1", ":= 2", aim), claims=f"source deep\nclaim {aim[:3].title()} {aim[:3]}\n"))
        open(work + "/deep/Slow.lean", "w").write("import K\ntheorem slow : k = 1 := by unfold k; first | decide | (sleep 200000; decide)\n")
        os.makedirs(work + "/deep/Top")
        open(work + "/deep/Top/W.lean", "w").write("import Slow\ntheorem pos : 0 < k := by unfold k; decide\n")
        for m in "Slow", "Top/W":
            os.makedirs(work + "/out/Top", exist_ok=True)
            note.output(["lean", "-R", "deep", "-o", f"out/{m}.olean", f"deep/{m}.lean"], cwd=work, env=env)
        row = one("K", "w", ":= 1", ":= 2", "pos by exact fun _ => absurd slow (by unfold k; decide)")
        expect("w\tlimit", run("--sample", "0", "--time", "0", mutants=row, claims="source deep\nclaim Slow slow\nwitness Top.W pos\n"))
        expect("is not of this source", run("--sample", "0", mutants=one("Spec", "w", "n < 10", "n < 9"),
                                            witness=witness.replace("10 ^ 12", "10 ^ 11")))
        expect("counts K from 1", run("--share", "0/2"))
        expect("on all shares", run("--share", "1/2", "--record", "r"))
        for end in "timeout 1 sleep 9", "kill -SEGV $$", "kill -XCPU $$", "(echo out of memory; false)":
            expect("w\tlimit", run("--sample", "0", "--vectors", seven + " || " + end, mutants=spare))
        open(work + "/deep/Cut.lean", "w").write("theorem cut : (1 : Nat) = 1 :=\n  rfl\n")
        note.output(["lean", "-R", "deep", "-o", "out/Cut.olean", "deep/Cut.lean"], cwd=work, env=env)
        row = one("Cut", "w", "= 1 :=", "= 1 ∧ :=", "ill-formed")  # the parser refuses it, which is no vector
        expect("w\till-formed", run("--sample", "0", mutants=row, claims="source deep\nclaim Cut cut\nvectors Cut\n"))
        expect("no source of Cut", run("--sample", "0", mutants=step, claims="claim Proof claim\nclaim Cut cut\n"))
        expect("--only none names nothing", run("--sample", "0", "--only", "Spec", "--only", "none", mutants=step))
        open(work + "/mutants-x.txt", "w").write(step)
        expect("PASS mutate: 1 of", run("--sample", "0", "--lists", "x", survivors=one("Spec", "x", "why")))
        for folder in ("far/A/B", "out/A/B", "near"):  # a record names the imported files of another folder, not the folder
            os.makedirs(f"{work}/{folder}")
        texts = {"far/A/B/Used": "def used := 1", "far/A/B/Unused": "", "near/Top": "import A.B.Used\ntheorem top : used = 1 := rfl"}
        for file, text in texts.items():
            open(f"{work}/{file}.lean", "w").write(text + "\n")
            root, module = file.split("/", 1)
            note.output(["lean", "-R", root, "-o", f"out/{module}.olean", file + ".lean"], cwd=work, env=env)
        open(work + "/near/claims.txt", "w").write("source ../far\nclaim Top top\n")
        subprocess.run([sys.executable, note.HERE + "/check.py", "mutate", "--record", "r"], cwd=work + "/near", env=env, capture_output=True, check=False)
        expect(" ../far/A/B/Used.lean Top.lean claims.txt\n", open(work + "/near/r").read())
        sample = run("--sample", "8", mutants="")
        expect("mutate: 8 of", sample)
        parts = "part p out\nclaim Proof claim\npart q out\nclaim Witness even\nmodules Spec\n"
        expect("no source of Nowhere", run("--sample", "0", mutants=step + one("Nowhere", "x", "a", "b"), claims=parts, part="p"))
        expect("no such change", run("--sample", "0", mutants=step, survivors=one("p:Spec", "x", "why"), claims=parts, part="p"))
        expect("PASS", run("--sample", "0", mutants=step, survivors=one("q:Spec", "x", "why"), claims=parts, part="p"))
        expect("in Spec lies under no claim", run("--own", "--only", "none", claims=parts))
        expect("under no claim of their part", run("--own", "--sample", "0", claims=parts))
        verdict = "FAIL" if wrong else "PASS"
        print(*wrong, f"{verdict} mutate --selftest: {len(rows)} written changes, {len(wrong)} wrong", sep="\n")
        return bool(wrong)
