"""check.py compare [--controls]

For each line "claim MODULE =CHALLENGE" whose statements are theorems without proof, exports both modules and has
Comparator judge them: the same statements, the three axioms, and a replay in the kernel of Lean 4.35.0. LEAN435 is
that release, with Comparator in its Lake. As it reads only the two exports and runs none of the note's code, its
sandbox is not used. --controls runs the pairs of controls.py, on which lock needs to give the same verdicts."""
import json, os, re, subprocess, tempfile
import controls, kernels, note, planted


def primitives():
    """The constants that Comparator expects in both exports."""
    text = open(kernels.RELEASE + "/src/lean/lake/Lake/CLI/Check.lean", encoding="utf-8").read()
    text = text[text.index("def primitiveTargets"):text.index("def verifyMatch")]
    return kernels.AXIOMS + re.findall(r"^(?! *-- ).*?``([\w.]+)", text.replace(", ", "\n"), re.M)


def refused(program, part, challenge, solution, names, work):
    try:
        for m in challenge, solution:
            kernels.export(program, part, {"load": [m], "claim": primitives() + names}, f"{work}/{m}", {}, [])
    except SystemExit as stopped:
        return f"{solution}: not exported: {stopped}"
    json.dump(dict(challenge_module=challenge, solution_module=solution, theorem_names=names,
                   permitted_axioms=kernels.AXIOMS), open(work + "/comparator.json", "w"))
    command = [kernels.RELEASE + "/bin/lake", "comparator", "--inadvisably-no-sandbox",
               f"--challenge-from-export={challenge}.ndjson", f"--solution-from-export={solution}.ndjson"]
    r = subprocess.run(command, cwd=work, env=dict(os.environ, **note.STACK),
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if r.returncode or "Your solution is okay!" not in r.stdout:
        return f"{solution}: refused: {r.stdout[-600:]}"


def pairs_judged(program, work):
    pairs = [p for p in controls.STATED if "sorry" in p[1] and "import" not in p[1]]
    false = "theorem t : 1 = 2 := sorry"
    pairs += [("sorry", false, false), ("an axiom", false, "axiom x : 1 = 2\ntheorem t : 1 = 2 := x")]
    faults = []
    for expected, challenge, solution in pairs:
        planted.compile_all(work, {"Challenge": challenge, "A": solution})
        if bool(refused(program, note.Part("", [work], []), "Challenge", "A", ["t"], work)) != bool(expected):
            faults.append(f"wrong verdict on:\n{challenge}\n{solution}")
    return faults, f"{len(pairs)} planted pairs"


def compare(args, program, work):
    faults, count = [], 0
    for part, facts in note.scan_all(note.parts(args.claims, args.part)):
        faults += facts.faults
        for _, solution, name in part.claims:
            stated = [n for n, c in facts.stated.items() if name[0] == "=" and note.under(c.place.module, [name[1:]])]
            if names := sorted(n for n in stated if n not in facts.claims or facts.claims[n].theorem == n):
                faults += filter(None, [refused(program, part, name[1:], solution, names, work)])
                count += len(names)
    if not count:
        faults.append("no challenge states a theorem")
    return faults, f"{count} theorems"


def main(args, more):
    if not os.path.exists(kernels.RELEASE + "/bin/lake"):
        print("SKIP compare: LEAN435 is not an unpacked Lean 4.35.0")
        return 77
    program = kernels.exporter(False)
    with tempfile.TemporaryDirectory() as work:
        faults, summary = pairs_judged(program, work)
        if not faults and more != ["--controls"]:
            faults, summary = compare(args, program, work)
    print(*faults, f"{'FAIL' if faults else 'PASS'} compare: {summary}", sep="\n")
    return bool(faults)
