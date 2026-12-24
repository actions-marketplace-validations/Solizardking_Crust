import CrustSVM.Command

/-!
# Running the proofs from the command line

`prove` runs the Lean frontend in-process on `<stem>.proof.lean` if it exists, or on a two-line
default otherwise, and then inspects the resulting environment. Success is judged from the
environment, not from messages: `<program>.verified` must exist, state `Verified` for exactly the
Core program and specs this process compiled, and depend only on Lean's three standard axioms.
-/

open Lean Elab

namespace CrustSVM.Prover

open CrustSVM.Frontend

structure Result where
  instr  : String
  clause : String
  pos    : Pos
  proved : Bool
  deriving Inhabited

structure Outcome where
  results  : List Result
  /-- `verified` is present, about this program, and passes the axiom audit. -/
  verified : Bool
  messages : List String
  proofFile : Option String

/-- The Lean toolchain this file was compiled with. -/
elab "builtin_sysroot%" : term => return mkStrLit (← findSysroot).toString

/-- Using whatever `lean` is on the caller's path could load another version's library, so prefer
    the toolchain this program was built with. -/
def sysroot : IO System.FilePath := do
  let built : System.FilePath := builtin_sysroot%
  if ← (built / "lib" / "lean").isDir then return built else findSysroot

/-- Library directories of this checkout, found relative to the executable. -/
def libDirs : IO (List System.FilePath) := do
  let some build := (← IO.appPath).parent.bind (·.parent) | return []
  let some lake := build.parent | return []
  let mut dirs := [build / "lib" / "lean"]
  let pkgs := lake / "packages"
  if ← pkgs.isDir then
    for e in ← pkgs.readDir do
      for d in [e.path / ".lake" / "build" / "lib" / "lean",
                e.path / "Iris" / ".lake" / "build" / "lib" / "lean"] do
        if ← d.isDir then dirs := dirs ++ [d]
  return dirs

private def axiomsOk (env : Environment) (n : Name) : IO Bool := do
  let (axs, _) ← (collectAxioms n : CoreM _).toIO { fileName := "", fileMap := default } { env }
  return axs.all allowedAxioms.contains

unsafe def proveUnsafe (file : System.FilePath) (out : Output) : IO Outcome := do
  enableInitializersExecution
  initSearchPath (← sysroot) (← libDirs)
  let proofFile := file.withExtension "proof.lean"
  let custom ← proofFile.pathExists
  let abs ← IO.FS.realPath file
  let ns := Name.mkSimple out.program.name
  let text ← if custom then IO.FS.readFile proofFile
    else pure s!"import CrustSVM\ncrust_file {(repr abs.toString).pretty}\ncrust_verify {out.program.name}\n"
  let name ← if custom then (·.toString) <$> IO.FS.realPath proofFile else pure "<crust-svm>"
  let ictx := Parser.mkInputContext text name
  let (header, pstate, msgs) ← Parser.parseHeader ictx
  let (env, msgs) ← processHeader header {} msgs ictx
  let mut log : List String := []
  if msgs.hasErrors then
    for m in msgs.toList do log := log ++ [← m.toString]
    return ⟨[], false, log, none⟩
  let st ← IO.processCommands ictx pstate (Command.mkState env msgs {})
  let env := st.commandState.env
  for m in st.commandState.messages.toList do
    if m.severity != .information then log := log ++ [(← m.data.toString).trimAscii.toString]
  let sameValue (n : Name) (e : Lean.Expr) : Bool :=
    match env.find? n with | some (.defnInfo d) => d.value == e | _ => false
  let sameProgram := sameValue (ns ++ `program) (toExpr out.program) &&
    sameValue (ns ++ `specs) (toExpr out.specs)
  if !sameProgram then log := log ++ [s!"the proof file did not load {file}"]
  let mut results := []
  for i in out.instrs do
    for (c, p) in i.spec.ensures.zip i.clausePos do
      let n := ns ++ Name.mkSimple i.handler.name ++ Name.mkSimple c.name ++ `proof
      results := results ++ [⟨i.handler.name, c.name, p, sameProgram && env.contains n && (← axiomsOk env n)⟩]
  let v := ns ++ `verified
  let expected := mkApp2 (mkConst ``Verified) (mkConst (ns ++ `program)) (mkConst (ns ++ `specs))
  let verified ← match env.find? v with
    | some (.thmInfo t) =>
      pure (t.type == expected && sameProgram && (← axiomsOk env v))
    | _ => pure false
  return ⟨results, verified, log, if custom then some proofFile.toString else none⟩

@[implemented_by proveUnsafe]
opaque prove (file : System.FilePath) (out : Output) : IO Outcome

end CrustSVM.Prover
