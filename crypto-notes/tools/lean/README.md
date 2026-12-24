# Checks on Lean proofs

These programs name what a note's theorems rest on, fix what they state, replay them in other kernels and test whether a change to a definition would be noticed. All notes run the same programs, each under its own Lean version, and keep only their own lists.

Lean's `#print axioms`, leanchecker and Comparator answer for axioms, replay and statements. These programs add what those do not report: opaque constants, compiled code that replaces a definition, fuel in place of termination, empty types and hashes that can be stored. They also run over tens of thousands of modules that cannot all be loaded together. The established tools check them in turn: two other kernels, con-leche and nanoda, refuse further axioms without help, and on planted pairs of statement and theorem Comparator has to agree with the check `lock`.

## The checks

A note names its results, the *claims*, in claims.txt, along with *witnesses*, the evidence that the statements have content. In basis.txt it classes what the checks find under the claims and lists the exceptions that it accepts, each with a reason. A module is *ours* unless it belongs to Lean or to a library. claims.txt also names the `spec` modules, which hold statements and definitions, and the *parts*, sets of modules with folders of their own. In Challenge.lean, a note can state its claims apart from their proofs.

```
cd notes/NNNNNN-name/lean && lake build
python3 ../../../tools/lean/check.py audit basis lock replay
LEAN435=/path/to/lean-4.35.0 python3 ../../../tools/lean/check.py kernels
```

The programs need Python 3.11 and the note's Lean, with `leanc`. Since they read only compiled files, the build must pass first.

| Check | Fails if |
|---|---|
| `audit` | a declaration in a loaded module of ours uses `sorry`; a safe one rests on an axiom other than `propext`, `Classical.choice` and `Quot.sound` (`native_decide` and `bv_decide` add one); or a claim reaches, or a `spec` module declares, an opaque, partial, unsafe or replaced constant. basis.txt can list exceptions, but not for `sorry` |
| `basis` | a statement reaches a recursion or loop on a number that basis.txt does not class |
| `built` | a statement names an inductive type of ours that no constructor, definition, existence theorem or closed term builds, in any part of the run; a type that lacks only another such type under its definition is not named |
| `spec` | a claim or a definition under it lies outside the `spec` modules, or these have imports, syntax, instances, aliases or unusual attributes, classical searches, unused predicates or unproved closed propositions that basis.txt does not list |
| `used` | a declaration lies under no claim or witness |
| `lock` | a statement, or a definition of ours under it, differs from claims.lock (`--write` writes the file) |
| `replay` | Lean's kernel refuses a loaded module |
| `kernels` | con-leche or nanoda refuses a claim with all that it rests on |
| `compare` | Comparator finds a theorem that is not the one stated in Challenge.lean |
| `mutate` | a changed definition or statement goes unnoticed and survivors.txt does not explain it |
| `controls` | one of the first six checks accepts a planted fault or refuses a sound case |

The first six also fail if a claim has no theorem, if it is not what Challenge.lean states, or if a module names a constant that it does not import. `show NAME` lists the definitions under a statement, with files and lines.

`replay`, `kernels` and `compare` begin each run with their own planted faults. `selftest.sh` runs the planted faults under Lean 4.33.1 and 4.34.1, those of `kernels` and `compare` if `LEAN435` is set.

## claims.txt

```
claim   MODULE NAME…     results, found at or under MODULE
witness MODULE NAME…     evidence that the statements have content: witnesses, pins, broken variants
modules PATH…            files (without .lean) and folders whose declarations are audited too
proofs  PREFIX…          for audit: modules in which no definition under a claim may lie
imports PREFIX…          for audit: the library modules that may be imported under a claim (default: any)
spec    PREFIX…          for spec: the modules in which statements and definitions lie
library PREFIX…          modules that are not ours, besides Lean's own and those in .lake/packages
source  FOLDER…          more places where sources lie
vectors MODULE…          for mutate: modules that evaluate test vectors
skip    PREFIX…          for mutate: generated modules
seal    NAME…            for mutate: definitions that Lean does not unfold in a second try after a limit
options ARGUMENT…        for mutate: options of lean, where Lake did not build the module
heavy   PATTERN…         for replay, kernels and mutate: modules that need much memory
part    NAME BUILT SOURCE…   what follows has compiled files in BUILT and sources in SOURCE
```

A NAME is a theorem, or a proposition that some theorem has as its type. A witness can also be a definition; one that is a proposition of a `spec` module is placed like a claim. `*` denotes every public theorem in MODULE.

`=Challenge` denotes everything that the module Challenge and the modules under its name state. They state propositions, or theorems proved by `sorry`, each of which has to have the hash of the theorem of that name under MODULE. Challenge may not import a `proofs` module, unless it is a `spec` module as well.

Parts serve notes that are built without Lake or in several configurations, and `--part NAME` checks some of them. After `part A,B,C` each line holds for the three parts, with `%` for the name, and `$VARIABLE` can appear in the paths of that line. Lines before the first part hold for all parts, except `claim`, `witness`, `modules` and `source`.

## basis.txt

Each line has the form `KIND NAME… -- REASON`. Inside a name, `*` matches any text. For `unused` and `entry`, `MODULE:NAME` is a name in these modules only. A line that nothing reaches is a fault, unless its kind is `barred`.

