"""audit, basis, built, spec, used and lock must refuse every planted fault for the reason given and pass the sound cases."""
import concurrent.futures, os, subprocess, sys, tempfile
import note

PASS = None
UP = "def up (n : Nat) : Nat := n + 1\n"
FUEL = "def down : Nat → Nat → Nat\n  | 0, x => x\n  | f + 1, x => if x = 0 then 0 else down f (x - 1)\n"
STEP = "def step (x : Nat) : Nat := x / 2\n"
# A theorem that is added without the kernel's check, and names a constant d that does not exist yet.
OPEN = """import Lean
open Lean Elab Command in set_option debug.skipKernelTC true in
run_cmd liftCoreM <| addDecl <| .thmDecl {
  name := `a, levelParams := [],
  type := mkApp3 (mkConst ``Eq [1]) (mkConst ``Nat) (mkConst `d) (mkRawNatLit 1),
  value := mkApp2 (mkConst ``Eq.refl [1]) (mkConst ``Nat) (mkConst `d) }"""
# A module of ours under a module of a library.
UNDER = {"L/Range.lean": FUEL, "L/Std.lean": "import L.Range\ndef g := down 9 3", "claims.txt": "library L.Std\nclaim A t"}
# A type that the part p names and does not build.
APART = {"B.lean": "structure S where\n  a : Nat\n  h : a < 1\ntheorem u (s : S) : s = s := rfl", "claims.txt": "part p .\nclaim B u\npart q .\nclaim A t"}
EMPTY = "structure Z where\n  a : Nat\n  h : a < 0\n"
# check, expected words, source of A.lean, more files
CASES = [
    ("audit", PASS, UP + "theorem t : up 1 = 2 := by decide"),
    ("audit", PASS, "open Classical in theorem t (p : Prop) : p ∨ ¬p := em p"),
    ("audit", PASS, "def f (p : Nat → Bool) (n : Nat) : Option Nat := if p n then some n else f p (n + 1) partial_fixpoint\ntheorem t : f = f := rfl"),
    ("audit", PASS, "module\nprivate theorem u : 1 = 1 := rfl\npublic theorem t : 1 = 1 := u"),
    ("audit", "sorry in _private", "module\nprivate theorem u : 1 = 2 := sorry\npublic theorem t : 1 = 2 := u"),
    ("audit", "statement: opaque", "module\nopaque f : Nat\npublic def g : Nat := f\npublic theorem t : g = g := (rfl)"),
    ("audit", PASS, "theorem «t u» : True := trivial\ndef «a b» := 1\ntheorem t : «a b» = 1 := rfl"),
    ("audit", "sorry in t", "theorem t : 1 = 2 := sorry"),
    ("audit", "sorry in u", "theorem t : True := trivial\ntheorem u : 1 = 2 := sorry"),
    ("audit", "sorry in u", "theorem t : True := trivial\nunsafe def u : Nat := sorry"),
    ("audit", "axiom sorryAx", "theorem t : 1 = 2 := sorry", {"basis.txt": "axiom * -- all"}),
    ("audit", "proof: axiom", "theorem t : 2 ^ 70 % 7 = 2 := by native_decide"),
    ("audit", "proof: axiom", "import Std.Tactic.BVDecide\ntheorem t (x y : BitVec 8) : (x &&& y) + (x ||| y) = x + y := by bv_decide"),
    ("audit", "module: axiom", "theorem t : True := trivial\ntheorem u : 2 ^ 70 % 7 = 2 := by native_decide"),
    ("audit", "module: axiom a", "theorem t : True := trivial\naxiom a : False"),
    ("audit", "proof: axiom a", "axiom a : False\nopaque o : Empty := a.elim\ntheorem t : False := o.elim", {"basis.txt": "opaque o -- x"}),
    ("audit", "axiom propext", "prelude\ninductive F : Prop\naxiom propext : F\ntheorem t : F := propext"),
    ("audit", "axiom hidden", "import Init.B\ntheorem t : False := hidden", {"Init/B.lean": "prelude\nimport Init.Prelude\naxiom hidden : False"}),
    ("audit", "sorry in u (C)", "import B\nimport C\ntheorem t : 1 = 1 := u",
     {"B.lean": "theorem u : 1 = 1 := rfl", "C.lean": "theorem u : 1 = 1 := sorry"}),
    ("audit", "sorry in u (B)", "theorem t : True := trivial", {"B.lean": "theorem u : 1 = 2 := sorry", "claims.txt": "claim A t\nmodules B"}),
    ("audit", "statement: opaque f", "partial def f (n : Nat) : Nat := f (n + 1)\ntheorem t : f 1 = f 1 := rfl"),
    ("audit", "statement: opaque f", "opaque f : Nat\ndef g := f\ntheorem t : g = g := rfl"),
    ("audit", "proof: opaque f", "opaque f : Nat\ntheorem t : True := (fun (_ : f = f) => trivial) rfl"),
    ("audit", PASS, "opaque f : Nat\ntheorem t : f = f := rfl", {"basis.txt": "opaque f -- any number"}),
    ("audit", PASS, "opaque f : {x : Nat // x = 2} := ⟨2, rfl⟩\ntheorem t : f.1 = 2 := f.2"),
    ("audit", "opaque f", "opaque f : {x : Nat // x = x} := ⟨2, rfl⟩\ntheorem t : f = f := rfl"),
    ("audit", "nothing reaches f", "theorem t : True := trivial", {"basis.txt": "opaque f -- gone"}),
    ("audit", "statement: opaque String.hash", 'theorem t : hash "a" = hash "a" := rfl'),
    ("audit", "statement: opaque", "def f : Nat := Id.run do\n  repeat break\n  return 0\ntheorem t : f = f := rfl"),
    ("audit", "replaced one", "def two := 2\n@[implemented_by two] def one := 1\ntheorem t : one = 1 := rfl"),
    ("audit", "replaced f", "unsafe def f._unsafe_rec (n : Nat) : Nat := 0\ndef f (n : Nat) : Nat := n\ntheorem t : f 1 = 1 := rfl"),
    ("audit", PASS, "def f (n : Nat) : Nat := if n = 0 then 0 else f (n / 2)\ndecreasing_by omega\ntheorem t : f = f := rfl"),
    ("audit", "replaced f", '@[extern "x"] def f (n : Nat) := n\ntheorem t : f 1 = 1 := rfl'),
    ("audit", "no theorem t", "theorem u : True := trivial"),
    ("audit", "no theorem t", "def t : Prop := False"),
    ("audit", "no theorem t", "def t : Nat := 1"),
    ("audit", PASS, "def t : Fin 2 := 1", {"claims.txt": "witness A t"}),
    ("audit", PASS, "import B\ntheorem t : x = x := rfl",
     {"B.lean": "def x := 1", "L.lean": "def x := 2", "M.lean": "import L\ntheorem u : x = x := rfl", "claims.txt": "library L\nclaim A t\nclaim M u"}),
    ("audit", "no theorem Nat.add_comm", "theorem t : True := trivial", {"claims.txt": "claim A Nat.add_comm"}),
    ("audit", "no theorem u under A", "theorem t : True := trivial", {"B.lean": "theorem u : True := trivial", "claims.txt": "claim A u\nmodules B"}),
    ("audit", "two statements", "theorem t : True := trivial", {"B.lean": "theorem t : 1 = 1 := rfl", "claims.txt": "claim A t\nclaim B t"}),
    ("audit", "stated with Proof.B", "import Proof.B\ntheorem t : p := trivial",
     {"Proof/B.lean": "def p : Prop := True", "claims.txt": "proofs Proof\nclaim A t"}),
    ("basis", PASS, "def f : Nat → Nat\n  | 0 => 1\n  | n + 1 => n\ntheorem t : f 1 = 0 := rfl"),
    ("basis", PASS, "def f : List Nat → Nat\n  | [] => 0\n  | a :: l => a + f l\ntheorem t : f [1] = 1 := rfl"),
    ("basis", "number down", FUEL + "theorem t : down 9 3 = 0 := rfl"),
    ("basis", "number down", FUEL + "structure S where\n  x : Fin (down 1 1 + 1)\ntheorem t (s : S) : s = s := rfl"),
    ("basis", PASS, FUEL + "theorem t : down 9 3 = 0 := rfl", {"basis.txt": "fuel down -- trusted"}),
    ("basis", PASS, FUEL + "theorem t : down 9 3 = 0 := rfl\ntheorem u : down 3 3 = 0 := rfl", {"basis.txt": "shown down -- u: enough"}),
    ("basis", "no theorem u about", FUEL + "theorem t : down 9 3 = 0 := rfl\ntheorem u : True := trivial", {"basis.txt": "shown down -- u: no"}),
    ("basis", "no theorem u about", FUEL + "theorem t : down 9 3 = 0 := rfl", {"basis.txt": "shown down -- u: no"}),
    ("basis", "number f", "def f : Nat := Id.run do\n  for i in [0:100] do if i > 3 then return i\n  return 0\ntheorem t : f = f := rfl"),
    ("basis", "number f", "def f : Nat := Id.run do\n  for i in 0...100 do if i > 3 then return i\n  return 0\ntheorem t : f = f := rfl"),
    ("basis", "number f", "def f (n : Nat) := (List.range n).foldl (fun a _ => a + 1) 0\ntheorem t : f = f := rfl"),
    ("basis", "number f", "def r (n : Nat) : List Int := (List.range n).map Int.ofNat\ndef f (n : Nat) := (r n).find? (· > 3)\ntheorem t : f = f := rfl"),
    ("basis", "number f", "def f (n : Nat) := Nat.repeat (· + 1) n 0\ntheorem t : f = f := rfl"),
    ("basis", "number f", "def f (n : Nat) : Nat := Nat.rec 0 (fun _ r => r + 2) n\ntheorem t : f = f := rfl"),
    ("basis", "number f", "def f (a x : Nat) : Nat := if a = 0 then x else f (a - 1) (x + 1)\ntermination_by a\ndecreasing_by omega\ntheorem t : f = f := rfl"),
    ("basis", "number f", "mutual\ndef f : Nat → Bool | 0 => true | n + 1 => g n\ndef g : Nat → Bool | 0 => false | n + 1 => f n\nend\ntheorem t : f = f := rfl"),
    ("basis", "number f", "inductive N | z | s (n : N)\ndef f : N → Nat | .z => 0 | .s n => f n + 1\ntheorem t : f = f := rfl"),
    ("basis", "number f", "def f : List Nat → Nat → Option Nat | [], n => some n | _, 0 => none | _ :: l, n + 1 => f l n\ntheorem t : f = f := rfl"),
    ("basis", "number f", "def f : List Nat → Nat → Bool | [], _ => true | _ :: l, n => n != 0 && f l (n - 1)\ntheorem t : f = f := rfl"),
    ("basis", "number f", "inductive T | a | b (l r : T)\ndef f : T → Nat → Nat | .b l r, n + 1 => f l n + f r n | _, n => n\ntheorem t : f = f := rfl"),
    ("basis", PASS, "inductive T | a | b (l r : T) | c\ndef f : T → Nat → Nat | .b _ _, n + 1 => n | _, n => n\ntheorem t : f = f := rfl"),
    ("used", "idle other", "import B\ntheorem t : True := trivial", {"B.lean": "def other := 1\ndef B.x := 1", "basis.txt": "unused B* -- x"}),
    ("audit", "axiom sorryAx", "import L\ntheorem t : 1 = 2 := l", {"L.lean": "theorem l : 1 = 2 := sorry", "basis.txt": "axiom * -- x", "claims.txt": "library L\nclaim A t"}),
    ("basis", "number", "inductive T | a | b (l : T)\nnoncomputable def _sparseCasesOnF (t : T) : Nat → Nat := T.rec id (fun _ a n => match n with | 0 => 0 | n + 1 => a n) t\ntheorem t : _sparseCasesOnF = _sparseCasesOnF := rfl"),
    ("used", PASS, "import B\ntheorem t : True := trivial", {"B.lean": "def B.x := 1", "basis.txt": "unused B*:* -- x"}),
    ("used", "idle B.y", "import B\ntheorem t : True := trivial\ndef B.y := 1", {"B.lean": "def B.x := 1", "basis.txt": "unused B*:* -- x"}),
    ("basis", "number R", "inductive R : Nat → Prop | z : R 0 | s : R n → R (n + 1)\ntheorem t : R 0 := .z"),
    ("basis", PASS, UP + "theorem t : up 1 = 2 := rfl", {"basis.txt": "fuel up -- found by reading"}),
    ("basis", "up, which is barred", UP + "def g := up 1\ntheorem t : g = 2 := rfl", {"basis.txt": "barred up -- x"}),
    ("basis", PASS, UP + "theorem t : True := (fun (_ : up 1 = 2) => trivial) rfl", {"basis.txt": "barred up -- x"}),
    ("basis", "names nothing", "theorem t : True := trivial", {"basis.txt": "barred up -- x"}),
    ("basis", "nothing reaches down", FUEL + "theorem t : True := trivial", {"basis.txt": "count down -- gone"}),
    ("built", "unbuilt L", "inductive L | next (x : L)\ntheorem t (x : L) : x = x := rfl"),
    ("built", "unbuilt S", "structure S where\n  a : Nat\n  h : a < 0\ntheorem t (x : S) : x = x := rfl"),
    ("built", "unbuilt R", "inductive R : Prop | next (x : R)\ntheorem t (x : R) : R := x"),
    ("built", "unbuilt L", "inductive L | next (x : L)\nstructure P where\n  l : L\ntheorem t (x : P) : x = x := rfl"),
    ("built", PASS, "inductive L | next (x : L)\nstructure P where\n  l : L\ntheorem t (x : P) : x = x := rfl", {"basis.txt": "unbuilt L -- x"}),
    ("built", "unbuilt Z", EMPTY + "structure B where\n  z : Z\ntheorem t (z : Z) (b : B) : z = z := rfl"),
    ("built", "unbuilt Z", EMPTY + "inductive N\ndef f (v : N) : Z := nomatch v\ntheorem t (z : Z) (v : N) : z = z := rfl", {"basis.txt": "unbuilt N -- x"}),
    ("built", "unbuilt", "mutual\ninductive L | next (x : M)\ninductive M | next (x : L)\nend\ntheorem t (x : L) : x = x := rfl"),
    ("built", PASS, "import B\ntheorem t : ∃ s : S, s = s := ⟨⟨0, by decide⟩, rfl⟩", APART),
    ("built", "unbuilt S", "structure S where\n  a : Nat\ntheorem t (s : S) : s = s := rfl", APART),
    ("built", PASS, "structure S where\n  a : Nat\n  h : a < 1\ndef s : S := ⟨0, by decide⟩\ntheorem t (x : S) : x = x := rfl"),
    ("built", PASS, "structure S where\n  a : Nat\n  h : a < 1\ntheorem t : ∃ s : S, s.a = 0 := ⟨⟨0, by decide⟩, rfl⟩"),
    ("built", PASS, "structure S where\n  a : Nat\n  h : a < 1\ndef s (h : 0 < 1) : S := ⟨0, h⟩\ntheorem t : (s (by decide)).a = 0 := rfl"),
    ("built", "unbuilt S", "structure S where\n  a : Nat\n  h : a < 0\ndef s (h : 0 < 0) : S := ⟨0, h⟩\ntheorem t (h : 0 < 0) : (s h).a = 0 := rfl"),
    ("built", "unbuilt S", "structure S where\n  a : Nat\n  h : a < 0\ndef f (n : Nat) (s : S) := s\ntheorem t : f 1 = f 1 := rfl"),
    ("built", PASS, "structure S where\n  a : Nat\n  h : a < 1\ndef f (n : Nat) (h : n < 1) : Nat := (S.mk n h).a\ntheorem t (x : S) : f 0 (by decide) = 0 := rfl"),
    ("built", "unbuilt S", "structure S where\n  a : Nat\n  h : a < 0\ndef f (n : Nat) (h : n < 0) : Nat := (S.mk n h).a\ntheorem t (x : S) (h : 0 < 0) : f 0 h = 0 := rfl"),
    ("built", PASS, "structure S where\n  a : Nat\n  h : a < 1\ntheorem u : True := by\n  obtain ⟨n, h⟩ : ∃ n, n < 1 := ⟨0, by decide⟩\n  exact (fun _ : S => trivial) (id ⟨n, h⟩)\ntheorem t (x : S) : x = x := rfl"),
    ("built", "unbuilt S", "structure S where\n  a : Nat\n  h : a < 0\ntheorem u : True := by\n  obtain h | h : 0 < 0 ∨ True := .inr trivial\n  exact (fun _ : S => trivial) (id ⟨0, h⟩)\n  exact h\ntheorem t (x : S) : x = x := rfl"),
    ("built", PASS, "inductive R : Nat → Prop | mk : (∀ k < n, R k) → R n\ntheorem t : True ∧ R 0 := ⟨trivial, .mk nofun⟩"),
    ("built", "unbuilt R", "inductive R : Prop | mk : R → R\ndef p : Prop := R → R\ntheorem u : p := id\ntheorem t : p ∧ True := ⟨u, trivial⟩"),
    ("built", "unbuilt S", "structure S where\n  a : Nat\n  h : a < 0\ntheorem t (x : S) : x = x := rfl\ntheorem u (n : Nat) (h : n < 0 := by omega) : (S.mk n h).a = n := rfl"),
    ("built", "unbuilt S", "structure S where\n  a : Nat\n  h : a < 0\ntheorem t (x : S) : x = x := rfl\ndef bad : Nat → Prop := fun n => n < 0\ndef f (n : Nat) (h : bad n) : Nat := (S.mk n h).a"),
    ("built", "unbuilt S", "structure S where\n  a : Nat\n  h : a < 0\ntheorem t (x : S) : x = x := rfl\ndef f (h : ∀ p : Prop, p) : Nat := (S.mk 0 (h _)).a"),
    ("built", "unbuilt S", "structure S where\n  a : Nat\n  h : a < 0\ntheorem t (x : S) : x = x := rfl\ndef f (n : Nat) (h : n < 0) : Nat := if n = 0 then (S.mk n h).a else f (n - 1) (by omega)\ntermination_by n"),
    ("built", "unbuilt S", "structure S where\n  a : Nat\n  h : a < 0\ntheorem t (x : S) : x = x := rfl\ndef F : Bool → Type | true => S | false => S\ndef f (x : F true) : Nat := S.a x"),
    ("built", "unbuilt S", "structure S where\n  a : Nat\n  h : a < 0\ntheorem t (x : S) : x = x := rfl\ndef f (l : List S) (i : Fin l.length) : Nat := l[i].a"),
    ("built", "unbuilt S", "structure S where\n  a : Nat\n  h : a < 0\ntheorem t (x : S) : x = x := rfl\ndef f (x : {n : Nat // n < 0}) : Nat := (S.mk x.1 x.2).a"),
    ("built", PASS, "import B\ntheorem t (x : S) : x = x := rfl", {"B.lean": "structure S where\n  a : Nat\n  h : a < 1",
     "C.lean": "import B\ndef s : S := ⟨0, by decide⟩", "claims.txt": "part p .\nclaim A t\npart q .\nmodules C"}),
    ("built", PASS, "inductive L | nil | next (x : L)\ntheorem t (x : L) : x = x := rfl"),
    ("audit", "no theorem u", "theorem t : True := trivial", {"claims.txt": "part t,u .\nclaim A %"}),
    ("audit", PASS, "theorem t : True := trivial", {"claims.txt": "part p,q .\nclaim A t"}),
    ("audit", "sorry in u (B)", "import B\ntheorem t : True := trivial",
     {"B.lean": "theorem u : 1 = 2 := sorry", "claims.txt": "part p,q .\nclaim A t"}),
    ("audit", "module: axiom a", "import B\ntheorem t : True := trivial\ndef x := 1",
     {"B.lean": "axiom a : False", "C.lean": "import B\ndef x := 2", "claims.txt": "part p,q .\nclaim A t\nmodules B C"}),
    ("audit", "a names d", "import B\ndef d := 2\ntheorem t : False := absurd a (by decide)", {"B.lean": OPEN}),
    ("audit", "control character", "theorem t : True := trivial\ntheorem «x\ty» : True := trivial"),
    ("audit", "named twice", "def t : Nat := 1", {"claims.txt": "claim A t\nwitness A t"}),
    ("audit", "no such file", "theorem t : True := trivial", {"claims.txt": "claim A t\nmodules B"}),
    ("--part q audit", "no part q", "theorem t : True := trivial", {"claims.txt": "part p .\nclaim A t"}),
    ("audit", "replaced one", "def mk : IO Nat := pure 2\n@[init mk] def one := 1\ntheorem t : one = 1 := rfl"),
    ("built", "unbuilt S", "structure S where\n  e : Fin 0\ntheorem t (x : S) : x = x := rfl"),
    ("basis", "number down", "import L.Std\ntheorem t : g = 0 := rfl", UNDER),
    ("basis", PASS, "import L.Std\ntheorem t : g = 0 := rfl", UNDER | {"claims.txt": "library L\nclaim A t"}),
    ("audit", PASS, "import L.Std\ntheorem t : g = 0 := rfl", UNDER | {"L/Std.lean": UNDER["L/Std.lean"] + "\ntheorem u : 1 = 2 := sorry"}),
    ("mutate --sample 0", PASS, "import L.Std\ntheorem t : g = 0 := rfl", UNDER | {"mutants.txt": "L.Range\tw\tthen 0\tthen 1"}),
    ("replay", "L.Range (1 modules): exit", "import L.Std\ntheorem t : g = 0 := rfl", UNDER | {"L/Range.lean": OPEN + "\n" + FUEL}),
    ("built", "unbuilt S", "structure S where\n  e : Empty\ntheorem t (x : S) : x = x := rfl"),
    ("lock", "u differs", FUEL + "theorem t : down 9 3 = 0 := rfl\ntheorem u : down 3 3 = 0 := rfl",
     {"basis.txt": "shown down -- u: enough"}),
    ("basis", "number t", STEP + "theorem t : Nat.repeat step 9 7 = 0 := by decide"),
    ("basis", "number R", "abbrev F := Nat\ninductive R : F → Prop | z : R 0 | s : R n → R (n + 1)\ntheorem t : R 0 := .z"),
    ("basis", "number R", "inductive R : Nat → Type | z : R 0 | s : R n → R (n + 1)\ntheorem t : Nonempty (R 0) := ⟨.z⟩"),
    ("basis", "number R", "inductive R : Int → Prop | z : R 0 | s : R n → R (n + 1)\ntheorem t : R 0 := .z"),
    ("used", "idle u", "theorem t : True := trivial\ntheorem u : True := trivial"),
    ("used", "idle T", "theorem t : True := trivial\ninductive T | a"),
    ("used", PASS, UP + 'notation "one" => 1\ntheorem e : up 1 = 2 := rfl\ntheorem u : True := trivial\ntheorem t : up 1 = up 1 ∧ True := ⟨rfl, u⟩'),
    ("audit", "imports Lean.Data.Json", "import Lean.Data.Json\ntheorem t : True := trivial", {"claims.txt": "imports Init\nclaim A t"}),
    ("basis --proofs", "proof: number down", FUEL + "theorem t : True := (fun (_ : down 1 1 = 0) => trivial) rfl"),
]
# Definitions of f that repeat something a number of times.
LOOPS = """(p : Nat → Bool) := (List.range 100).any p
(p : Nat → Bool) := Nat.any 100 (fun i _ => p i)
(p : Nat → Bool) := (Array.range 100).find? p
(n : Nat) : StateM Nat Unit := (List.range n).forM fun _ => modify step
(n : Nat) := (Array.replicate n ()).foldl (fun a _ => step a) 0
(n : Nat) := (List.ofFn fun i : Fin n => i.1).foldl (fun a _ => step a) 0
(o : Fin 9 → Nat) := (List.ofFn o).filter (· < 5)
(o : Vector Nat 9) := o.toList.find? (· < 5)
(l : List Nat) := (l.take 9).foldl (fun a _ => step a) 0
(n : Nat) := (Vector.range n).foldl (fun a _ => step a) 0
(n : Nat) := ((Std.Iter.repeat step 9).take n).fold (fun _ b => b) 0
(n : Nat) : Option Nat := Nat.foldRevM n (fun _ _ a => some (step a)) 0
(n : Nat) : Nat := Fin.foldrM (m := Id) n (fun _ a => step a) 0
(n : Nat) : Nat := Id.run do let mut k := n; while k > 0 do { k := k - 1 }; return k
(n x : Nat) : Option Nat := if n = 0 then none else f (n - 1) (x + 1) partial_fixpoint""".split("\n")
CASES += [("basis", "number f", f"import Std.Data.Iterators\n{STEP}def f {text}\ntheorem t : f = f := rfl") for text in LOOPS]
# What is added to Spec.lean after the statement t, and what is put before it.
SPEC = [
    (PASS, "inductive T | a | b deriving DecidableEq, Repr\nstructure U where\n  a : Nat\nabbrev V := U\n@[simp] theorem e : up 0 = 1 := rfl"),
    (PASS, "class K where\n  k : Nat\n@[inherit_doc Nat] def N := 1"),
    ("instance Fin.NatCast", "attribute [instance] Fin.NatCast.instNatCast"),
    ("entry Lean.Meta.defaultInstanceExtension", "attribute [default_instance 5000] UInt8.instOfNat"),
    ("entry Lean.aliasExtension", "export Nat (succ)"),
    ("entry Lean.regularInitAttr", "initialize IO.println 1"),
    ("entry Lean.Compiler.CSimp.ext", "def next (n : Nat) := n.succ\n@[csimp] theorem e : @up = @next := rfl"),
    ("entry Lean.Meta.unificationHintExtension", "unif_hint (n : Nat) where n =?= 1 ⊢ n + 1 =?= 2"),
    ("import Proof.B", "", "import Proof.B\n"),
    ("import Lean", "", "import Lean.Data.Json\n"),
    ("syntax", "local macro_rules | `($_x ≤ 2) => `(True)"),
    ("syntax", 'notation "one" => 2'),
    ("instance", "local instance : LE Unit := ⟨fun _ _ => True⟩"),
    ("instance", "local instance : Coe Nat Bool := ⟨fun _ => true⟩"),
    ("instance f", "def f (a b : Nat) := @HAdd.hAdd _ _ _ ⟨Nat.mul⟩ a b"),
    ("predicate P", "def P (n : Nat) : Prop := n = n"),
    ("predicate P", "inductive P : Prop | a"),
    ("proposition h", "", "def h : Prop := False\ndef up (n : Nat) : Prop := h → n = 0\n"),
    ("proposition _private", "", "private def h : Prop := False\ndef up (n : Nat) : Prop := h → n = 0\n"),
    ("search up", "", "open Classical in noncomputable def up (n : Nat) : Nat := if h : ∃ k, k > n then h.choose else 0\n"),
    ("search up", "", "def up (n : Nat) : Nat := if ∀ k < n, k = 0 then 1 else 0\n"),
]
# The statements of LOCKED are locked first. Each change has to alter the lock, or to leave it alone.
LOCKED = """structure S where
  (a b : Nat)
  pos : 0 < a
def big : Nat := 340282366920938463463374607431768211456
def f (s : S) : Nat := match s.b with | 0 => 1 | _ => s.a + big
def one : S := ⟨1, 2, by decide⟩
theorem t (n : Nat) (h : n = 0) : f one + n > 0 := by simp [f, one, big, h]"""
CHANGES = [
    (PASS, "(n : Nat) (h : n = 0) : f one + n", "{m : Nat} (h : m = 0) : f one + m"),
    (PASS, "by simp [f, one, big, h]", "by subst h; decide"),
    (PASS, "by decide⟩", "Nat.one_pos⟩"),
    (PASS, "def big", "def g (n : Nat) : Nat := match n with | 0 => 2 | _ => 3\ndef big"),
    ("differs", "| 0 => 1", "| 1 => 1"),
    ("differs", "(h : n = 0)", "(h : n = 1)"),
    ("differs", "> 0", "≥ 0"),
    ("differs", "s.a + big", "s.b + big"),
    ("differs", "456", "457"),
    ("differs", "⟨1, 2,", "⟨1, 3,"),
    ("differs", "(a b : Nat)", "(b a : Nat)"),
    ("differs", "0 < a", "0 ≤ a"),
]
# Challenge.lean against A.lean, in both forms.
HIDDEN = "def g (n : Nat) : Nat := unsafe (n + 1)\n"
STATED = [
    (PASS, "def C.t : Prop := 1 = 1", "import Challenge\ntheorem t : C.t := rfl"),
    ("no theorem C.t", "def C.t : Prop := 1 = 2", "import Challenge\ntheorem t : 1 = 1 := rfl"),
    ("no theorem C.u", "def C.t : Prop := 1 = 1\ndef C.u : Prop := 1 = 2", "import Challenge\ntheorem t : C.t := rfl"),
    (PASS, UP + "theorem t : up 1 = 2 := sorry", UP + "theorem t : up 1 = 2 := rfl"),
    ("not as it is stated", UP + "theorem t : up 1 = 3 := sorry", UP + "theorem t : up 1 = 2 := rfl"),
    ("not as it is stated", UP + "theorem t : up 1 = 3 := sorry", UP.replace("1", "2") + "theorem t : up 1 = 3 := rfl"),
    ("no theorem t", "theorem t : 1 = 2 := sorry", "theorem u : 1 = 1 := rfl"),
    ("states nothing", "module\ntheorem t : 1 = 2 := sorry", "theorem u : True := trivial"),
    ("sorry in", "private theorem t : 1 = 2 := sorry\ntheorem u : True := sorry", "theorem u : True := trivial"),
    ("axiom t", "axiom t : 1 = 2\ntheorem u : True := sorry", "theorem u : True := trivial"),
    ("not as it is stated", HIDDEN + "def h (n : Nat) : Nat := unsafe (n + 2)\ntheorem t : g = h := sorry",
     HIDDEN + "def h (n : Nat) : Nat := g.unsafe_impl_2 n\ntheorem t : g = h := rfl"),
    ("Challenge imports Proof.B", "import Proof.B\ntheorem t : 1 = 1 := sorry", "theorem t : 1 = 1 := rfl"),
]


