import LeanExport.Basic
/-!
Exports declarations with everything they depend on, via the exporter whose source ships with Lean 4.35.0.
kernels.py writes the request to standard input.

  load MODULE…   the modules to load
  claim NAME…    declarations to export
  every MODULE…  modules whose safe declarations are all exported
  slice FILE     a theorem T of such a module M is exported under the name T.under.M, as an implication from the
                 theorems that its proof names; FILE gets a line [M, T, hypothesis, its module] for each of these
  closed FILE    with slice, T.under.M keeps its statement and the hypotheses are axioms of new names, which FILE
                 gets; kernels compute slowly with a term that holds a variable
  whole NAME…    theorems that come with their proofs and are never hypotheses

Lean's own Init is always loaded, to keep any module from giving another meaning to the axioms or to the
operations on numbers that the kernels know by name.
-/
open Lean

/-- Primitives the kernels know by name. con-leche expects them in this order, regardless of which an export uses. -/
def primitives : Array Name := #[``Nat.add, ``Nat.sub, ``Nat.mul, ``Nat.pow, ``Nat.gcd, ``Nat.div, ``Nat.mod, ``Nat.beq, ``Nat.ble,
  ``Nat.land, ``Nat.lor, ``Nat.xor, ``Nat.shiftLeft, ``Nat.shiftRight, ``String.ofList, ``Char.ofNat]

/-- The constants at and under `todo`, through proofs as well. -/
partial def reach (env : Environment) (todo : Array Name) (seen : NameHashSet := {}) : NameHashSet :=
  match todo.back? with
  | none => seen
  | some c => if seen.contains c then reach env todo.pop seen else
    let more := match env.find? c with
      | some info@(.inductInfo v) => info.getUsedConstantsAsSet.toArray ++ v.ctors
      | some info => info.getUsedConstantsAsSet.toArray
      | none => #[]
    reach env (todo.pop ++ more) (seen.insert c)

/-- The constants in a term, each with its universe levels. -/
partial def instances (e : Expr) : StateM (Std.HashSet Expr × Array Expr) Unit := do
  if (← get).1.contains e then return
  modify fun (seen, found) => (seen.insert e, if e.isConst then found.push e else found)
  match e with
  | .app f a => instances f; instances a
  | .lam _ t b _ | .forallE _ t b _ => instances t; instances b
  | .letE _ t v b _ => instances t; instances v; instances b
  | .mdata _ b | .proj _ _ b => instances b
  | _ => return

/-- The theorem under the hypotheses that `cut` picks among the constants of its proof, and these. -/
def under (env : Environment) (cut : Name → Bool) (name : Name) (v : TheoremVal) : Option (TheoremVal × Array Name) := do
  let named := ((instances v.value).run ({}, #[])).2.2.filter (cut ·.constName!)
  let types := named.map fun h => (env.find? h.constName!).get!.instantiateTypeLevelParams h.constLevels!
  guard <| (types ++ [v.type, v.value]).all fun e => !e.hasLooseBVars && !e.hasFVar
  let vars := named.mapIdx fun i _ => mkFVar ⟨.num `under i⟩
  let var : Std.HashMap Expr Expr := .ofList (named.zip vars).toList
  let proof := (v.value.replace fun e => if e.isConst then var[e]? else none).abstract vars
  let value := types.foldr (.lam `h · · .default) proof
  return ({ v with name, all := [name], value, type := types.foldr (.forallE `h · · .default) v.type },
    named.map (·.constName!))

/-- The theorem with the axioms that `stand` gives in place of its hypotheses. -/
def closed (stand : NameMap Name) (c : ConstantInfo) (under : TheoremVal) : TheoremVal :=
  { under with type := c.type, value := (c.value! true).replace fun
    | .const c levels => (stand.find? c).map (.const · levels)
    | _ => none }

def add (env : Environment) (name : Name) (d : Declaration) : IO Environment := do
  if env.contains name then throw (.userError s!"{name} is taken")
  let .ok more := env.addDeclCore 0 0 d none (doCheck := false) | throw (.userError s!"cannot add {name}")
  return more

/-- Adds the theorems under their hypotheses and returns what is to be exported. Since anything a type or a
definition names brings its proof along anyway, it is not made a hypothesis. -/
def slice (env : Environment) (own : Array (Name × ConstantInfo)) (whole : List Name) (file : String)
    (axioms : Bool) : IO (Environment × List Name × List Name) := do
  let isTheorem (c : Name) := (env.find? c).any (·.isTheorem)
  let needed := own.flatMap fun
    | (_, .thmInfo v) => v.type.getUsedConstants ++ v.value.getUsedConstants.flatMap fun c =>
      if isTheorem c then (env.find? c).get!.type.getUsedConstants else #[c]
    | (_, c) => #[c.name]
  let kept := reach env (needed ++ whole ++ primitives)
  let out ← IO.FS.Handle.mk file .write
  let assumed (m t h : Name) :=
    let home := env.header.modules[(env.getModuleIdxFor? h).get!.toNat]!.module
    out.putStrLn (toJson ([m, t, h, home].map toString)).compress
  for h in whole do if env.contains h then assumed .anonymous .anonymous h
  let mut (extended, names) := (env, [])
  let mut stand : NameMap Name := {}
  for (m, c) in own do
    let changed := match c with
      | .thmInfo v => if kept.contains v.name then none else
        under env (fun h => isTheorem h && !kept.contains h) ((v.name.str "under").appendCore m) v
      | _ => none
    let some (v, hypotheses) := changed | names := c.name :: names; continue
    for h in hypotheses do
      assumed m c.name h
      if axioms && !stand.contains h then
        let name := Name.mkSimple s!"assumed_{stand.size}"
        extended ← add extended name (.axiomDecl { (env.find? h).get!.toConstantVal with name, isUnsafe := false })
        stand := stand.insert h name
    extended ← add extended v.name (.thmDecl (if axioms then closed stand c v else v))
    names := v.name :: names
  return (extended, names.reverse, stand.toList.map (·.2))

def main : IO Unit := do
  initSearchPath (← findSysroot)
  let lines := (← (← IO.getStdin).lines).toList.map (·.splitOn " ")
  let words (word : String) := (lines.filter (·.head? == some word)).flatMap (·.tail)
  let asked (word : String) := (words word).map String.toName
  let env ← importModules ((`Init :: asked "load").toArray.map ({ module := · })) {}
  for m in env.header.moduleNames do
    if m.getRoot == `Init && !(← findOLean m).toString.startsWith (← findSysroot).toString then
      throw (.userError s!"{m} is not Lean's own")
  let every := NameSet.ofList (asked "every")
  let own := (env.header.moduleNames.zip env.header.moduleData).flatMap fun (m, data) =>
    if every.contains m then (data.constants.filter fun c => !c.isUnsafe && !c.isPartial).map (m, ·) else #[]
  for (_, c) in own do
    if c.name.toString.toList.any (·.toNat < 32) then throw (.userError s!"a control character in {repr c.name.toString}")
  let (env, names, axioms) ← match words "slice" with
    | [] => pure (env, own.toList.map (·.2.name), [])
    | file => slice env own (asked "whole") (" ".intercalate file) !(words "closed").isEmpty
  unless (words "closed").isEmpty do
    IO.FS.writeFile (" ".intercalate (words "closed")) (toJson (axioms.map toString)).compress
  for n in asked "claim" do unless env.contains n do throw (.userError s!"no declaration {n}")
  LeanExport.dumpEnv env (primitives.toList ++ asked "claim" ++ names)
