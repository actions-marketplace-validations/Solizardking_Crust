import Lean
/-!
Like leanchecker, but for a set of modules rather than one: imports what they import from outside the set, and
adds each of their declarations again through Lean's kernel. replay.py writes "load MODULE…" to standard input.
Exit code 3 means the set has to be divided.
-/
open Lean

/-- The compiled module with its private part, if it has one. -/
unsafe def whole (m : Name) : IO ModuleData := do
  let file ← findOLean m
  let more ← #[OLeanLevel.server, .private].filterM (·.adjustFileName file |>.pathExists)
  let parts ← readModuleDataParts (#[file] ++ more.map (·.adjustFileName file))
  let some (data, _) := parts.back? | throw (.userError s!"cannot read {m}")
  return data

/-- The modules at and under `m`. -/
partial def under (imports : NameMap (Array Import)) (m : Name) (seen : NameHashSet := {}) : NameHashSet :=
  if seen.contains m then seen
  else ((imports.find? m).getD #[]).foldl (fun seen i => under imports i.module seen) (seen.insert m)

unsafe def main : IO UInt32 := do
  initSearchPath (← findSysroot)
  let modules := ((← (← IO.getStdin).getLine).dropEnd 1).toString.splitOn " " |>.tail.map String.toName
  let members := modules.zip (← modules.mapM whole)
  let outside := (members.toArray.flatMap (·.2.imports)).filter (!modules.contains ·.module)
  let env ← try importModules (outside.map ({ module := ·.module })) {} catch e =>
    if modules.length > 1 then return 3 else throw e
  if modules.any env.header.moduleNames.contains then return 3

  let mut constants : Std.HashMap Name ConstantInfo := {}
  let mut homes : Std.HashMap Name (List Name) := {}
  for (m, data) in members do for c in data.constants do
    homes := homes.insert c.name (m :: homes.getD c.name [])
    match env.find? c.name <|> constants[c.name]?, c with
    | none, _ => constants := constants.insert c.name c
    -- Lean derives some lemmas on demand, so two modules may hold one. The second proof gets a name of its own.
    | some (.thmInfo w), .thmInfo v =>
      if v.type != w.type || v.levelParams != w.levelParams then return 3
      let name := .num (c.name ++ `twin) constants.size
      constants := constants.insert name (.thmInfo { v with name, all := [name] })
    | _, _ => return 3

  -- A member may name only what it imports. Alone, it finds nothing else in the environment.
  if modules.length > 1 then
    let all := env.header.moduleNames.zip env.header.moduleData ++ members
    let imports := all.foldl (fun map (m, data) => map.insert m data.imports) {}
    for (m, data) in members do
      let seen := under imports m
      let named := data.constants.foldl (fun s c => s.insertMany c.getUsedConstantsAsSet) ({} : NameHashSet)
      for c in named.toArray do
        let home := (env.getModuleIdxFor? c).map (env.header.modules[·.toNat]!.module)
        unless (home.toList ++ homes.getD c []).any seen.contains do return 3
  discard <| env.replay constants
  return 0
