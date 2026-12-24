#!/usr/bin/env python3
"""check.py [-C FOLDER] [--claims FILE] [--part NAME]… [--pooled] CHECK…   in a note's Lean folder, after a build

  audit      axioms, sorry, and opaque, partial, unsafe or replaced constants, against basis.txt
  basis      recursion on a number under the statements (--proofs: and under the proofs), against basis.txt
  built      inductive types under the statements that nothing builds, against basis.txt
  spec       imports, syntax, instances, attributes, searches, unused predicates and unproved propositions where the statements are defined
  used       declarations that no claim or witness uses
  lock       a hash of each statement with the definitions under it, against claims.lock (--write: writes it)
  show NAME  the definitions under a statement, with file and lines
  compare    Comparator judges Solution against a Challenge of theorems without proof (compare.py)
  replay     Lean's kernel checks all loaded modules again (replay.py)
  kernels    con-leche and nanoda check the claims from nothing (kernels.py)
  mutate     changes definitions and statements, and says what notices (mutate.py)
  controls   planted faults, which the first six checks have to refuse (controls.py)

Several checks can be named, with at most one of the last five, at the end and before its options.
Each ends with a line PASS or FAIL, or with SKIP and exit code 77 if it needs LEAN435 and that is not set.
README.md describes claims.txt and basis.txt."""
import argparse, collections, os, sys
import note

AUDIT = {"axiom": ["axiom"], "opaque": ["opaque"], "unsafe": ["opaque"], "replaced": ["replaced"]}
BASIS = {"number": ["count", "ends", "shown", "fuel"]}
BUILT = {"unbuilt": ["unbuilt"]}
SPEC = {k: [k] for k in ("import", "syntax", "instance", "entry", "search")} | {"predicate": ["unreached"], "proposition": ["assumed"]}
USED = {"idle": ["unused"]}
BY_MODULE = ("idle", "entry")  # a row can have the form MODULE:NAME
SUSPECT = ("axiom", "fuel")  # allowed if listed, and printed: such a claim is proved, trusting what is named


class Listed:
    """basis.txt: KIND NAME… -- REASON."""

    def __init__(self, file):
        self.rows = [(kind, name, why) for (kind, *names), why in note.lines(file) for name in names]
        known = {k for kinds in (AUDIT | BASIS | BUILT | SPEC | USED).values() for k in kinds} | {"only", "whole", "held", "barred"}
        if bad := [r for r in self.rows if r[0] not in known or not r[2]]:
            sys.exit(f"{file}: no such kind, or no reason: {bad[0][0]} {bad[0][1]}")
        self.exact = {r[:2]: r for r in self.rows}
        self.patterns = [r for r in self.rows if "*" in r[1]]
        self.theorems = {why.split(":")[0] for kind, _, why in self.rows if kind == "shown"}

    def find(self, kinds, name, module=None):
        if name == "sorryAx":
            return None
        both = f"{module}:{name}" if module else name
        exact = (self.exact[kind, n] for kind in kinds for n in (name, both) if (kind, n) in self.exact)
        fits = lambda pattern: note.matches(pattern, both if ":" in pattern else name)
        return next(exact, None) or next((r for r in self.patterns if r[0] in kinds and fits(r[1])), None)


def judge(table, found, listed, whole, free=None):
    """found: {(place, mark): users}. Marks in the place free need no row."""
    faults, used, counts, trusting = [], set(), collections.Counter(), set()
    merged = {}  # one line for a constant, whatever the ways to it
    for (place, mark), users in sorted(found.items()):
        key = place, mark.kind, mark.name, mark.kind in BY_MODULE and mark.via
        merged.setdefault(key, (place, mark, set()))[2].update(users)
    for place, mark, users in merged.values():
        if mark.kind in table:
            row = listed.find(table[mark.kind], mark.name, mark.via if mark.kind in BY_MODULE else None)
            who = f"under {len(users)}, such as {' '.join(sorted(users)[:3])}"
            if place == free:
                used.add(row)
                continue
            if row is None:
                faults.append(f"{place}: {mark.kind} {mark.name}, through {mark.via} ({who})")
                continue
            used.add(row)
            counts[f"{place} {row[0]}"] += 1
            if row[0] in SUSPECT and (place == "statement" or row[0] == "axiom"):
                print(f"trusting {row[0]} {mark.name} in the {place} ({who})")
                trusting.update(users if place != "module" else [])
    kinds = {k for ks in table.values() for k in ks}
    faults += [f"basis.txt: nothing reaches {r[1]}" for r in listed.rows if whole and r[0] in kinds and r not in used]
    summary = ", ".join(f"{n} {k}" for k, n in sorted(counts.items())) or "none"
    if trusting:
        summary += f"; {len(trusting)} claims rest on something trusted"
    return faults, used, summary


