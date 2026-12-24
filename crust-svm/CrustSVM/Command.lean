import CrustSVM.Frontend.Elab
import CrustSVM.Idl
import CrustSVM.Wp
import Lean

/-!
# `crust_file` and `crust_verify`

`crust_file "vault.crust"` parses and elaborates a Crust program *inside Lean* and defines, for a
program named `vault`:

* `vault.program : Core.Program`, the value `crust-svm build` compiles, and `vault.specs`;
* for every clause, `vault.<instruction>.<clause> : Prop`, its proof obligation.

`crust_verify vault` proves every obligation with `crust_auto`, except those for which a theorem
`vault.<instruction>.<clause>.proof` has already been given, and then derives
`vault.verified : Verified vault.program vault.specs`. Kernel-checked; no `sorry`, no
`native_decide`: the axioms are audited.
-/

open Lean Elab Command Meta

deriving instance ToExpr for CrustSVM.Core.ArithOp
deriving instance ToExpr for CrustSVM.Core.RelOp
deriving instance ToExpr for CrustSVM.Core.Expr
deriving instance ToExpr for CrustSVM.Core.Stmt
deriving instance ToExpr for CrustSVM.Core.Handler
deriving instance ToExpr for CrustSVM.Core.Program
deriving instance ToExpr for CrustSVM.Term
deriving instance ToExpr for CrustSVM.Fml
deriving instance ToExpr for CrustSVM.Clause
deriving instance ToExpr for CrustSVM.HandlerSpec

namespace CrustSVM

open CrustSVM.Core

/-! ## Assembling `Verified` from clause proofs -/

theorem HandlerVerified.nil {h : Handler} {as} : HandlerVerified h ⟨as, []⟩ :=
  fun _ hc => by simp at hc

theorem HandlerVerified.cons {h : Handler} {as c cs} (h1 : Obligation h.body as c.fml)
    (h2 : HandlerVerified h ⟨as, cs⟩) : HandlerVerified h ⟨as, c :: cs⟩ := by
  intro c' hc
  rcases List.mem_cons.mp hc with rfl | hc
  · exact h1
  · exact h2 c' hc

theorem Verified.nil {n} : Verified ⟨n, []⟩ [] := fun _ h => by simp at h

theorem Verified.cons {n h hs s ss} (h1 : HandlerVerified h s) (h2 : Verified ⟨n, hs⟩ ss) :
    Verified ⟨n, h :: hs⟩ (s :: ss) := by
  intro x hx
  rcases List.mem_cons.mp hx with rfl | hx
  · exact h1
  · exact h2 x hx

/-- Programs loaded by `crust_file` in the current file. -/
initialize crustPrograms : EnvExtension (List (Name × String × Frontend.Output)) ←
  registerEnvExtension (pure [])

private def define {α} [ToExpr α] (n : Name) (v : α) : CommandElabM Unit := liftCoreM do
  addDecl <| .defnDecl {
    name := n, levelParams := [], type := toTypeExpr α, value := toExpr v
    hints := .abbrev, safety := .safe }
  setReducibleAttribute n

/-- Load a Crust source file. See the module documentation. -/
syntax (name := crustFile) "crust_file " str : command

