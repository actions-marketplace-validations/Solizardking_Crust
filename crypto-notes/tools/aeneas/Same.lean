import Lean
/-!
Compares the declarations of two builds of Aeneas's library, under two versions of Lean.

  lean --run Same.lean write FILE    under the first: writes the library's declarations, without proofs
  lean --run Same.lean read FILE     under the second: reads them, and prints one line for each declaration

A line is a verdict, a kind and a name. The verdict is "same" (the same term), "equal" (Lean's kernel accepts the first term
and finds the two equal by definition), "differs", "gone" or "new". Tactic code has the verdict "tactic" and is not compared.
The kind "under" marks a declaration of Lean or Mathlib that a definition of the library reaches.
-/
open Lean Meta

def within (roots : List Name) (env : Environment) (c : Name) : Bool :=
  (env.getModuleIdxFor? c).any fun i => roots.any (·.isPrefixOf env.header.moduleNames[i]!)

def ours := within [`Aeneas, `AeneasMeta]

/-- Matchers and the like, which Lean makes and names. They are unfolded where they are used. Defaults of fields are not among them. -/
def auxiliary (env : Environment) (c : Name) : Bool :=
  let made := ["casesOn", "recOn", "brecOn", "below", "go", "eq", "noConfusion", "noConfusionType", "ctorIdx", "toCtorIdx", "ctorElim",
    "ctorElimType", "elim", "inj", "injEq", "sizeOf_spec", "eq_def", "congr_simp", "induct", "induct_unfolding", "fun_cases",
    "fun_cases_unfolding", "mutual_induct", "fixpoint_induct", "partial_correctness", "splitter", "hinj", "ofNat_ctorIdx"]
  let written := (declRangeExt.find? (level := .exported) env c <|> declRangeExt.find? (level := .server) env c).isSome
  let last := if c.isStr then c.getString! else ""
  (env.find? c matches some (.defnInfo _) | some (.thmInfo _)) && !written && !last.endsWith "_default" &&
    ((privateToUserName c).isInternalDetail || made.contains last)

/-- A constant of Lean's elaborator, parser or runtime. -/
def metaConstant (env : Environment) (c : Name) : Bool :=
  within [`Lean, `Aesop, `Qq] env c ||
    [``Syntax, ``TSyntax, ``ParserDescr, ``TrailingParserDescr, ``Macro, ``MacroM, ``PrettyPrinter.Unexpander,
      ``IO, ``EIO, ``BaseIO].contains c

/-- An operation such as the power of numbers, which a term reaches through Mathlib's classes, in terms of Lean's library alone.
These classes are arranged differently in each version. -/
def direct (e : Expr) : MetaM (Option Expr) := do
  let mathlib := within [`Mathlib] (← getEnv)
  if e.hasFVar || !e.getAppFn.constName?.any mathlib then return none
  if (← isClass? (← inferType e)).all mathlib then return none
  let r ← transform e fun x => do
    if x.getAppFn.constName?.any mathlib then
      if let some y ← unfoldDefinition? x then return .visit (← whnfCore y)
    return .continue
  return if r.getUsedConstants.any mathlib then none else some r

/-- A proof becomes `sorry` at its proposition, and the tactic of an argument is dropped. -/
partial def erase (e : Expr) : MetaM Expr :=
  let plain : Expr → Expr | .letE n t v b _ => .letE n t v b false | e => e.consumeMData
  transform e (post := fun e => pure (.done (plain e))) fun e => do
    if e.isAppOfArity ``autoParam 2 then return .visit e.appFn!.appArg!
    if ← isProof e then return .done (mkApp2 (.const ``sorryAx [0]) (← erase (← inferType e)) (.const ``Bool.false []))
    if let some r ← direct e then return .visit r
    return .continue

structure Entry where
  kind : String
  own : Bool
  made : Bool
  levels : List Name
  type : Expr
  value : Option Expr
  /-- The constructors and the number of parameters of an inductive type. -/
  shape : String
  deriving Inhabited