def marks(scans, places):
    found = collections.defaultdict(set)
    for part, facts in scans:
        for name, claim in facts.claims.items():
            for place in places:
                if claim.kind != "extra" or place == "proof":
                    for mark in getattr(claim, place):
                        found[place, mark].add(part.key(name))
    return found


def misplaced(part, facts, barred):
    """For the claims, and for the witnesses that are propositions of the spec modules."""
    bound = {name for name, c in facts.claims.items()
             if c.kind == "claim" or c.theorem != name and note.under(c.place.module, part.words["spec"])}
    found = facts.reaching(lambda key, d: barred(d.place.module))
    return [f"{name} is stated with {module}" for name, (module, _) in found if name in bound]


def audit(scans, listed, args):
    found, faults = marks(scans, ["statement", "proof"]), []
    for part, facts in scans:
        for module, under in facts.loaded.items():
            for mark in under:
                if mark.kind == "axiom":
                    found["module", mark].add(module)
        for mark in facts.spec:
            found["module", mark].add(mark.via)
        faults += misplaced(part, facts, lambda module: note.under(module, part.words["proofs"]))
        ours = note.imports(part, [top for _, top, _ in part.claims]) if part.words["imports"] else {}
        faults += [f"{m} imports {i}" for m, (_, names) in ours.items() for i in names
                   if i not in ours and not note.under(i, part.words["imports"])]
    more, _, counts = judge(AUDIT, found, listed, not args.part)
    tags = collections.Counter(t for _, f in scans for m in f.audited for t in f.declared.get(m, {}).values())
    modules = sum(len(f.audited) for _, f in scans)
    return faults + more, f"{modules} modules, {tags['theorem']} theorems; listed: {counts}"


def basis(scans, listed, args):
    found = marks(scans, ["statement", "proof"])
    # A bound that was found by reading can be listed too.
    read = {name for kind, name, _ in listed.rows if kind in BASIS["number"]} - {m.name for _, m in found if m.kind == "number"}
    for part, facts in scans:
        for name, (module, d) in facts.reaching(lambda key, d: key[1] in read):
            found["statement", note.Mark("number", d, True, module)].add(part.key(name))
    faults, used, counts = judge(BASIS, found, listed, not args.part, None if args.proofs else "proof")
    for kind, name, why in used - {None}:
        theorem = why.split(":")[0]
        about = {f.definitions[d].place.owner for _, f in scans if theorem in f.claims for d in f.closure(f.claims[theorem])}
        if kind == "shown" and (about or not args.part) and not any(note.matches(name, m) for m in about):
            faults.append(f"basis.txt: no theorem {theorem} about {name}")
    for name in (name for kind, name, _ in listed.rows if kind == "barred"):
        faults += [f"{part.key(claim)} is stated with {d}, which is barred"
                   for part, facts in scans for claim, (_, d) in facts.reaching(lambda key, d: note.matches(name, key[1]))]
        if not args.part and not any(note.matches(name, n) for _, f in scans for names in f.declared.values() for n in names):
            faults.append(f"basis.txt: barred {name} names nothing")
    return faults, f"listed: {counts}"


def built(scans, listed, args):
    found, count, makers, made, size = collections.defaultdict(set), 0, set(), set(), -1
    keys = {part: note.inputs(part, facts.loaded) for part, facts in scans}  # parts share a type if they share its module
    for part, facts in scans:
        same = lambda types: frozenset((keys[part].get(m, m), t) for m, t in types)
        makers.update((same(out), same(needed)) for out, needed in facts.makers)
    while size != len(made):
        size = len(made)
        made.update(*(out for out, needed in makers if needed <= made))
    wants = collections.defaultdict(set)  # what nothing builds -> for each maker, the names of what it lacks
    for out, needed in makers:
        for t in out - made:
            wants[t].add(frozenset(name for _, name in needed - made))
    for part, facts in scans:
        count += len(facts.types)
        lacking = {t: key for t, key in facts.types.items() if (keys[part][key[0]], t) not in made}
        left, below = collections.defaultdict(set), {}
        for t, key in lacking.items():
            left[key].add(t)
        for key, d in facts.definitions.items():  # the types under a definition that nothing builds
            below[key] = frozenset().union(*(below[u] for u in d.uses), *(left.get(u, ()) for u in d.uses))
        waiting = lambda t, key: any(names <= below[key] for names in wants[keys[part][key[0]], t])
        unbuilt = {key: t for t, key in sorted(lacking.items()) if not waiting(t, key) or listed.find(BUILT["unbuilt"], t)}
        for name, key in facts.reaching(lambda key, d: key in unbuilt):
            found["statement", note.Mark("unbuilt", unbuilt[key], True, key[0])].add(part.key(name))
    faults, _, counts = judge(BUILT, found, listed, not args.part)
    return faults, f"{count} types; listed: {counts}"