def run(folder, checks, files):
    """Writes and compiles the files, A.lean last; returns the last check's output, or None if it passes."""
    env = dict(os.environ, LEAN_PATH=folder, SCANS=folder + "/scans", PATH=f"{note.sysroot()}/bin:{os.environ['PATH']}")
    order = lambda name: (name == "A.lean", name in ("Challenge.lean", "Spec.lean"), name)
    for name in sorted(files, key=order):
        os.makedirs(os.path.dirname(f"{folder}/{name}"), exist_ok=True)
        open(f"{folder}/{name}", "w", encoding="utf-8").write(files[name] + "\n")
        if name.endswith(".lean"):
            note.output(["lean", "-o", name.replace(".lean", ".olean"), name], cwd=folder, env=env, stderr=subprocess.DEVNULL)
    for check in checks:
        r = subprocess.run([sys.executable, note.HERE + "/check.py", "-C", folder, *check.split()],
                           env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return r.stdout if r.returncode else None


def wrong(checks, expected, files, before=None):
    """before: files with which lock --write is run first."""
    with tempfile.TemporaryDirectory() as folder:
        files = {"claims.txt": "claim A t", **files}
        if "Init/B.lean" in files:  # a module of ours among the names of Lean's own
            lib = note.sysroot() + "/lib/lean"
            os.makedirs(folder + "/Init")
            for f in [f"Init/{f}" for f in os.listdir(lib + "/Init")] + [f for f in os.listdir(lib) if f.startswith("Init.")]:
                os.symlink(f"{lib}/{f}", f"{folder}/{f}")
        if before:
            run(folder, ["lock --write"], files | before)
        said = run(folder, checks, files)
        if said is None if expected is PASS else expected in (said or ""):
            return None
        return f"{checks[-1]}, expected {expected or 'PASS'}:\n{files['A.lean']}\n{said}"


def cases():
    for check, expected, source, *more in CASES:
        yield [check], expected, {"A.lean": source, **(more[0] if more else {})}
    for expected, old, new in CHANGES:
        yield ["lock"], expected, {"A.lean": LOCKED.replace(old, new)}, {"A.lean": LOCKED}
    yield ["lock"], "t differs", UNDER | {"A.lean": "import L.Std\ntheorem t : g = g := rfl"}, {"L/Range.lean": FUEL.replace("x - 1", "x - 2")}
    yield ["lock"], "t differs", {"A.lean": LOCKED}
    yield ["lock"], "u differs", {"A.lean": LOCKED, "claims.lock": "0 u"}
    for expected, challenge, solution in STATED:
        files = {"A.lean": solution, "Challenge.lean": challenge, "Proof/B.lean": "", "claims.txt": "proofs Proof\nclaim A =Challenge"}
        yield ["lock --write", "audit lock"], expected, files
    for expected, after, *before in SPEC:
        first = before[0] if before else ""
        text = first + ("" if "def up" in first else UP) + "def t : Prop := up = up\n" + after
        files = {"Spec.lean": text, "A.lean": "import Spec\ntheorem u : t := rfl", "Proof/B.lean": "", "claims.txt": "spec Spec\nclaim A t"}
        yield ["spec"], expected, files
    assumed = {"Spec.lean": "def h : Prop := False\ndef t : Prop := h → False", "A.lean": "import Spec\ntheorem u : t := id"}
    yield ["spec"], "proposition h", assumed | {"B.lean": "def h : Prop := True\ntheorem v : h := trivial", "claims.txt": "spec Spec\nclaim A t\nmodules B"}
    aside = {"Spec.lean": FUEL + "def P (n : Nat) : Prop := down n 1 = 0\ndef t : Prop := down 1 1 = 0", "basis.txt": "shown down -- v: x"}
    yield ["spec"], "predicate P", aside | {"A.lean": "import Spec\ntheorem u : t := rfl\ntheorem v : P 1 := rfl", "claims.txt": "spec Spec\nclaim A t"}
    for text in "opaque f : Nat", "partial def f (n : Nat) : Nat := f n", "unsafe def f (n : Nat) : List Nat := (f n).foldl (fun a _ => a) []", "def g := 1\n@[implemented_by g] def f := 2":
        yield ["audit"], " f, through Spec", {"Spec.lean": text, "A.lean": "import Spec\ntheorem t : True := trivial", "claims.txt": "spec Spec\nclaim A t"}
    for text in "inductive T | a | b (l : List T) deriving Repr", "def f (n : Nat) : List Nat := if n = 0 then [] else (f (n / 2)).filter (· < 3)\ndecreasing_by omega", "module\n@[expose] public section\ninductive T | a\ntheorem e : 1 = 1 := rfl":
        yield ["audit spec"], PASS, {"Spec.lean": text + "\ndef t : Prop := True", "A.lean": "import Spec\ntheorem u : t := trivial", "claims.txt": "spec Spec\nclaim A t"}
    law = {"Proof/B.lean": "def d := 0", "Spec.lean": "import Proof.B\ndef t : Prop := d = 0", "A.lean": "import Spec\ntheorem u : t := rfl"}
    for check in "audit", "spec":
        yield [check], "t is stated with Proof.B", law | {"claims.txt": "spec Spec\nproofs Proof\nwitness A t"}
    outside = {"Spec.lean": "", "claims.txt": "spec Spec\nclaim A t"}
    yield ["spec"], "stated with A", {"A.lean": "import Spec\n" + UP + "theorem t : up = up := rfl", **outside}
    yield ["spec"], "stated in A", {"A.lean": "import Spec\ntheorem t : True := trivial", **outside}
    # A kept scan does not outlast a change in a library that Lake does not pin.
    library = {"A.lean": "import L\ntheorem t : 1 = 1 := l", "claims.txt": "library L\nclaim A t"}
    yield ["audit"], "sorryAx", {"L.lean": "theorem l : 1 = 1 := sorry", **library}, {"L.lean": "theorem l : 1 = 1 := rfl"}


def main(args, more):
    if more:
        sys.exit("controls takes no options")
    note.scanner()
    todo = list(cases())
    with concurrent.futures.ThreadPoolExecutor(note.JOBS) as pool:
        faults = list(filter(None, pool.map(lambda case: wrong(*case), todo)))
    sound = sum(case[1] is PASS for case in todo)
    summary = f"{len(todo) - sound} planted faults, {sound} sound cases, {len(faults)} wrong"
    print(*faults, f"{'FAIL' if faults else 'PASS'} controls: {summary}", sep="\n")
    return bool(faults)
