"""check.py replay [--passed DIR] [--controls]

Has Lean's own kernel recheck every declaration of the loaded modules, as leanchecker does, several modules per
process. The libraries are not rechecked. Each run begins with theorems that were added without a check, which have
to be refused if they are false or name what their module does not import. --passed is as for kernels."""
import argparse, concurrent.futures, contextlib, os, subprocess, tempfile
import kernels, note, planted


def refused(program, part, group):
    env = dict(os.environ, LEAN_PATH=part.path(), LEAN_SYSROOT=note.sysroot(), **note.STACK)
    r = subprocess.run([program], input=f"load {' '.join(group)}\n", env=env, capture_output=True, text=True)
    if r.returncode == 3 and len(group) > 1:
        raise note.Clash()
    if r.returncode:
        return f"{part.key(group[0])} ({len(group)} modules): exit {r.returncode}: {r.stderr[-600:]}"


def replayed(program, part, group, faults, marks):
    def work(group):
        with kernels.HEAVY if kernels.heavy(part, group) else contextlib.nullcontext():
            why = refused(program, part, group)
        if why:
            faults.append(why)
            return
        for m in group:
            open(marks[m], "w").close()
    kernels.halving(work, group)


def controls(program, work):
    value = lambda n: f"import Lean\ndef p : Prop := 3 ^ 40 % 1000 = {n}\n{planted.UNCHECKED % (planted.REFL % n)}"
    cases = [({"A": value(801), "B": "import A"}, True), ({"A": value(802), "B": "import A"}, False), (planted.OPEN, False)]
    wrong = []
    for i, (files, sound) in enumerate(cases):
        folder, faults = f"{work}/planted{i}", []
        planted.compile_all(folder, files)
        replayed(program, note.Part("", [folder], []), ["A", "B"], faults, {"A": os.devnull, "B": os.devnull})
        if bool(faults) == sound:
            wrong.append(f"wrong verdict on:\n{files['A']}")
    return wrong, f"{len(cases)} planted cases"


def replay(args, more, work):
    parser = argparse.ArgumentParser(usage=__doc__)
    parser.add_argument("--passed", default=work + "/passed")
    parser.add_argument("--controls", action="store_true")
    ours = parser.parse_args(more)
    program = note.compiled("replay", {"Replay": open(note.HERE + "/Replay.lean", encoding="utf-8").read()})
    faults, summary = controls(program, work)
    if faults or ours.controls:
        return faults, summary
    os.makedirs(ours.passed, exist_ok=True)
    seen = set()
    with concurrent.futures.ThreadPoolExecutor(note.JOBS) as pool:
        jobs = []
        for part in note.parts(args.claims, args.part):
            tops = [top for _, top, _ in part.claims] + part.modules
            marks = {m: f"{ours.passed}/{key}" for m, key in note.inputs(part, tops, note.file_hash(program)).items()}
            todo = {m for m, mark in marks.items() if mark not in seen and not os.path.exists(mark)}
            seen.update(marks.values())  # parts can share a module
            groups = kernels.batches(part, tops, todo, kernels.SLICE, 12)
            jobs += [pool.submit(replayed, program, part, g, faults, marks) for g in groups]
        for job in jobs:
            job.result()
    if not seen:
        faults.append("no module of ours")
    return faults, f"{len(seen)} modules"


def main(args, more):
    with tempfile.TemporaryDirectory() as work:
        faults, summary = replay(args, more, work)
    print(*faults, f"{'FAIL' if faults else 'PASS'} replay: {summary}", sep="\n")
    return bool(faults)
