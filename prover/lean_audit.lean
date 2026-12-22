/- Trusted reader for `prover/lean_audit.py`: reports, for each named theorem of a
   compiled module, its statement and the axioms its proof rests on.

   Run as `lean --run lean_audit.lean MODULE THEOREM...` with LEAN_PATH naming the
   directory of MODULE.olean. The module's data is loaded, but none of its code is
   run: `importModules` leaves extension initialisers off (`loadExts := false`), so
   macros, elaborators and `#eval`s of the audited file cannot affect this output. -/
import Lean
open Lean

def report (env : Environment) (module : Name) (name : Name) : IO Json := do
  let some info := env.find? name
    | return Json.mkObj [("name", toJson name.toString), ("found", false)]
  let own := env.getModuleIdxFor? name == env.getModuleIdx? module
  let isTheorem := match info with | .thmInfo _ => true | _ => false
  let ((axioms, type), _) ← (do
      let axioms ← collectAxioms name
      let type ← (Meta.ppExpr info.type).run'
      return (axioms, type.pretty 100) : CoreM _).toIO
    { fileName := "<audit>", fileMap := default } { env }
  return Json.mkObj [
    ("name", toJson name.toString), ("found", true), ("own", own), ("theorem", isTheorem),
    ("statement", type), ("axioms", toJson (axioms.map toString |>.qsort (· < ·)))]

def main (args : List String) : IO UInt32 := do
  let module :: names := args | throw <| IO.userError "usage: lean_audit MODULE THEOREM..."
  initSearchPath (← findSysroot)
  let module := module.toName
  let env ← importModules #[{ module := `Init }, { module }] {}
  let out ← names.mapM fun n => report env module n.toName
  IO.println (Json.arr out.toArray).compress
  return 0