def spec(scans, listed, args):
    found, faults, modules = marks(scans, ["statement"]), [], set()
    for part, facts in scans:
        reached = facts.closure(*(c for c in facts.claims.values() if c.kind != "extra"))
        settled = {"predicate": {facts.definitions[d].place[1::-1] for d in reached}, "proposition": facts.proved}
        for mark in facts.spec:
            if (mark.via, mark.name) not in settled.get(mark.kind, ()):
                found["module", mark].add(mark.via)
        faults += misplaced(part, facts, lambda module: not note.under(module, part.words["spec"] + part.words["library"]))
        faults += [f"{name} is stated in {c.place.module}" for name, c in facts.claims.items()
                   if c.kind == "claim" and name not in facts.stated and not note.under(c.place.module, part.words["spec"])]
        modules |= {m for m in facts.loaded if note.under(m, part.words["spec"])}
    more, _, counts = judge(SPEC, found, listed, not args.part)
    if not modules:
        faults.append("claims.txt names no spec module")
    return faults + more, f"{len(modules)} modules; listed: {counts}"


def used(scans, listed, args):
    found = {("module", note.Mark("idle", n, True, m)): {p.key(m)}
             for p, f in scans for m, names in f.idle.items() for n in names}
    faults, _, counts = judge(USED, found, listed, not args.part)
    return faults, f"listed: {counts}"


def lock(scans, listed, args):
    now = {p.key(n): c.hash for p, f in scans for n, c in f.claims.items()}
    old = {name: h for (h, name), _ in note.lines("claims.lock")}
    mine = tuple(p.key("") for p, _ in scans)
    others = {n: h for n, h in old.items() if args.part and not n.startswith(mine)}
    if args.write and not any(f.faults for _, f in scans):
        open("claims.lock", "w").write("".join(f"{h} {n}\n" for n, h in sorted((now | others).items())))
        old = now
    faults = [f"{n} differs from claims.lock" for n in (set(now) | set(old)) - set(others) if now.get(n) != old.get(n)]
    if not now:
        faults.append("no statements")
    places = {(p.name, d.place) for p, f in scans for d in f.definitions.values() if d.place.first}
    read = {(part, place.module, i) for part, place in places for i in range(place.first, place.last + 1)}
    return faults, f"{len(now)} statements, {len(read)} lines of definitions under them"


def show(scans, pattern):
    found = [(p, f, n) for p, f in scans for n in f.claims if note.matches(pattern, p.key(n))]
    for part, facts, name in found:
        claim = facts.claims[name]
        print(part.key(name), claim.hash)
        places = {claim.place} | {facts.definitions[d].place for d in facts.closure(claim)}
        for p in sorted(places, key=lambda p: p[1:]):
            print(f"  {part.source(p.module) or p.module}:{p.first}-{p.last} {p.owner}")
    return not found


def scanned(args):
    """Runs the checks that share one scan and reports whether any failed."""
    checks = {"audit": audit, "basis": basis, "built": built, "spec": spec, "used": used, "lock": lock}
    showing = args.checks[0] == "show" and len(args.checks) == 2
    if not showing and not set(args.checks) <= set(checks):
        sys.exit(__doc__)
    listed, every = Listed("basis.txt"), note.parts(args.claims) if args.pooled else None
    scans = note.scan_all(note.parts(args.claims, args.part), listed.theorems, every)
    if showing:
        return show(scans, args.checks[1])
    failed = False
    for check in args.checks:
        faults, summary = checks[check](scans, listed, args)
        faults = sorted(set(faults + [f for _, facts in scans for f in facts.faults]))
        print(*faults, f"{'FAIL' if faults else 'PASS'} {check}: {summary}", sep="\n", flush=True)
        failed |= bool(faults)
    return failed


def main():
    parser = argparse.ArgumentParser(usage=__doc__)
    parser.add_argument("-C", default=".")
    parser.add_argument("--claims", default="claims.txt")
    parser.add_argument("--part", action="append", default=[])
    for flag in "--write", "--proofs", "--pooled":
        parser.add_argument(flag, action="store_true")
    parser.add_argument("checks", nargs="+")
    apart = ("replay", "kernels", "compare", "mutate", "controls")  # what follows one of these words belongs to it
    valued = ("-C", "--claims", "--part")
    cut = next((i + 1 for i, a in enumerate(sys.argv) if a in apart and sys.argv[i - 1] not in valued), len(sys.argv))
    args, more = parser.parse_args(sys.argv[1:cut]), sys.argv[cut:]
    if os.environ.get("LEAN435"):
        os.environ["LEAN435"] = os.path.abspath(os.environ["LEAN435"])
    args.start = os.getcwd()
    os.chdir(args.C)
    last = args.checks.pop() if args.checks[-1] in apart else None
    failed = args.checks and scanned(args)
    status = __import__(last).main(args, more) if last else 0
    sys.exit(1 if failed else status)


if __name__ == "__main__":
    main()
