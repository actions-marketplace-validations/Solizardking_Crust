import Lean
import Mathlib
/-! Each line marked A or B is kept in one of two builds. Names that begin with "bad" change their meaning, the others do not. -/

def badNumber (x : Nat) : Nat := x + 1 -- A
def badNumber (x : Nat) : Nat := x + 2 -- B
def badBranch : Option Nat → Nat | none => 0 | some x => x -- A
def badBranch : Option Nat → Nat | none => 1 | some x => x -- B
def badPattern : Nat → Nat | 3 => 0 | x => x -- A
def badPattern : Nat → Nat | 4 => 0 | x => x -- B
def badRecursion : List Nat → Nat | [] => 0 | x :: l => x + badRecursion l -- A
def badRecursion : List Nat → Nat | [] => 0 | x :: l => x * badRecursion l -- B
def badFounded (n : Nat) : Nat := if h : n = 0 then 0 else badFounded (n / 2) + 1 decreasing_by omega -- A
def badFounded (n : Nat) : Nat := if h : n = 0 then 0 else badFounded (n / 3) + 1 decreasing_by omega -- B
def badFixpoint (n : Nat) : Option Nat := if n = 0 then some 0 else badFixpoint (n + 1) partial_fixpoint -- A
def badFixpoint (n : Nat) : Option Nat := if n = 1 then some 0 else badFixpoint (n + 1) partial_fixpoint -- B
def badSubtype : {n : Nat // n < 5} := ⟨1, by omega⟩ -- A
def badSubtype : {n : Nat // n < 5} := ⟨2, by omega⟩ -- B
def badProposition (n : Nat) : Prop := n < 5 -- A
def badProposition (n : Nat) : Prop := n ≤ 5 -- B
def badDefault (n : Nat := 1) : Nat := n -- A
def badDefault (n : Nat := 2) : Nat := n -- B
def badCondition (n : Nat) (_ : n < 5 := by decide) : Nat := n -- A
def badCondition (n : Nat) (_ : n < 6 := by decide) : Nat := n -- B
private def badPrivate : Nat := 1 -- A
private def badPrivate : Nat := 2 -- B
def badName._print : Option Nat := some 1 -- A
def badName._print : Option Nat := none -- B
structure BadFieldDefault where x : Nat := 1 -- A
structure BadFieldDefault where x : Nat := 2 -- B
axiom badNewAxiom._x : False -- B
def badOperation (x : Nat) : Nat := @Mul.mul _ Ring.toMul x x
def usesOutside (x : Nat) : Nat × BadOutsideType := (badOutside x, default)
def badInner (n : Nat) : Nat := go n where go (n : Nat) := n + 1 -- A
def badInner (n : Nat) : Nat := go n where go (n : Nat) := n + 2 -- B
inductive BadOrder | x | y -- A
inductive BadOrder | y | x -- B
structure BadField where x : Nat -- A
structure BadField where x : Int -- B
instance badInstance : Inhabited (Fin 3) := ⟨0⟩ -- A
instance badInstance : Inhabited (Fin 3) := ⟨1⟩ -- B
opaque badOpaque : Nat -- A
opaque badOpaque : Int -- B
axiom badKind : Type -- A
def badKind : Type := Nat -- B
theorem badStatement (n : Nat) : n ≤ n + 1 := by omega -- A
theorem badStatement (n : Nat) : n ≤ n + 2 := by omega -- B
def badGone : Nat := 1 -- A
def badNew : Nat := 1 -- B
def badTactic : Nat := 1 -- A
def badTactic : Nat := (Lean.Expr.bvar 2).looseBVarRange -- B

def goodOperation (x : Nat) : Nat := @Add.add _ Ring.toAdd x x
def goodProof : {n : Nat // n < 5} := ⟨1, by omega⟩ -- A
def goodProof : {n : Nat // n < 5} := ⟨1, by decide⟩ -- B
def goodTactic (n : Nat) (_ : n < 5 := by decide) : Nat := n -- A
def goodTactic (n : Nat) (_ : n < 5 := by omega) : Nat := n -- B
def goodMatch : Option Nat → Nat | none => 0 | some x => x -- A
def goodMatch : Option Nat → Nat | some x => x | none => 0 -- B
def goodRecursion : List Nat → Nat | [] => 0 | x :: l => x + goodRecursion l
def goodFounded (n : Nat) : Nat := if h : n = 0 then 0 else goodFounded (n / 2) + 1 decreasing_by omega
def goodFixpoint (n : Nat) : Option Nat := if n = 0 then some 0 else goodFixpoint (n + 1) partial_fixpoint
theorem goodStatement (n : Nat) : n ≤ n + 1 := by omega -- A
theorem goodStatement (n : Nat) : n ≤ n + 1 := Nat.le_succ n -- B