@[command_elab crustFile] def elabCrustFile : CommandElab := fun stx => do
  let path := stx[1].isStrLit?.getD ""
  let here := (System.FilePath.mk (← getFileName)).parent.getD "."
  let file : System.FilePath := if (System.FilePath.mk path).isAbsolute then path else here / path
  let src ← try IO.FS.readFile file catch _ => throwErrorAt stx[1] "cannot read {file}"
  match Frontend.compileSource src with
  | .error d => throwErrorAt stx[1] (d.render file.toString "error")
  | .ok out =>
    let ns := Name.mkSimple out.program.name
    if (← getEnv).contains (ns ++ `program) then throwErrorAt stx[1] "`{ns}` is already loaded"
    define (ns ++ `program) out.program
    define (ns ++ `specs) out.specs
    for i in out.instrs do
      let base := ns ++ Name.mkSimple i.handler.name
      define (base ++ `body) i.handler.body
      define (base ++ `assumes) i.spec.assumes
      for c in i.spec.ensures do
        let n := base ++ Name.mkSimple c.name
        define (n ++ `goal) c.fml
        liftCoreM do
          addDecl <| .defnDecl {
            name := n, levelParams := [], type := .sort .zero
            value := mkApp3 (mkConst ``Obligation) (mkConst (base ++ `body))
              (mkConst (base ++ `assumes)) (mkConst (n ++ `goal))
            hints := .abbrev, safety := .safe }
          setReducibleAttribute n
    modifyEnv (crustPrograms.modifyState · ((ns, file.toString, out) :: ·))

/-- Unfold the definitions `crust_file` made for the obligation `n`, then run `crust_wp`. -/
syntax "crust_unfold " ident : tactic
macro_rules
  | `(tactic| crust_unfold $n:ident) => do
    let nm := n.getId
    let base := nm.getPrefix
    let b := mkIdent (base ++ `body)
    let a := mkIdent (base ++ `assumes)
    let g := mkIdent (nm ++ `goal)
    `(tactic| (unfold $n:ident $b:ident $a:ident $g:ident; crust_wp))

def allowedAxioms : List Name := [``propext, ``Classical.choice, ``Quot.sound]

/-- Whether `n` was proved without `sorry` or unexpected axioms. -/
private def soundlyProved (n : Name) : CommandElabM Bool := do
  unless (← getEnv).contains n do return false
  let axs ← liftCoreM (collectAxioms n)
  return axs.all allowedAxioms.contains

/-- Prove everything `crust_file` stated about a program. -/
syntax (name := crustVerify) "crust_verify " ident : command

@[command_elab crustVerify] def elabCrustVerify : CommandElab := fun stx => do
  let ns := stx[1].getId
  let some (file, out) := (crustPrograms.getState (← getEnv)).lookup ns
    | throwErrorAt stx[1] "no program `{ns}`; load it with `crust_file \"...\"` first"
  let mut count := 0
  let mut allOk := true
  for i in out.instrs do
    for (c, p) in i.spec.ensures.zip i.clausePos do
      let n := ns ++ Name.mkSimple i.handler.name ++ Name.mkSimple c.name
      let pf := n ++ `proof
      let manual := (← getEnv).contains pf
      let mut detail := ""
      if manual then
        let ty := ((← getEnv).find? pf).map (·.type)
        let ok ← liftTermElabM do
          match ty with | some t => isDefEq t (mkConst n) | none => pure false
        unless ok do throwErrorAt stx[1] "`{pf}` does not have type `{n}`"
      else
        let saved := (← get).messages
        modify fun s => { s with messages := {} }
        withScope (fun sc => { sc with opts := (maxRecDepth.set (Lean.maxHeartbeats.set sc.opts 4000000) 8000) }) do
          elabCommand (← `(command| theorem $(mkIdent (rootNamespace ++ pf)) : $(mkIdent n) := by
            crust_unfold $(mkIdent n)
            crust_finish))
        for m in (← get).messages.toList do
          if m.severity == .error then detail := detail ++ "\n" ++ Idl.explainGoal i (← m.data.toString)
        modify fun s => { s with messages := saved }
      let ok ← soundlyProved pf
      count := count + 1
      unless ok do
        allOk := false
        logErrorAt stx[1] m!"{file}:{p.line}:{p.col}: could not prove `{i.handler.name}.{c.name}`{detail}"
  if allOk then
    let mut term ← `(CrustSVM.Verified.nil)
    for i in out.instrs.reverse do
      let mut cl ← `(CrustSVM.HandlerVerified.nil)
      for c in i.spec.ensures.reverse do
        let pf := mkIdent (ns ++ Name.mkSimple i.handler.name ++ Name.mkSimple c.name ++ `proof)
        cl ← `(CrustSVM.HandlerVerified.cons $pf $cl)
      term ← `(CrustSVM.Verified.cons $cl $term)
    let v := ns ++ `verified
    elabCommand (← `(command| theorem $(mkIdent (rootNamespace ++ v)) :
      CrustSVM.Verified $(mkIdent (ns ++ `program)) $(mkIdent (ns ++ `specs)) := $term))
    unless ← soundlyProved v do throwErrorAt stx[1] "`{v}` failed the axiom audit"
    logInfoAt stx[1] m!"{ns}: {count} obligation(s) proved; `{v}` holds"

end CrustSVM
