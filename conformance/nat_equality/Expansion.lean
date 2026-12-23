import Std

namespace Crust.NatEqualityM1

inductive Expr where
  | lit (n : Nat)
  | var (name : String)
  | add (a b : Expr)
  | mul (a b : Expr)

abbrev Assignment := String → Nat
abbrev Monomial := Nat × List String
abbrev Polynomial := List Monomial

def eval (ρ : Assignment) : Expr → Nat
  | .lit n => n
  | .var x => ρ x
  | .add a b => eval ρ a + eval ρ b
  | .mul a b => eval ρ a * eval ρ b

def varsValue (ρ : Assignment) : List String → Nat
  | [] => 1
  | x :: xs => ρ x * varsValue ρ xs

def termValue (ρ : Assignment) (m : Monomial) : Nat :=
  m.1 * varsValue ρ m.2

def polyValue (ρ : Assignment) : Polynomial → Nat
  | [] => 0
  | m :: ms => termValue ρ m + polyValue ρ ms

def termMul (a b : Monomial) : Monomial :=
  (a.1 * b.1, a.2 ++ b.2)

def mulRow (a : Monomial) : Polynomial → Polynomial
  | [] => []
  | b :: bs => termMul a b :: mulRow a bs

def polyMul : Polynomial → Polynomial → Polynomial
  | [], _ => []
  | a :: as, bs => mulRow a bs ++ polyMul as bs

def expand : Expr → Polynomial
  | .lit n => [(n, [])]
  | .var x => [(1, [x])]
  | .add a b => expand a ++ expand b
  | .mul a b => polyMul (expand a) (expand b)

theorem vars_append (ρ : Assignment) (xs ys : List String) :
    varsValue ρ (xs ++ ys) = varsValue ρ xs * varsValue ρ ys := by
  induction xs with
  | nil => simp [varsValue]
  | cons x xs ih => simp [varsValue, ih, Nat.mul_assoc]

theorem term_mul (ρ : Assignment) (a b : Monomial) :
    termValue ρ (termMul a b) = termValue ρ a * termValue ρ b := by
  simp [termValue, termMul, vars_append]
  ac_rfl

theorem poly_append (ρ : Assignment) (xs ys : Polynomial) :
    polyValue ρ (xs ++ ys) = polyValue ρ xs + polyValue ρ ys := by
  induction xs with
  | nil => simp [polyValue]
  | cons x xs ih => simp [polyValue, ih, Nat.add_assoc]

theorem row_sound (ρ : Assignment) (a : Monomial) (bs : Polynomial) :
    polyValue ρ (mulRow a bs) = termValue ρ a * polyValue ρ bs := by
  induction bs with
  | nil => simp [mulRow, polyValue]
  | cons b bs ih => simp [mulRow, polyValue, term_mul, ih, Nat.mul_add]

theorem poly_mul_sound (ρ : Assignment) (as bs : Polynomial) :
    polyValue ρ (polyMul as bs) = polyValue ρ as * polyValue ρ bs := by
  induction as with
  | nil => simp [polyMul, polyValue]
  | cons a rest ih => simp [polyMul, poly_append, row_sound, ih, polyValue, Nat.add_mul]

theorem expand_sound (ρ : Assignment) (e : Expr) :
    polyValue ρ (expand e) = eval ρ e := by
  induction e with
  | lit n => simp [expand, polyValue, termValue, varsValue, eval]
  | var x => simp [expand, polyValue, termValue, varsValue, eval]
  | add a b ha hb => simp [expand, poly_append, ha, hb, eval]
  | mul a b ha hb => simp [expand, poly_mul_sound, ha, hb, eval]

theorem equal_expansions_sound (a b : Expr) (h : expand a = expand b) :
    ∀ ρ : Assignment, eval ρ a = eval ρ b := by
  intro ρ
  rw [← expand_sound ρ a, ← expand_sound ρ b, h]

#print axioms expand_sound
#print axioms equal_expansions_sound

-- Insertion by key, accumulating coefficients for identical variable lists.
-- Variable ordering itself is a separate step, not covered here.
def mergeTerm (m : Monomial) : Polynomial → Polynomial
  | [] => [m]
  | n :: ns =>
    if m.2 = n.2 then (m.1 + n.1, n.2) :: ns
    else n :: mergeTerm m ns

def combine : Polynomial → Polynomial
  | [] => []
  | m :: ms => mergeTerm m (combine ms)

theorem mergeTerm_sound (ρ : Assignment) (m : Monomial) (p : Polynomial) :
    polyValue ρ (mergeTerm m p) = termValue ρ m + polyValue ρ p := by
  induction p with
  | nil => simp [mergeTerm, polyValue]
  | cons n ns ih =>
    by_cases h : m.2 = n.2
    · simp [mergeTerm, h, polyValue, termValue, Nat.add_mul, Nat.add_assoc]
    · simp [mergeTerm, h, polyValue, ih]
      ac_rfl

theorem combine_sound (ρ : Assignment) (p : Polynomial) :
    polyValue ρ (combine p) = polyValue ρ p := by
  induction p with
  | nil => rfl
  | cons m ms ih => simp [combine, mergeTerm_sound, polyValue, ih]

theorem equal_combined_expansions_sound (a b : Expr)
    (h : combine (expand a) = combine (expand b)) :
    ∀ ρ : Assignment, eval ρ a = eval ρ b := by
  intro ρ
  calc
    eval ρ a = polyValue ρ (expand a) := (expand_sound ρ a).symm
    _ = polyValue ρ (combine (expand a)) := (combine_sound ρ _).symm
    _ = polyValue ρ (combine (expand b)) := congrArg (polyValue ρ) h
    _ = polyValue ρ (expand b) := combine_sound ρ _
    _ = eval ρ b := expand_sound ρ b

#print axioms combine_sound
#print axioms equal_combined_expansions_sound

end Crust.NatEqualityM1