def entry (c : ConstantInfo) : MetaM Entry := do
  let (kind, value, shape) := match c with
    | .defnInfo v => ("def", some v.value, if v.safety matches .safe then "" else "unsafe")
    | .inductInfo v => ("type", none, s!"{v.ctors},{v.numParams},{v.all}".replace " " "")
    | .thmInfo _ => ("theorem", none, "") | .axiomInfo _ => ("axiom", none, "") | .opaqueInfo _ => ("opaque", none, "")
    | .ctorInfo _ => ("constructor", none, "") | .recInfo _ => ("recursor", none, "") | .quotInfo _ => ("quotient", none, "")
  return { kind, own := ours (← getEnv) c.name, made := auxiliary (← getEnv) c.name, levels := c.levelParams,
           type := ← erase c.type, value := ← value.mapM erase, shape }

def Entry.uses (e : Entry) : Array Name :=
  let projected (x : Expr) := if let some (.proj s ..) := x.find? (·.isProj) then #[s] else #[]
  ([e.type] ++ e.value.toList).toArray.flatMap fun x => x.getUsedConstants ++ projected x

/-- The declarations of the library, and which of them are tactic code: by their type, or in the folders of tactics by their value too. -/
partial def library : MetaM (Std.HashMap Name Entry × NameSet) := do
  let env ← getEnv
  let names := env.constants.map₁.fold (fun a c _ => if ours env c then a.push c else a) #[]
  let known ← IO.mkRef ({} : Std.HashMap Name Bool)
  let rec isTactic (c : Name) : MetaM Bool := do
    if !ours env c then return metaConstant env c
    if let some b := (← known.get)[c]? then return b
    known.modify (·.insert c false)
    let info ← getConstInfo c
    let drop (e : Expr) := e.replace fun x => if x.isAppOfArity ``autoParam 2 then some x.appFn!.appArg! else none
    let value (e : Expr) := if within [`AeneasMeta, `Aeneas.Tactic, `Aeneas.Command, `Aeneas.Do, `Aeneas.Extract] env c then [e] else []
    let parts := match info with
      | .defnInfo v => v.type :: value v.value | .opaqueInfo v => v.type :: value v.value
      | .inductInfo v => v.type :: v.ctors.map (.const · []) | _ => [info.type]
    let used := parts.toArray.flatMap fun e => (drop (drop e)).getUsedConstants
    let b ← used.anyM fun u => do if (← getConstInfo u).isTheorem then pure false else isTactic u
    known.modify (·.insert c b)
    return b
  let mut entries := {}
  let mut tactic := {}
  for c in names do
    if ← isTactic c then tactic := tactic.insert c else entries := entries.insert c (← entry (← getConstInfo c))
  return (entries, tactic)

/-! ### The file: one line for each name, level, term and declaration, which names earlier lines by number -/

structure Writer where
  out : IO.FS.Handle
  names : Std.HashMap Name Nat := {}
  levels : Std.HashMap Level Nat := {}
  terms : Std.HashMap Expr Nat := {}

abbrev W := StateRefT Writer IO

def line (words : List String) : W Unit := do (← get).out.putStrLn (" ".intercalate words)
def text (s : String) : String := "'" ++ ",".intercalate (s.toList.map (toString ·.toNat))

partial def name (n : Name) : W String := do
  if let some i := (← get).names[n]? then return toString i
  match n with
  | .anonymous => line ["N"]
  | .str p s => line ["N", ← name p, text s]
  | .num p i => line ["N", ← name p, toString i]
  modifyGet fun w => (toString w.names.size, { w with names := w.names.insert n w.names.size })

partial def level (l : Level) : W String := do
  if let some i := (← get).levels[l]? then return toString i
  match l with
  | .succ a => line ["L", "s", ← level a]
  | .max a b => line ["L", "m", ← level a, ← level b]
  | .imax a b => line ["L", "i", ← level a, ← level b]
  | .param n => line ["L", "p", ← name n]
  | .zero => line ["L", "z"]
  | .mvar _ => throw (.userError "level variable")
  modifyGet fun w => (toString w.levels.size, { w with levels := w.levels.insert l w.levels.size })

partial def term (e : Expr) : W String := do
  if let some i := (← get).terms[e]? then return toString i
  match e with
  | .bvar i => line ["E", "b", toString i]
  | .sort l => line ["E", "s", ← level l]
  | .const c ls => line (["E", "c", ← name c] ++ (← ls.mapM level))
  | .app f a => line ["E", "a", ← term f, ← term a]
  | .lam _ t b _ => line ["E", "l", ← term t, ← term b]
  | .forallE _ t b _ => line ["E", "f", ← term t, ← term b]
  | .letE _ t v b _ => line ["E", "e", ← term t, ← term v, ← term b]
  | .lit (.natVal n) => line ["E", "n", toString n]
  | .lit (.strVal s) => line ["E", "t", text s]
  | .proj s i x => line ["E", "p", ← name s, toString i, ← term x]
  | _ => throw (.userError s!"unexpected term {e}")
  modifyGet fun w => (toString w.terms.size, { w with terms := w.terms.insert e w.terms.size })

partial def write (file : String) : MetaM Unit := do
  let (entries, tactic) ← library
  let all ← IO.mkRef entries
  let rec reach (c : Name) : MetaM Unit := do
    if (← all.get).contains c then return
    let info ← getConstInfo c
    let e ← entry info
    all.modify (·.insert c e)
    if let .inductInfo v := info then v.ctors.forM reach
    e.uses.forM reach
  for (_, e) in entries do e.uses.forM reach
  let all ← all.get
  let act : W Unit := do
    for c in tactic do unless (privateToUserName c).isInternalDetail do line ["T", ← name c]
    for (c, e) in all do
      line (["D", ← name c, e.kind, toString e.own, toString e.made, text e.shape, ← term e.type, ← (e.value.map term).getD (pure "-")] ++ (← e.levels.mapM name))
  act.run' { out := ← IO.FS.Handle.mk file .write }

def load (file : String) : IO (Std.HashMap Name Entry × NameSet) := do
  let untext (s : String) := String.ofList (((s.splitOn "'")[1]!.splitOn ",").filterMap (·.toNat?.map Char.ofNat))
  let mut (names, levels, terms) : Array Name × Array Level × Array Expr := (#[], #[], #[])
  let mut (entries, tactic) : Std.HashMap Name Entry × NameSet := ({}, {})
  for l in ← IO.FS.lines file do
    let (n, u, e) := (fun s => names[String.toNat! s]!, fun s => levels[String.toNat! s]!, fun s => terms[String.toNat! s]!)
    match l.splitOn " " with
    | ["N"] => names := names.push .anonymous
    | ["N", p, s] => names := names.push (if s.startsWith "'" then .str (n p) (untext s) else .num (n p) s.toNat!)
    | ["L", "z"] => levels := levels.push .zero
    | ["L", "s", a] => levels := levels.push (.succ (u a))
    | ["L", "m", a, b] => levels := levels.push (.max (u a) (u b))
    | ["L", "i", a, b] => levels := levels.push (.imax (u a) (u b))
    | ["L", "p", a] => levels := levels.push (.param (n a))
    | ["E", "b", i] => terms := terms.push (.bvar i.toNat!)
    | ["E", "s", a] => terms := terms.push (.sort (u a))
    | "E" :: "c" :: c :: ls => terms := terms.push (.const (n c) (ls.map u))
    | ["E", "a", f, a] => terms := terms.push (.app (e f) (e a))
    | ["E", "l", t, b] => terms := terms.push (.lam `x (e t) (e b) .default)
    | ["E", "f", t, b] => terms := terms.push (.forallE `x (e t) (e b) .default)
    | ["E", "e", t, v, b] => terms := terms.push (.letE `x (e t) (e v) (e b) false)
    | ["E", "n", i] => terms := terms.push (.lit (.natVal i.toNat!))
    | ["E", "t", s] => terms := terms.push (.lit (.strVal (untext s)))
    | ["E", "p", s, i, x] => terms := terms.push (.proj (n s) i.toNat! (e x))
    | ["T", c] => tactic := tactic.insert (n c)
    | "D" :: c :: kind :: own :: made :: shape :: t :: v :: ls =>
      entries := entries.insert (n c)
        { kind, own := own == "true", made := made == "true", shape := untext shape, type := e t,
          value := if v == "-" then none else some (e v), levels := ls.map n }
    | _ => throw (.userError s!"cannot read: {l}")
  return (entries, tactic)