| Kind | Meaning |
|---|---|
| `opaque` | an opaque, partial or unsafe constant, of whose value the theorems say nothing |
| `replaced` | compiled code differs from the definition (`implemented_by`, `extern`, `init`, a written `_unsafe_rec`); the kernel reads the definition |
| `count` | the number is a length, an index or a number of rounds that the statement names |
| `ends` | a well-founded recursion, with the proof that it ends |
| `shown` | a bound on steps; the reason begins with the theorem that it suffices and a colon, and that theorem is locked too |
| `fuel`, `axiom` | taken on trust; the check prints how many claims rest on it |
| `barred` | a definition of ours that no statement may reach |
| `unbuilt`, `unused` | for `built` and `used` |
| `import`, `syntax`, `instance`, `entry`, `search`, `unreached`, `assumed` | for `spec`; `entry` names an extension of Lean in which a module has recorded something |
| `only` | `only con-leche NAME`: one kernel checks this claim or module |
| `whole` | for `kernels --slices`: a theorem that is exported with its proof wherever it is used |
| `held` | for `kernels --slices`: a theorem that a computation in its module holds as a term; con-leche gets it with its proof and all under it |

## Other kernels

The release of Lean 4.35.0 ships con-leche, nanoda and the source of an exporter, lean4export, which is compiled with the note's Lean. [kernels.py](kernels.py) first edits a few lines of that source: the names and brackets of bound variables are dropped, and with `--split-numerals` long numerals are written as sums and products of shorter ones. The release is at https://github.com/leanprover/lean4/releases/download/v4.35.0/, and `LEAN435` names the unpacked folder.

| File | SHA-256 |
|---|---|
| lean-4.35.0-linux.tar.zst | `7289597a44543246c9227b8cae501767e095ce17f6d448b95fc4a8dc97268f6d` |
| lean-4.35.0-linux_aarch64.tar.zst | `c8f0f8a3920e839718b1343e6781fd80a3e9b1024fbcd7078eb30f54e806b028` |

An export contains the claims with everything they depend on, Mathlib and Lean's library included, and `--all` exports every declaration in the loaded modules. `--slices` does the same in small pieces that spread over cores: each theorem is checked under the theorems that its proof names, as hypotheses (for nanoda, as axioms under new names), and the program checks that each of these comes earlier and is itself checked in its turn. `--passed FOLDER` lets a long run go on where it stopped, and after a change it spares the kernels each export that comes out as before. The head of kernels.py lists all options.

`compare` gives two such exports, of Challenge and of the module that proves it, to Comparator (`lake comparator` in the same release).

## Changed definitions

`mutate` makes one small change at a time to a definition under a claim or to a statement, compiles what depends on it and reports what notices: a test vector, a witness, or another proof. A broken proof, a witness's included, shows only that it used the old text. That is why the report marks where Lean has evaluated a statement to false or computed a different value, and `--strict` asks for an explanation of every other case. Hand-written changes come from mutants.txt, and changes that go unnoticed are explained in survivors.txt. The verdicts, the formats of the two files and the options are described at the head of mutate.py.

The old proof of a theorem can hit a limit, usually while Lean unfolds both sides of a mismatch. In that case it is retried with the definitions named by `seal` made irreducible, as far as the unchanged proof allows. An inductive type named by `seal` stands for the definitions in the statement whose type names it. Libraries precompiled by Lake keep their native code.

## Large notes

Modules are loaded in groups; no group holds two modules that declare the same name. A module that several parts share is audited, replayed and exported once. Environment variables set the size of a run:

| Variable | Meaning |
|---|---|
| `JOBS` | processes at a time (default: the number of processors) |
| `SIZE` | modules of ours in a group (4000) |
| `HEAVY` | heavy modules at a time (2) |
| `THREADS`, `NANODA` | threads of con-leche (at most 4) and of nanoda (1) |
| `LIMIT` | seconds after which a run of con-leche or nanoda counts as a refusal (no limit) |
| `SLICE`, `WIDER` | bytes of compiled modules in a slice (20e6), and a factor for con-leche's slices (1); notes on Mathlib want 100e6, since each slice checks the library's definitions again |
| `SCANS` | a folder that keeps what was read, under a hash of the compiled files, for later checks and runs; a file is hashed again when its inode, size or times change |

Several machines can share one run, each handling some parts with `--part` and `--pooled`, after which a final run over all parts reads the joined `SCANS` folders and gives the verdict.

## What the checks do not show

- The hash of `lock` covers types and values, without names of bound variables and without proofs by named lemmas. For a library constant it covers only the name, unless one of our definitions lies under it, so the library has to be pinned by other means.
- `basis` recognises the recursors of `Nat` and of types built like it, well-founded recursion, ranges, loops and iterators of Lean's library, folds and searches over lists of a given length, recursion that takes a natural number apart, and families indexed by a number. A counter of some other type, or one that counts up or lies in a field, turns up only when one reads what `show` lists, and once found it can be listed like the others.
- The classes in basis.txt are judgements, and `shown` is the one class with a theorem.
- `built` and the search for classical choice are approximations. `built` ignores the parameters and indices of a type, takes values of common library types as given, and counts what a definition or proof builds from arguments that can be given.
- `spec` reads what a module records. Local attributes and `open` leave no record; their effect is visible only in the elaborated statement.
- The exporter, with the edits of kernels.py and our [Export.lean](Export.lean), is trusted to write what the compiled files say.
- A declaration that was added without the kernel's check is found by `replay` and `kernels` but missed by `audit`.
- `replay`, like leanchecker, trusts the compiled files to be well formed; against a proof made to deceive, Lean's manual points to an export, which `kernels` and `compare` check.
- `mutate` generates changes from the text, not from Lean's syntax. It recognises brackets, bars, binders, `if`, `let`, `match` and `do`. Beside other notation, the change that drops one side of ∧, ∨, → or ↔ may be cut in the wrong place, and it does not distinguish an arrow between types from an implication. Such a change is ill-formed and tests nothing; the correct one can be written in mutants.txt.
- Some stored runs of `mutate` were made with an earlier version, which cut clauses differently. A new run generates slightly different changes, so its counts can differ from those on the pages.
