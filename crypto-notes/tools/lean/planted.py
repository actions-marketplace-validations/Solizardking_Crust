"""Planted faults for kernels.py and replay.py."""
import concurrent.futures, json, os, subprocess
import kernels, note
from kernels import BOTH

UNCHECKED = """open Lean Elab Command in set_option debug.skipKernelTC true in
run_cmd liftCoreM <| addDecl <| .thmDecl { name := `c, levelParams := [], type := mkConst `p, value := %s }"""
REFL = "mkApp2 (mkConst ``Eq.refl [1]) (mkConst ``Nat) (mkRawNatLit %d)"
LONG = 10 ** 2000 + 3 ** 40


def swap(rows):
    a, c = [json.loads(r) for r in rows if r.startswith('{"thm"')][-2:]
    c["thm"]["value"] = a["thm"]["value"]
    return rows[:-1] + [json.dumps(c, separators=(",", ":"))]


PLANTS = [  # what, the proposition p, its proof c, a change to the lines of the export, who has to refuse
    ("sound", "3 ^ 40 % 1000 = 801", UNCHECKED % (REFL % 801), None, []),
    ("sound, long numeral", f"10 ^ 2000 + 3 ^ 40 = {LONG}", UNCHECKED % (REFL % LONG), None, []),
    ("wrong value", "3 ^ 40 % 1000 = 802", UNCHECKED % (REFL % 802), None, BOTH),
    ("wrong long numeral", f"10 ^ 2000 + 3 ^ 40 = {LONG + 1}", UNCHECKED % (REFL % (LONG + 1)), None, BOTH),
    ("unchecked proof of False", "False", UNCHECKED % "mkConst ``True.intro", None, BOTH),
    ("proof of another theorem", "2 = 2", "theorem c : p := rfl", swap, BOTH),
    ("axiom", "False", "axiom x : False  theorem c : p := x", None, BOTH + ["axioms"]),
    ("axiom with a dot in its name", "False", "axiom «Quot.sound» : p  theorem c : p := «Quot.sound»",
     None, ["con-leche", "axioms"]),
    ("sorry", "False", "theorem c : p := sorry", None, BOTH + ["axioms"]),
    ("native_decide", "3 = 3", "theorem c : p := by unfold p; native_decide", None, BOTH + ["axioms"]),
    ("theorem left out", "2 = 2", "theorem c : p := rfl", lambda rows: rows[:-1], ["names"]),
    ("no theorem", "2 = 2", "def c : Prop := p", None, ["names"]),
]


def compile_all(folder, files):
    os.makedirs(folder, exist_ok=True)
    for module, text in files.items():
        open(f"{folder}/{module}.lean", "w", encoding="utf-8").write(text + "\n")
        note.output(["lean", "-R", folder, "-o", f"{folder}/{module}.olean", f"{folder}/{module}.lean"],
                    env=dict(os.environ, LEAN_PATH=folder), stderr=subprocess.DEVNULL)


def planted_export(program, work, i):
    what, proposition, proof, change, refusing = PLANTS[i]
    folder = f"{work}/planted{i}"
    compile_all(folder, {"Planted": f"import Lean\ndef p : Prop := {proposition}\ntheorem a : 1 = 1 := rfl\n{proof}"})
    file = folder + "/Planted"
    request = {"load": ["Planted"], "claim": ["p", "a", "c"]}
    kernels.export(program, note.Part("", [folder], []), request, file, {"c": ["c"]}, BOTH)
    if change:
        rows = change(open(file + ".ndjson").read().split("\n")[:-1])
        open(file + ".ndjson", "w").write("\n".join(rows) + "\n")
    faults, _ = kernels.judge(file)
    if set(faults) != set(refusing):
        return f"planted, {what}: refused by {faults}"


def forged(name, type, value):
    return UNCHECKED.replace("`c", "`" + name).replace("mkConst `p", type) % value


P, D = "import Lean\ndef p : Prop := 2 = 2\n", "mkApp3 (mkConst ``Eq [1]) (mkConst ``Nat) (mkConst `d) (mkNatLit 1)"
USES = "import A\ntheorem t : p ∧ p := ⟨a, a⟩"
# A theorem about a constant d that its module does not import, and to which B and C give two values.
OPEN = {"A": "import Lean\n" + forged("a", D, "mkApp2 (mkConst ``Eq.refl [1]) (mkConst ``Nat) (mkConst `d)"),
        "B": "import A\ndef d := 1", "C": "import A\ndef d := 2", "T": "import C\ntheorem t : False := absurd a (by decide)"}