/-! ### The comparison -/

/-- Unfolds the definitions for which `find` has an entry. -/
partial def unfold (find : Name → MetaM (Option Entry)) (memo : IO.Ref (Std.HashMap Name (Option Entry))) (e : Expr) : MetaM Expr := do
  for c in e.getUsedConstants do
    unless (← memo.get).contains c do
      let d ← (← find c).mapM fun d => return { d with value := ← d.value.mapM (unfold find memo) }
      memo.modify (·.insert c d)
  let known ← memo.get
  return e.replace fun
    | .const c ls => do let d ← known[c]!; return (← d.value).instantiateLevelParams d.levels ls
    | _ => none

/-- The kernel checks a definition that has the first term as its value and the type of the second, and then their equality. -/
def equal (levels : List Name) (x y : Expr) : MetaM Bool := do
  let d := { name := `first, levelParams := levels, type := ← inferType y, value := x, hints := .abbrev, safety := .safe }
  let env ← getEnv
  return env.toKernelEnv.addDecl (← getOptions) (.defnDecl d) matches .ok _ && Kernel.isDefEq env {} x y matches .ok true

/-- The default values of the arguments, as a proposition: the kernel does not see them in a type. -/
def defaults : Expr → Expr
  | .forallE n t b i =>
    let rest := defaults b
    if let (.const ``optParam ls, #[a, v]) := (t.getAppFn, t.getAppArgs.map (·.liftLooseBVars 0 1)) then
      .forallE n t (.forallE n (mkApp3 (.const ``Eq ls) a (.bvar 0) v) (rest.liftLooseBVars 0 1) i) i
    else .forallE n t rest i
  | _ => .const ``True []

partial def read (file : String) : MetaM Unit := do
  let env ← getEnv
  let (old, oldTactic) ← load file
  let (new, newTactic) ← library
  let first := unfold (fun c => pure (old[c]?.filter fun d => d.shape == "" && (d.made || !env.contains c))) (← IO.mkRef {})
  let second := unfold (fun c => if auxiliary env c then return (some (← entry (← getConstInfo c))).filter (·.shape == "") else pure none) (← IO.mkRef {})
  let judge (a b : Entry) : MetaM String := do
    if a.kind != b.kind || a.shape != b.shape || a.levels.length != b.levels.length then return "differs"
    let mut verdict := "same"
    for (x, y) in (a.type, b.type) :: (defaults a.type, defaults b.type) :: a.value.toList.zip b.value.toList do
      let x ← first (x.instantiateLevelParams a.levels (b.levels.map .param))
      if x == (← second y) then continue
      unless ← equal b.levels x y do return "differs"
      verdict := "equal"
    return verdict
  let say (verdict kind : String) (c : Name) := IO.println s!"{verdict} {kind} {c}"
  for c in oldTactic do say (if new.contains c then "differs" else if env.contains c then "tactic" else "gone") "-" c
  for c in newTactic do unless (privateToUserName c).isInternalDetail || oldTactic.contains c || old.contains c do say "new" "-" c
  for (c, b) in new do
    unless b.made || oldTactic.contains c || old[c]?.any (·.own) do say "new" b.kind c
  let fields := old.fold (init := ({} : NameMap (List Name))) fun m c d =>
    if d.kind == "constructor" then m.insert c.getPrefix (c :: m.getD c.getPrefix []) else m
  let seen ← IO.mkRef ({} : NameSet)
  let rec under (judge : Entry → Entry → MetaM String) (c : Name) : MetaM Unit := do
    if (← seen.get).contains c then return
    seen.modify (·.insert c)
    let some a := old[c]? | return
    if !a.own && !a.made then
      if let some info := env.find? c then say (← judge a (← entry info)) "under" c
      else if a.value.isNone then say "gone" "under" c
    a.uses.forM (under judge)
    (fields.getD c []).forM (under judge)
  for (c, a) in old do
    if !a.own || a.made then continue
    let some info := env.find? c | say "gone" a.kind c
    say (← judge a (← entry info)) a.kind c
    if a.kind != "theorem" then under judge c

unsafe def main (args : List String) : IO Unit := do
  initSearchPath (← findSysroot)
  enableInitializersExecution
  let env ← importModules #[{ module := `Aeneas }] {} (loadExts := true)
  let act := match args with
    | ["write", file] => write file
    | ["read", file] => read file
    | _ => throwError "write FILE or read FILE"
  let options := maxRecDepth.set {} 100000
  discard <| (withTransparency .all act).run'.toIO { fileName := "", fileMap := default, options, maxHeartbeats := 0, maxRecDepth := 100000 } { env }
