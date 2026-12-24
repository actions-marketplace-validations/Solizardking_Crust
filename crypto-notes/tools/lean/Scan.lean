import Lean
/-!
Reports what theorems depend on. Because the compiled modules are read as data, none of their code runs. note.py
writes the request to standard input, a word and names on each line, and judges the answer, which is in JSON.

  imports MODULE…   asks for the imports from these modules on, down to Lean's own and Lake's packages, and for nothing else
  library PREFIX…   modules that are not ours, besides Lean's own and those in .lake/packages
  load MODULE…      the modules to load
  claim NAME…       a theorem, a proposition that some theorem of ours has as its type, or another definition
  every MODULE…     every theorem that these modules state
  stated MODULE…    every theorem and closed proposition in these modules, which may use sorry
  spec PREFIX…      modules whose imports, syntax, instances, attributes, predicates and opaque constants are reported
  skip MODULE…      modules whose declarations another request follows to their axioms
  only claims       leaves out what is said of each module
-/
open Lean

instance : ToJson Name := ⟨fun n => .str n.toString⟩

def say (row : String) (fields : List (String × Json)) : IO Unit :=
  IO.println (Json.mkObj (("row", row) :: fields)).compress

def fault (text : String) : IO Unit := say "fault" [("text", text)]

structure Request where
  library : Array Name := #[]
  words : Std.HashMap String (Array Name) := {}

def isPinned (m : Name) : IO Bool := do
  let file := (← findOLean m).toString
  return file.startsWith (← findSysroot).toString || (file.splitOn "/.lake/packages/").length > 1

def Request.names (r : Request) (m : Name) : Bool := r.library.any (·.isPrefixOf m)

partial def imports (seen : IO.Ref NameSet) (m : Name) : IO Unit := do
  if (← seen.get).contains m then return
  seen.modify (·.insert m)
  if ← isPinned m then return
  let (data, _) ← readModuleData (← findOLean m)
  for i in data.imports do imports seen i.module
  say "module" [("name", toJson m), ("file", (← findOLean m).toString), ("imports", toJson (data.imports.map (·.module)))]

/-! ### What gives a constant its meaning -/

/-- An inductive type, its constructors and its recursor are declared together. The first name represents them all. -/
def block (env : Environment) (c : Name) : List Name :=
  let types (all : List Name) := all ++ all.flatMap fun i =>
    if let some (.inductInfo v) := env.find? i then v.ctors else []
  match env.find? c with
  | some (.inductInfo v) => types v.all
  | some (.ctorInfo v) => if let some (.inductInfo w) := env.find? v.induct then types w.all else [c]
  | some (.recInfo v) => types v.all
  | _ => [c]

def isProposition (env : Environment) (e : Expr) : Bool :=
  (e.getForallBody.getAppFn.constName?.bind env.find?).any (·.type.getForallBody.isProp)

/-- In a statement a proof counts for nothing, since all proofs of a proposition are equal. -/
def isProof (env : Environment) (c : Name) : Bool :=
  (env.find? c).any fun c => c.isTheorem || isProposition env c.type

/-- The kernel does not unfold an opaque constant, yet a proof depends on its value. -/
def parts (proofs : Bool) : ConstantInfo → List Expr
  | .thmInfo v => [v.type, v.value]
  | .opaqueInfo v => if proofs then [v.type, v.value] else [v.type]
  | .defnInfo v => [v.type, v.value]
  | c => [c.type]

def range (env : Environment) (c : Name) : Option DeclarationRanges :=
  declRangeExt.find? (level := .exported) env c <|> declRangeExt.find? (level := .server) env c

/-- The declaration in the source to which an auxiliary constant belongs. -/
partial def owner (env : Environment) (c : Name) (p := c) : Name :=
  if p.isAnonymous then c else if (range env p).isSome then p else owner env c p.getPrefix

