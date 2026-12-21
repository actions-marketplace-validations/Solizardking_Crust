import Std

namespace Crust.WalletArithmetic

def denom : Nat := 10000

def splitLimit (soft bps : Nat) : Nat :=
  soft / denom * bps + (soft % denom * bps) / denom

def specLimit (soft bps : Nat) : Nat := soft * bps / denom

theorem splitLimit_eq_spec (soft bps : Nat) :
    splitLimit soft bps = specLimit soft bps := by
  have hsplit := Nat.div_add_mod soft denom
  have hsoft : soft = soft / denom * denom + soft % denom := by
    calc
      soft = denom * (soft / denom) + soft % denom := hsplit.symm
      _ = _ := by rw [Nat.mul_comm denom (soft / denom)]
  have hprod : soft * bps = soft / denom * bps * denom + soft % denom * bps := by
    calc
      soft * bps = (soft / denom * denom + soft % denom) * bps :=
        congrArg (fun n => n * bps) hsoft
      _ = _ := by
        rw [Nat.add_mul, Nat.mul_right_comm (soft / denom) denom bps]
  unfold splitLimit specLimit
  rw [hprod, Nat.add_comm (soft / denom * bps * denom), Nat.add_mul_div_right]
  exact Nat.add_comm _ _
  decide

theorem splitLimit_bounded (soft bps : Nat) (hb : bps ≤ denom) :
    splitLimit soft bps ≤ soft := by
  rw [splitLimit_eq_spec]
  unfold specLimit
  have h := Nat.div_le_div_right (c := denom) (Nat.mul_le_mul_left soft hb)
  simpa [denom] using h

theorem wallet_left (limit paid : Nat) :
    (if paid < limit then limit - paid else 0) = limit - paid := by
  split <;> omega

#print axioms splitLimit_eq_spec
#print axioms splitLimit_bounded
#print axioms wallet_left

end Crust.WalletArithmetic
