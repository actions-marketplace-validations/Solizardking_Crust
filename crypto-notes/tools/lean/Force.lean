import Lean
/-!
`force TEXT FILE MODULE OLD NEW SETUP OPTION=VALUE…` compiles TEXT as if it stood in FILE and writes the compiled
file NEW even when there are errors. Because Lean puts `sorry` in the place of a failed proof, the modules that
import this one can still be compiled. SETUP is Lake's setup file of the module, if there is one. The program prints
Lean's messages as JSON, the declarations with their lines, the `csimp` theorems whose proof has failed, and the
constants whose type or value differs from that in the compiled file OLD.

`force` alone reads paths of compiled modules, and prints, constant by constant, which of their constants occur in
its type and in its value.
-/
open Lean Elab

def constants (olean : String) : IO (Array ConstantInfo) := do
  let parts : Array System.FilePath := #[olean, olean ++ ".server", olean ++ ".private"]
  return (← readModuleDataParts (← parts.filterM (·.pathExists))).back?.elim #[] (·.1.constants)

def proves (c : ConstantInfo) : Bool := c.isTheorem || c.isAxiom

/-- Under the constant lies a failed proof, either `sorry` or the axiom that Lean keeps for a theorem the kernel rejects. -/
partial def unproved (env : Environment) (c : Name) : StateM NameSet Bool := do
  if (← get).contains c then return false
  modify (·.insert c)
  let some info := env.find? c | return false
  if info.isAxiom then return ![``propext, ``Classical.choice, ``Quot.sound].contains c
  info.getUsedConstantsAsSet.toArray.anyM (unproved env)

def uses : IO Unit := do
  let files ← (← (← IO.getStdin).lines).mapM fun f => return (f, ← constants f)
  let known := files.foldl (fun s (_, cs) => cs.foldl (·.insert ·.name) s) ({} : NameHashSet)
  let names (a : Array Name) := " ".intercalate ((a.filter known.contains).toList.map toString)
  for (file, cs) in files do for c in cs do
    let value := match c with
      | .inductInfo v => v.ctors.toArray
      | c => (c.value? true).elim #[] (·.getUsedConstants)
    IO.println s!"{file}\t{c.name}\t{proves c}\t{names c.type.getUsedConstants}\t{names value}"

/-- Prints the messages as `lean --json` does. -/
def say (log : MessageLog) : IO Unit := do
  for m in log.toList do
    unless m.isSilent do IO.println (← m.toJson).compress

/-- Elaborates `text` under the name `file`, prints the messages, and returns the environment in spite of errors. -/
def compile (text file : String) (module : Name) (setup : String) (options : List String) : IO (Option Environment) := do
  let lake : ModuleSetup ←
    if setup.endsWith ".json" && (← System.FilePath.pathExists setup) then ModuleSetup.load setup else pure { name := module }
  lake.dynlibs.forM loadDynlib
  let mut opts := lake.options.toOptions
  for o in options do
    let name :: value := o.splitOn "=" | continue
    opts := opts.set name.toName ("=".intercalate value)
  opts := internal.cmdlineSnapshots.set (async.setIfNotSet opts true) true
  let input := Parser.mkInputContext (← IO.FS.readFile text) file
  let (header, parser, log) ← Parser.parseHeader input
  if log.hasErrors then say log; return none
  let header : HeaderSyntax := header
  let known ← Language.Lean.reparseOptions opts <|> pure opts
  let (env, log) ← processHeaderCore header.startPos header.imports (header.isModule || lake.isModule) known log input
    (trustLevel := 1024) (plugins := lake.plugins) (leakEnv := true) (mainModule := module)
    (headerStx? := header)
  say log
  if log.hasErrors then return none
  -- The imports declare options, so all the strings can be read only now.
  opts ← Language.Lean.reparseOptions opts
  -- One command at a time: the part already printed is dropped, and only the last state is asked for.
  let mut command := (← Language.Lean.processCommands input parser (Command.mkState env {} opts)).get
  repeat
    let reports := (Language.toSnapshotTree { command with nextCmdSnap? := none }).getAll
    say (reports.foldl (· ++ ·.diagnostics.msgLog) MessageLog.empty)
    let some next := command.nextCmdSnap? | break
    command := next.get
  let env := command.elabSnap.resultSnap.get.cmdState.env
  Runtime.forget (command, env)
  return env

unsafe def main : List String → IO UInt32
  | text :: file :: module :: old :: new :: setup :: options => do
    initSearchPath (← findSysroot)
    enableInitializersExecution
    let some env ← compile text file module.toName setup options | return 1
    for c in (← mkModuleData env).constants do
      if let some r := declRangeExt.find? (level := .server) env c.name then
        let kind := if proves c && !env.isProjectionFn c.name then "theorem" else "def"
        IO.println s!"declared\t{c.name}\t{kind}\t{r.range.pos.line}\t{r.range.endPos.line}"
      if (Compiler.hasCSimpAttribute env c.name || c.name matches .str _ "denied") && (unproved env c.name).run' {}
          || c.name matches .str _ "denied" && !c.type.isAppOf ``Not then -- a variable of the section has become a premise
        IO.println s!"unproved\t{c.name}"
    for c in ← constants old do
      let same := (env.find? c.name).any fun d => c.type == d.type && (proves c || c.value? true == d.value? true)
      unless same do IO.println s!"changed\t{c.name}"
    writeModule env new
    if (← IO.getEnv "MUTANT_C") == some "1" then
      let c ← (Compiler.LCNF.emitC module.toName).toIO' { fileName := file, fileMap := default } { env }
      IO.FS.writeFile (System.FilePath.withExtension new "c") c
    (← IO.getStdout).flush
    IO.Process.exit 0
  | _ => uses *> pure 0
