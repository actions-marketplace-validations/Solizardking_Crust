import Std

namespace Crust.SyntheticConservation

-- Natural-number model of the pure accounting relation only.
def conserved (before paid remaining : Nat) : Prop :=
  paid ≤ before ∧ remaining = before - paid

theorem conserved_iff_sum (before paid remaining : Nat) :
    conserved before paid remaining ↔ before = paid + remaining := by
  unfold conserved
  omega

theorem reject_overdraw (before paid remaining : Nat) (h : before < paid) :
    ¬ conserved before paid remaining := by
  unfold conserved
  omega

theorem zero_payment (before remaining : Nat) :
    conserved before 0 remaining ↔ before = remaining := by
  unfold conserved
  omega

#print axioms conserved_iff_sum
#print axioms reject_overdraw
#print axioms zero_payment

end Crust.SyntheticConservation