NOTES = [  # what, the modules, basis.txt, whether they pass; the claim is t in the last module
    ("sound", {"A": P + "theorem a : p := rfl", "B": USES}, "", True),
    ("sound, whole and only", {"A": P + "theorem a : p := rfl", "B": USES}, "whole a -- x\nonly nanoda t -- x", True),
    ("sound, one operation on numbers", {"A": "theorem t : Nat.land 12 10 = 8 := by decide"}, "", True),
    ("an earlier theorem fails", {"A": P + forged("a", "mkConst `p", "mkConst ``True.intro"), "B": USES}, "", False),
    ("a theorem of another statement", {"A": P + "theorem a : 1 = 1 := rfl",
                                        "B": "import A\n" + forged("t", "mkConst `p", "mkConst `a")}, "", False),
    ("an earlier theorem fails, in nanoda alone", {"A": P + forged("a", "mkConst `p", "mkConst ``True.intro"), "B": USES}, "only nanoda * -- x", False),
    ("another statement, in nanoda alone", {"A": P + "theorem a : 1 = 1 := rfl",
                                            "B": "import A\n" + forged("t", "mkConst `p", "mkConst `a")}, "only nanoda * -- x", False),
    ("an axiom with the name of a hypothesis", {"A": P + "theorem a : p := rfl\naxiom assumed_0 : False",
                                                "B": "import A\ntheorem t : p ∧ False := ⟨a, assumed_0⟩"}, "only nanoda * -- x", False),
    ("a circle", {"A": P + forged("t", "mkConst `p", "mkConst `u") + "\n" + forged("u", "mkConst `p", "mkConst `t")}, "", False),
    ("a circle through two modules", {"A": P + forged("a", "mkConst `p", "mkConst `t"),
                                      "B": "import A\ntheorem t : p := a"}, "", False),
    ("a constant that is not imported", OPEN, "", False),
    ("another propext", {"A": "prelude\ninductive F : Prop\naxiom propext : F\ntheorem t : F := propext"},
     "only nanoda t -- x", False),
    ("a line break in a name", {"A": "theorem t : True := trivial\ntheorem «x\ny» : True := trivial"}, "", False),
    ("only names nothing", {"A": "theorem t : True := trivial"}, "only nanoda u -- x", False),
    ("held names nothing", {"A": "theorem t : True := trivial"}, "held u* -- x", False),
    ("a held theorem fails", {"A": P + forged("a", "mkConst `p", "mkConst ``True.intro") + "\ntheorem t : p := a"},
     "held a -- x\nonly con-leche * -- x", False),
    ("whole names nothing", {"A": "theorem t : True := trivial"}, "whole u* -- x", False),
]


def trial(program, folder, modules, mode, size, library=()):
    """Whether the claim t in the last module passes."""
    part = note.Part("", [folder], [])
    part.claims, part.modules = [("claim", modules[-1], "t")], [m for m in modules if m not in library]
    part.words["library"] = list(library)
    passed = f"{folder}/passed-{mode}-{size}"
    run = kernels.Run(program, folder + "/out", passed, folder + "/basis.txt", size=size, quiet=True)
    try:
        return not kernels.examine(run, [part], mode, [], True)[0]
    except SystemExit:
        return False


def planted_note(program, work, i):
    what, files, basis, sound = NOTES[i]
    folder = f"{work}/note{i}"
    compile_all(folder, files)
    open(folder + "/basis.txt", "w").write(basis)
    for mode, size in (None, 0), ("slices", 0), ("slices", kernels.SLICE):
        if trial(program, folder, list(files), mode, size) != sound:
            return f"planted, {what}: wrong verdict with {mode or 'the claims'}, slices of {size} bytes"


def planted_library(program, work):
    """What has passed does not pass again once a library under it has changed."""
    for proof, sound in ("rfl", True), ("sorry", False):
        folder = f"{work}/library"
        compile_all(folder, {"L": f"theorem l : 2 = 2 := {proof}", "A": "import L\ntheorem t : 2 = 2 := l"})
        for mode in None, "slices":
            if trial(program, folder, ["L", "A"], mode, 0, ["L"]) != sound:
                return f"planted, a library with {proof}: wrong verdict with {mode or 'the claims'}"


def wrong(program, work, notes):
    """Returns the wrong verdicts and the number of cases."""
    with concurrent.futures.ThreadPoolExecutor(note.JOBS) as pool:
        cases = [pool.submit(planted_export, program, work, i) for i in range(len(PLANTS))]
        if notes:
            cases += [pool.submit(planted_note, program, work, i) for i in range(len(NOTES))]
            cases.append(pool.submit(planted_library, program, work))
        return list(filter(None, (c.result() for c in cases))), len(cases)