/-- The constant at the head of the result of a type, through definitions. -/
partial def result (env : Environment) (e : Expr) : Name :=
  let b := e.getForallBody.consumeMData.headBeta
  match b.getAppFn.constName?.bind env.find? with
  | some (.defnInfo v) => if v.name.getRoot == `Lean then v.name else result env (v.value.beta b.getAppArgs)
  | c => c.elim .anonymous (·.name)

/-! ### Recursion on a number -/

/-- Functions that repeat a step, list numbers or copies, or recur on a measure. A name also covers those under it. -/
def loops : List Name := [``WellFounded.fix, ``WellFounded.Nat.fix, ``Acc.rec, ``Loop, `repeatM,
  ``Nat.recOn, ``Nat.recAux, ``Nat.strongRecOn, `Nat.strongRec, `Nat.binaryRec, `Nat.iterate, ``Nat.repeat,
  ``Nat.fold, ``Nat.foldRev, ``Nat.foldM, ``Nat.foldRevM, ``Nat.forM, ``Nat.forRevM, ``Nat.any, ``Nat.all,
  ``Nat.anyM, ``Nat.allM, ``Fin.foldl, ``Fin.foldr, ``Fin.foldlM, ``Fin.foldrM, ``Fin.induction, `Nat.findGreatest,
  ``List.range, ``List.range', ``List.finRange, `List.iota, `List.iterate, ``Array.range, ``Array.range',
  ``Vector.range, `Std.Range, `Std.Legacy.Range, `Std.PRange, `Std.Rco, `Std.Rcc, `Std.Roo, `Std.Roc,
  `Std.Rio, `Std.Ric, `Std.Iter, `Std.IterM]
/-- These make a list of a given length, which counts steps if the same term folds over a list or picks from one. -/
def lists : List Name := [``List.replicate, ``Array.replicate, ``Vector.replicate, ``List.ofFn, ``Array.ofFn, ``Vector.ofFn,
  ``List.take, ``Array.extract]
def folds : List Name := [``List.foldl, ``List.foldr, ``List.foldlM, ``List.foldrM, ``Array.foldl, ``Array.foldr,
  ``Array.foldlM, ``Array.foldrM, ``Vector.foldl, ``Vector.foldr, ``ForIn.forIn, ``ForIn'.forIn']
def picks : List Name := [``List.filter, ``List.filterMap, ``List.find?, ``List.findSome?, ``List.findIdx?, ``List.findIdx,
  ``List.takeWhile, ``List.dropWhile, ``List.any, ``Array.filter, ``Array.filterMap, ``Array.find?, ``Array.findSome?,
  ``Array.findIdx?, ``Array.any]

/-- A definition that returns a list of numbers made by one of the loops. -/
partial def listsNumbers (env : Environment) (c : Name) : Bool :=
  match env.find? c with
  | some (.defnInfo v) =>
    let result := v.type.getForallBody
    v.safety == .safe && result.isApp && [``List, ``Array].any result.isAppOf && [``Nat, ``Int, ``Fin].any result.appArg!.isAppOf &&
      v.value.getUsedConstants.any fun u => loops.contains u || listsNumbers env u
  | _ => false

/-- `Nat`, or a type with constructors like those of `Nat`. -/
def numeric (env : Environment) (t : Name) : Bool :=
  match env.find? t with
  | some (.inductInfo { ctors := [a, b], isRec := true, .. }) =>
    let fields (c : Name) := if let some (.ctorInfo v) := env.find? c then v.numFields else 2
    fields a + fields b == 1
  | _ => false

/-- The term repeats something a number of times. A `Nat.rec` that drops the result for the predecessor only
tells zero from a successor. -/
def repeats (env : Environment) (e : Expr) : Bool :=
  let cases := e.replace fun x => if !x.isAppOfArity ``Nat.rec 3 then none else match x.appArg! with
    | .lam _ _ (.lam _ _ b _) _ => if b.hasLooseBVar 0 then none else some (mkApp x.appFn!.appArg! b)
    | _ => none
  let used := cases.getUsedConstants
  used.any (fun c => loops.any (·.isPrefixOf c) && !isProof env c) ||
    (used.any (folds ++ picks).contains && used.any fun c => lists.contains c || listsNumbers env c) ||
    (used.any picks.contains && used.any [``Vector.toList, ``Vector.toArray].contains) ||
    used.any fun | .str t s => (s == "rec" || s.startsWith "brecOn") && numeric env t | _ => false

/-- Whether the value of `c` is a recursion on another type or a least fixed point, whether it takes a number apart, and
the auxiliary definitions and matchers that it uses. -/
def shape (env : Environment) (c : Name) : (Bool × Bool) × Array Name :=
  let used := if let some (.defnInfo v) := env.find? c then v.value.getUsedConstants else #[]
  let uses (p : Name → String → Bool) := used.any (fun | .str t s => p t s | _ => false)
  let recursive (t : Name) := env.find? t matches some (.inductInfo { isRec := true, .. })
  let cases := c matches .str _ _ && c.getString!.startsWith "_sparseCasesOn" && (range env c).isNone -- written with the recursor
  ((used.contains ``Order.fix || uses fun t s => (s == "rec" && !cases || s.startsWith "brecOn") && recursive t,
    uses fun t s => (numeric env t && ["casesOn", "pred", "rec"].contains s) || t ++ .mkSimple s == ``instSubNat),
   used.filter fun u => (range env u).isNone && (u.isInternalDetail || c.isPrefixOf u))

/-- The same with the auxiliary definitions. -/
partial def within (env : Environment) (known : IO.Ref (Std.HashMap Name (Bool × Bool))) (c : Name)
    (found : Option ((Bool × Bool) × Array Name) := none) : IO (Bool × Bool) := do
  if let some r := (← known.get)[c]? then return r
  known.modify (·.insert c (false, false))
  let (here, inner) := match found with | some f => f | none => shape env c
  let mut r := here
  for u in inner do
    let (a, b) ← within env known u
    r := (r.1 || a, r.2 || b)
  known.modify (·.insert c r)
  return r

/-- A family has a number among its indices. -/
def indexed (env : Environment) : Nat → Expr → Bool
  | 0, .forallE _ t b _ =>
    let number (c : Name) := let c := result env (mkConst c); numeric env c || c == ``Int
    !t.isForall && t.getUsedConstants.any number || indexed env 0 b
  | n + 1, .forallE _ _ b _ => indexed env n b
  | _, _ => false

def deciders : List String := ["Classical.", "Exists.choose", "Nat.find", "Nat.decidableB", "Nat.decidableEx",
  "Nat.decidableForall", "Nat.decidableLo", "BitVec.instDecidableForall", "BitVec.instDecidableExists",
  "Fintype.decidableForall", "Fintype.decidableExists", "Finset.decidableDforall", "Finset.decidableExists"]

/-- The term chooses classically or decides a quantifier. -/
def searches (env : Environment) (e : Expr) : Bool :=
  e.getUsedConstants.any fun c => deciders.any (c.toString.startsWith ·) && !isProof env c

def standard : List Name := [``propext, ``Classical.choice, ``Quot.sound]

/-- Like those of Mathlib's irreducible definitions, the type is `{x // x = value}` and thereby fixes its element. -/
def pinned (type : Expr) : Bool :=
  let body := type.getForallBody
  body.isAppOfArity ``Subtype 2 && match body.appArg! with
    | .lam _ _ b _ => b.eq?.any fun (_, x, value) => x == .bvar 0 && !value.hasLooseBVar 0
    | p => p.isAppOfArity ``Eq 2

def replaced (env : Environment) (c : Name) : Bool :=
  (Compiler.getImplementedBy? env c).isSome || isExtern env c || (getInitFnNameFor? env c).isSome ||
    (range env (c.str "_unsafe_rec")).isSome

/-- What has to be said of a constant. -/
def marks (env : Environment) (own countsDown : Bool) (c : ConstantInfo) : List String :=
  let when (b : Bool) (s : String) := if b then [s] else []
  when (c.isUnsafe || c.isPartial) "unsafe" ++
  when (own && replaced env c.name) "replaced" ++
  match c with
  | .axiomInfo _ => when (own || !standard.contains c.name) "axiom"
  | .opaqueInfo v => when (!pinned v.type) "opaque"
  | .defnInfo v =>
    let ofType := (env.find? (owner env c.name)).any (·.isInductive)
    when (own && !ofType && (repeats env v.value || countsDown)) "number" ++ when (own && searches env v.value) "search"
  | .inductInfo v => when (own && v.isRec && indexed env v.numParams v.type) "number"
  | _ => []

/-! ### Types that something builds -/

/-- The inductive types that a term of type `e` needs, through functions, pairs and definitions. -/
partial def heads (env : Environment) (e : Expr) : List Name :=
  let b := e.getForallBody.consumeMData.headBeta
  match b.getAppFn.constName?.bind env.find? with
  | some (.inductInfo v) =>
    if v.name == ``Prod then b.getAppArgs.toList.flatMap (heads env)
    else if v.name == ``Fin && b.isApp && b.appArg!.nat? == some 0 then [``Empty]
    else if [``Subtype, ``Nonempty, ``Inhabited].contains v.name then b.getAppArgs[0]?.elim [] (heads env) else [v.name]
  | some (.defnInfo v) => if v.type.getForallBody.isSort then heads env (v.value.beta b.getAppArgs) else []
  | _ => []

def binders : Expr → List Expr
  | .forallE _ t b _ => t :: binders b
  | .mdata _ e => binders e
  | _ => []

/-- The types that `c` builds and those that it needs. What takes a proof builds nothing, except for a relation. -/
def makes (env : Environment) (c : ConstantInfo) : Option (List Name × List Name) :=
  let proof (e : Expr) := isProposition env e && !e.getForallBody.isAppOf ``Nonempty
  let body := c.type.getForallBody
  let made := if body.isAppOfArity ``Exists 2 then body.appFn!.appArg! else body
  let counts := if proof made then c.isCtor else !(binders c.type).any proof
  if counts then some (heads env made, (binders c.type).flatMap (heads env)) else none

/-- Stands for a variable that has a value. -/
def there : Expr := mkFVar ⟨.anonymous⟩

/-- The argument to which `f` passes the fields of the one constructor of a type, and their number. -/
def opens (env : Environment) : Name → Option (Nat × Nat)
  | .str t "casesOn" => do
    let .inductInfo { ctors := [c], numParams, numIndices, .. } ← env.find? t | none
    let .ctorInfo c ← env.find? c | none
    return (numParams + numIndices + 2, c.numFields)
  | f => if f == ``letFun then some (3, 1) else none

/-- The types of ours to which a closed term belongs, as an argument or as the result of a constant with all its arguments,
and the definitions and theorems of ours that get all their arguments in a closed term. -/
partial def inhabited (env : Environment) (ours : Name → Bool) (known : IO.Ref (NameMap (Array (List Name)))) (es : List Expr) :
    IO NameSet := do
  let rec data (t : Expr) : List Name :=
    let b := t.consumeMData.headBeta
    match b.getAppFn.constName?.bind env.find? with
    | some (.inductInfo v) =>
      if v.name == ``Exists then b.getAppArgs.toList.flatMap (data ·.getLambdaBody)
      else if [``And, ``Nonempty, ``Prod].contains v.name then b.getAppArgs.toList.flatMap data
      else if ours v.name then [v.name] else []
    | some (.defnInfo v) => if ours v.name && v.type.getForallBody.isSort then data (v.value.beta b.getAppArgs) else []
    | _ => []
  let (found, seen) := (← IO.mkRef ({} : NameSet), ← IO.mkRef ({} : Std.HashSet Expr))
  let rec visit (x : Expr) : IO Unit := do
    if (← seen.modifyGet (·.containsThenInsert x)) then return
    match x with
    | .mdata _ b | .proj _ _ b => visit b
    | .lam _ t b _ | .forallE _ t b _ => visit t; visit b
    | .letE _ t v b _ => visit t; visit v; visit (if v.hasLooseBVars then b else b.instantiate1 there)
    | .app .. | .const .. =>
      let mut args := x.getAppArgs
      if let (false, .const f _) := (x.hasLooseBVars, x.getAppFn) then
        let types ← match (← known.get).find? f with
          | some types => pure types
          | none =>
            let types := (env.find? f).elim #[] fun c => ((binders c.type ++ [c.type.getForallBody]).map data).toArray
            let types := types.modify (types.size - 1) (· ++ if ours f && (env.find? f).any (·.hasValue true) then [f] else [])
            known.modify (·.insert f types)
            pure types
        for i in [0:min args.size (types.size - 1)] do found.modify (·.insertMany types[i]!)
        if args.size + 1 == types.size then found.modify (·.insertMany types.back!)
        if let some (i, n) := opens env f then if i < args.size then
          let mut body := args[i]!
          for _ in [0:n] do if let .lam _ t b _ := body then
            found.modify (·.insertMany (data t)); visit t; body := b.instantiate1 there
          args := args.set! i body
      visit x.getAppFn; args.forM visit
    | _ => pure ()
  es.forM visit
  found.get

def common : List Name := [``Nat, ``Int, ``Bool, ``List, ``Option, ``Array, ``String, ``Char, ``PUnit, ``UInt8, ``UInt16,
  ``UInt32, ``UInt64, ``ByteArray, ``BitVec, `Rat, `Real, `Complex, `Finset, `Polynomial]

/-- The types of ours that an argument of type `e` needs, if it needs nothing else. `outer` has the types of the bound variables. -/
partial def plain (env : Environment) (ours : Name → Bool) (outer : List Expr) (e : Expr) : Option (List Name) :=
  let b := e.consumeMData.headBeta
  let args := b.getAppArgs.toList
  match b, b.getAppFn with
  | .forallE _ t r _, _ => plain env ours (t :: outer) r
  | .sort _, _ => some []
  | _, .bvar i => if outer[i]?.any (·.getForallBody matches .sort (.succ _)) then some [] else none
  | _, .const c _ => do
    let info ← env.find? c
    guard (info.type.getForallBody matches .sort _) <* guard !info.type.getForallBody.isProp
    match info with
    | .defnInfo v => plain env ours outer (v.value.beta b.getAppArgs)
    | .inductInfo v =>
      if ours c then guard (v.numIndices == 0) *> pure ((b.getUsedConstants.toList.filter ours).flatMap fun u => (heads env (mkConst u)).filter ours)
      else if c == ``Prod then List.flatten <$> args.mapM (plain env ours outer)
      else guard (common.contains c || c == ``Fin && args.any (·.nat?.any (0 < ·)) || v.ctors.length == 1 && args.all (·.isBVar) &&
        !args.isEmpty && args.all fun a => outer[a.bvarIdx!]?.any (!·.isProp) && c != ``Fin && c != ``Subtype) *> pure []
    | _ => none
  | _, _ => none

/-- What all the arguments of a constant of this type need. -/
def arguments (env : Environment) (ours : Name → Bool) (outer : List Expr := []) : Expr → Option (List Name)
  | .forallE _ t b _ => do return (← plain env ours outer t) ++ (← arguments env ours (t :: outer) b)
  | .mdata _ e => arguments env ours outer e
  | _ => some []

/-- The result, type and value of `c`, with its arguments taken as given. -/
def given (c : ConstantInfo) : List Expr :=
  let xs := Array.replicate (binders c.type).length there
  let rec result : Expr → Expr
    | .forallE _ _ b _ | .mdata _ b => result b
    | e => e
  mkAppN (mkConst c.name) xs :: (result c.type).instantiateRev xs :: ((c.value? true).map (·.beta xs)).toList

/-! ### What changes the reading of a statement -/

/-- Read from the files, since the extension that tracks the classes is not loaded. -/
unsafe def classes (env : Environment) : NameSet :=
  let entries := env.header.moduleData.flatMap (·.entries.flatMap fun (e, a) => if e == ``classExtension then a else #[])
  entries.foldl (fun s e => s.insert (unsafeCast e : ClassEntry).name) {}

def remarks (env : Environment) (classes : NameSet) (c : ConstantInfo) : List String :=
  let data (k : Name) := classes.contains k && ![``Decidable, ``Repr, ``SizeOf].contains k &&
    !(env.find? k).any (·.type.getForallBody.isProp)
  let builds (u : Name) := if let some (.ctorInfo v) := env.find? u then data v.induct else false
  let o := owner env c.name
  let plain := c.isDefinition && !env.isProjectionFn o && !(env.find? o).any fun d => d.isInductive || d.isCtor
  if c.isTheorem || c.isUnsafe || c.isPartial then []
  else if (result env c.type).getRoot == `Lean then ["syntax"]
  else if plain && (data (result env c.type) || c.value!.getUsedConstants.any builds) then ["instance"]
  else if o == c.name && (plain || c.isInductive) && c.type.getForallBody.isProp then ["predicate"]
  else []

/-- What Lean records of ordinary definitions, theorems, classes, instances and simp lemmas. -/
def ordinary : List String :=
  ["auxRecExt", "backwardDefeqAttr", "defeqAttr", "inlineAttrs", "baseExt", "impureSigExt", "monoExt", "monoTypeExt",
   "specExtension", "functionSummariesExt", "declRangeExt", "deprecatedModuleExt", "docStringExt", "eqnInfoExt",
   "elabAsElim", "declMapExt", "deprecatedAttr", "lintLogExt", "completionBlackListExt", "congrKindsExt", "extExtension",
   "funIndInfoExt", "grindExt", "instanceExtension", "extension", "simpExtension", "noConfusionExt", "noncomputableExt",
   "projectionFnInfoExt", "protectedExt", "sparseCasesOnExt", "trivialStructureInfoExt", "specCacheExt", "ctorLayoutExt",
   "impureTrivialStructureInfoExt", "impureTypeExt", "modPkgExt", "moduleDocExt", "extraModUses", "sparseCasesOnInfoExt",
   "namespacesExt", "structureExt", "exportedAxiomsExt", "recExt", "reducibilityCore", "sineQueNon", "symbolFrequency",
   "indirectModUseExt", "implementedByAttr", "externAttr", "inheritDocStringExt", "classExtension",
   "privateConstKindsExt", "methodSpecsAttr", "auxParentProjInfoExt", "versoDocStringExt", "versoModuleDocExt",
   "specializeAttr", "nospecializeAttr", "eqnOptionsExt"]
def ofSyntax : List String := ["macroAttribute", "parserExtension", "appUnexpanderAttribute", "metaExt", "declMetaExt"]

/-- The constants that a module makes instances. -/
unsafe def instances (data : ModuleData) : Array Name :=
  data.entries.flatMap fun (e, entries) => if e != ``Meta.instanceExtension then #[] else entries.filterMap fun entry =>
    match (unsafeCast entry : ScopedEnvExtension.Entry Meta.InstanceEntry) with
    | .global i | .scoped _ i => i.globalName?

/-! ### The walk -/

/-- The distinct subterms of terms, without the names of bound variables and without proofs. A constant is a pair of
its name and its levels; any other subterm is a string that names its parts by their positions. -/
structure Text where
  cache : Std.HashMap Expr Nat := {}
  index : Std.HashMap Json Nat := {}
  nodes : Array Json := #[]

partial def node (env : Environment) (e : Expr) : StateM Text Nat := do
  if let some i := (← get).cache[e]? then return i
  if let .mdata _ b := e then return ← node env b
  let text : Json ← if e.getAppFn.constName?.any (isProof env) then pure "proof" else match e with
    | .app f a => do pure s!"a {← node env f} {← node env a}"
    | .lam _ t b _ => do pure s!"l {← node env t} {← node env b}"
    | .forallE _ t b _ => do pure s!"f {← node env t} {← node env b}"
    | .letE _ t v b _ => do pure s!"z {← node env t} {← node env v} {← node env b}"
    | .proj s i b => do pure s!"p {s} {i} {← node env b}"
    | .const c us => pure (.arr #[toJson c, toString us])
    | .lit (.strVal s) => pure s.quote
    | e => pure (toString e)
  modifyGet fun t =>
    let i := t.index.getD text t.nodes.size
    let t := if i == t.nodes.size then { t with index := t.index.insert text i, nodes := t.nodes.push text } else t
    (i, { t with cache := t.cache.insert e i })

def text (env : Environment) (title : String) (es : List Expr) : Json :=
  let (roots, t) := (es.mapM (node env)).run {}
  .arr (#[.str title, .str (toString roots)] ++ t.nodes)

/-- The constants that a block names; for each of its constants the marks, but for counting down, and the shape. -/
abbrev Look := Array Name × List (List String × Option ((Bool × Bool) × Array Name))

structure Walk where
  env : Environment
  ours : Name → Bool
  named : Name → Bool
  proofs : Bool
  /-- The constants of the libraries named in the request that lead to a definition of ours. -/
  leading : IO.Ref NameSet
  /-- For each constant, the marks at or under it, as the bits of a number. -/
  below : IO.Ref (Std.HashMap Name Nat)
  /-- Kind, constant, and the last constant of ours on the way to it. -/
  marked : IO.Ref (Array (String × Name × Name))
  /-- The answers of `within`. -/
  known : IO.Ref (Std.HashMap Name (Bool × Bool))
  /-- The answers of `look` that `prepare` has found ahead of the walk. -/
  ready : IO.Ref (Std.HashMap Name Look)

def home (env : Environment) (c : Name) : Name :=
  (env.getModuleIdxFor? c).elim .anonymous fun i => env.header.modules[i.toNat]!.module

def place (env : Environment) (c : Name) : Json :=
  let o := owner env c
  let (first, last) := (range env o).elim (0, 0) fun r => (r.range.pos.line, r.range.endPos.line)
  .arr #[toJson o, toJson (home env o), first, last]

def Walk.mark (w : Walk) (kind : String) (c via : Name) : IO Nat :=
  return 1 <<< (← w.marked.modifyGet fun a => (a.size, a.push (kind, c, via)))

def look (env : Environment) (ours : Name → Bool) (proofs : Bool) (head : Name) : Look := Id.run do
  let infos := (block env head).filterMap env.find?
  let own := ours head
  let mut used := #[]
  let mut seen : Std.HashSet Name := {}
  for e in infos.flatMap (parts proofs) do for c in e.getUsedConstants do
    unless seen.contains c do seen := seen.insert c; used := used.push c
  return (if proofs then used.map fun c => (block env c).head! else used,
    infos.map fun c => (marks env own false c, if own then some (shape env c.name) else none))

/-- Looks at all that these constants reach through proofs, on several threads. These do not get the walk, whose tables
would be copied at each change once shared. -/
def Walk.prepare (w : Walk) (roots : Array Name) : IO Unit := do
  let ⟨env, ours, _, proofs, _, _, _, _, _⟩ := w
  let below ← w.below.swap {}
  let mut ready ← w.ready.swap {}
  let mut seen : Std.HashSet Name := {}
  let mut found := roots.map fun c => (block w.env c).head!
  repeat
    let mut todo := #[]
    for c in found do unless below.contains c || seen.contains c || ready.contains c do
      seen := seen.insert c
      todo := todo.push c
    if todo.isEmpty then break
    let size := todo.size / 512 + 1
    let tasks := (Array.range ((todo.size + size - 1) / size)).map fun i => Task.spawn fun _ =>
      (todo.extract (i * size) ((i + 1) * size)).map fun c => (c, look env ours proofs c)
    found := #[]
    for task in tasks do for (c, r) in task.get do
      ready := ready.insert c r
      found := found ++ r.1
  w.ready.set ready
  w.below.set below

/-- Most sets of marks are empty or equal. -/
@[inline] def union (a b : Nat) : Nat := if b == 0 || a == b then a else if a == 0 then b else a ||| b

mutual
partial def Walk.constant (w : Walk) (via c : Name) : IO Nat := do
  if !w.proofs && isProof w.env c && !(w.env.find? c).any (·.isAxiom) then return 0
  let names := block w.env c
  let head := names.head!
  if let some m := (← w.below.get)[head]? then return m
  w.below.modify (·.insert head 0)
  let infos := names.filterMap w.env.find?
  if infos.isEmpty then throw (.userError s!"no constant {c}")
  let own := w.ours head
  let (used, found) ← match ← w.ready.modifyGet fun r => (r[head]?, r.erase head) with
    | some r => pure r
    | none => pure (look w.env w.ours w.proofs head)
  let mut m := 0
  for u in used do m := union m (← w.constant (if own then head else via) u)
  for info in infos, (kinds, shape) in found do
    let countsDown ← if own then (· == (true, true)) <$> within w.env w.known info.name shape else pure false
    for kind in if countsDown && !kinds.contains "number" then marks w.env own true info else kinds do
      if own || !w.proofs || kind == "axiom" then m := m ||| (← w.mark kind info.name via)
  w.below.modify (·.insert head m)
  if w.proofs then return m
  let leading ← w.leading.get
  let leads := w.named head && (infos.flatMap (parts false)).any fun e =>
    e.getUsedConstants.any fun u => (w.ours u || leading.contains u) && !isProof w.env u
  if leads then w.leading.modify (·.insertMany names)
  if own || leads then
    let kind := match infos.head! with
      | .inductInfo v => s!"inductive {v.numParams}" | .defnInfo _ => "def" | _ => "constant"
    say "definition" [("names", toJson names), ("place", place w.env head), ("unfolds", infos.head!.isDefinition),
      ("types", toJson ((infos.filter (own && ·.isInductive)).map (·.name))),
      ("text", text w.env s!"{kind} {infos.head!.levelParams}" (infos.flatMap (parts false)))]
  return m

partial def Walk.terms (w : Walk) (via : Name) (es : List Expr) : IO Nat := do
  let mut m := 0
  for e in es do for c in e.getUsedConstants do m := m ||| (← w.constant via c)
  return m
end

def bits (m : Nat) : Json := toJson ((List.range (m.log2 + 1)).filter m.testBit)

/-! ### Modules -/

/-- The modules at or under each module, as the bits of a number. Lean lists a module after its imports. -/
def closures (env : Environment) : Array Nat :=
  env.header.moduleData.foldl (init := #[]) fun below data => below.push <|
    data.imports.foldl (fun m i => m ||| (env.getModuleIdx? i.module).elim 0 (below.getD ·.toNat 0)) (1 <<< below.size)

/-- Of two imported theorems with one name and type, Lean keeps one. These are the modules of the others. -/
def twins (env : Environment) : NameMap Nat := Id.run do
  let mut found : NameMap Nat := {}
  for data in env.header.moduleData, i in [0:env.header.moduleData.size] do
    for c in data.constNames do
      if (env.getModuleIdxFor? c).any (·.toNat != i) then found := found.insert c (found.getD c 0 ||| 1 <<< i)
  return found

/-- Looks at the names in each declaration. One added without the kernel's check can name a constant that its module
does not import; that constant's meaning would depend on what else is loaded. -/
def checkNames (env : Environment) (twins : NameMap Nat) (below : Nat) (m : Name) (data : ModuleData)
    (unproved : ConstantInfo → Bool) : IO Unit := do
  let mut imported : Std.HashSet Nat := {}
  for c in data.constants do
    if c.name.toString.toList.any (·.toNat < 32) then throw (.userError s!"a control character in {repr c.name.toString}")
    for e in parts true c do for u in e.getUsedConstants do
      if u == ``sorryAx && !unproved c then fault s!"sorry in {c.name} ({m})"
      let some i := env.getModuleIdxFor? u | fault s!"{c.name} names {u}, which is not declared"
      if imported.contains i.toNat then continue
      if below.testBit i.toNat then imported := imported.insert i.toNat
      else if twins.getD u 0 &&& below == 0 then fault s!"{c.name} names {u}, which its module does not import"

unsafe def main : IO Unit := do
  initSearchPath (← findSysroot)
  let mut r : Request := {}
  for line in ← (← IO.getStdin).lines do
    let word :: names := line.splitOn " " | continue
    r := { r with words := r.words.alter word fun old => some (old.getD #[] ++ names.toArray.map String.toName) }
  let asked (word : String) := r.words.getD word #[]
  r := { r with library := asked "library" }
  if r.words.contains "imports" then
    let seen ← IO.mkRef {}
    return ← (asked "imports").forM (imports seen)

  -- Threads then share the environment without counting references.
  let env ← Runtime.markPersistent (← importModules ((asked "load").map ({ module := · })) {})
  let mut mine : NameSet := {}
  for m in env.header.moduleNames do unless r.names m || (← isPinned m) do mine := mine.insert m
  mine ← Runtime.markPersistent mine
  let declared := (env.header.moduleNames.zip env.header.moduleData).filter (mine.contains ·.1)
  let ours (c : Name) := mine.contains (home env c)
  let walk (proofs : Bool) : IO Walk := return ⟨env, ours, (r.names <| home env ·), proofs, ← IO.mkRef {}, ← IO.mkRef {}, ← IO.mkRef #[], ← IO.mkRef {}, ← IO.mkRef {}⟩
  let (statement, proof) := (← walk false, ← walk true)

  -- The claims, and for a proposition a theorem that has it as its type.
  let (every, stated, skip) := (NameSet.ofArray (asked "every"), NameSet.ofArray (asked "stated"), NameSet.ofArray (asked "skip"))
  let written (c : ConstantInfo) := (range env c.name).isSome && !isPrivateName c.name
  let mut names := NameSet.ofArray (asked "claim")
  let mut proved : NameMap Name := {}
  for (m, data) in declared do
    for c in data.constants do
      if let (true, .const p []) := (c.isTheorem, c.type.consumeMData) then proved := proved.insert p c.name
      if every.contains m && c.isTheorem && written c then names := names.insert c.name
      if stated.contains m && (c.isTheorem || c.type.isProp) then
        if written c then names := names.insert c.name
        else if c.type.isProp && isPrivateName c.name then fault s!"{c.name} is a private statement"
  for n in names do
    let some c := env.find? n | continue
    let type := if c.isTheorem then c.type else mkConst n
    let mut m ← statement.terms n [type]
    if repeats env type then m := m ||| (← statement.mark "number" n n)
    let says := [("name", toJson n), ("place", place env n), ("statement", bits m),
      ("text", text env (toString c.levelParams) [type])]
    if stated.contains (home env n) then say "stated" says; continue
    let some t := (if c.type.isProp then proved.find? n else some n) | continue
    if ours t then proof.prepare #[t]
    if ours t then say "claim" (says ++ [("theorem", toJson t), ("proof", bits (← proof.constant t t))])

  -- Every declaration, as its own module has it.
  let reached ← proof.below.get
  let (below, twins, classes) := (closures env, twins env, classes env)
  let known ← IO.mkRef {}
  let spec (m : Name) := (asked "spec").any (·.isPrefixOf m)
  -- Notation and equations by rfl, which simp uses, leave no trace in a term.
  let traceless (c : ConstantInfo) := env.isProjectionFn c.name || c.isCtor || (result env c.type).getRoot == `Lean ||
    c.isTheorem && (c.value! true).getLambdaBody.consumeMData.getAppFn.constName?.any [``Eq.refl, ``rfl].contains
  unless r.words.contains "only" do for (m, data) in declared do
    let safe (c : ConstantInfo) := !c.isUnsafe && !c.isPartial
    let mut under := 0
    unless skip.contains m do
      let unproved (c : ConstantInfo) := stated.contains m && names.contains c.name
      checkNames env twins below[(env.getModuleIdx? m).get!.toNat]! m data unproved
      proof.prepare ((data.constants.filter fun c => !unproved c && (safe c || c.isAxiom)).map (·.name))
      for c in data.constants do unless unproved c do
        if twins.contains c.name then under := under ||| (← proof.terms c.name (parts true c))
        else if safe c || c.isAxiom then under := under ||| (← proof.constant c.name c.name)
    unless skip.contains m || stated.contains m do
      let makes' (made needed : List Name) :=
        let homes (l : List Name) := toJson (l.map fun t => [home env t, t])
        if made.isEmpty then pure () else say "makes" [("made", homes made), ("needed", homes needed)]
      let counted (needed : List Name) := needed.filter fun t => ours t || [``Empty, ``PEmpty].contains t
      for c in data.constants.filter safe do
        if let some (made, needed) := makes env c then
          makes' (made.filter ours) (counted needed)
        -- What a definition or theorem builds from its arguments exists once it gets them.
        if c.hasValue true then
          makes' (← inhabited env ours known (given c)).toList [c.name]
          if let some needed := arguments env ours [] c.type then makes' [c.name] needed
      makes' (← inhabited env ours known ((data.constants.filter safe).toList.flatMap (parts true))).toList []
    let those (p : ConstantInfo → Bool) := toJson ((data.constants.filter p).map (·.name))
    say "loaded" [("name", toJson m), ("marks", bits under), ("skipped", skip.contains m), ("theorem", those (·.isTheorem)),
      ("other", those fun c => safe c && !c.isTheorem), ("unsafe", those (!safe ·)),
      ("idle", those fun c => written c && !reached.contains (block env c.name).head! && !traceless c)]
    unless spec m do continue
    let remark (kind : String) (c : Name) := say "spec" [("kind", kind), ("name", toJson c), ("module", toJson m)]
    for i in data.imports do unless spec i.module || i.module.getRoot == `Init do
      remark "import" (if mine.contains i.module then i.module else i.module.getRoot)
    for c in data.constants do
      for kind in remarks env classes c do remark kind (owner env c.name)
      if c.type.isProp && (range env c.name).isSome then remark "proposition" c.name
      if (range env c.name).isSome && result env c.type != ``Format then
        for kind in marks env false false c do if kind != "axiom" then remark kind c.name
        if replaced env c.name then remark "replaced" c.name
    for c in instances data do unless data.constNames.contains c do remark "instance" c
    let known := ordinary ++ if data.constants.any (remarks env classes · == ["syntax"]) then ofSyntax else []
    for (e, entries) in data.entries do
      let usual := if let .str p s := privateToUserName e then (p.isAnonymous || p.getRoot == `Lean) && known.contains s else false
      unless entries.isEmpty || usual do remark "entry" e
  say "proved" [("names", toJson (proved.toList.map fun (p, _) => [home env p, p]))]
  for (place, w) in [("statement", statement), ("proof", proof)] do
    for (kind, c, via) in ← w.marked.get do
      say "mark" [("place", place), ("kind", kind), ("name", toJson (if ours c then owner env c else c)),
        ("ours", ours c), ("via", toJson (owner env via))]
