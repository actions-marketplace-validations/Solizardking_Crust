import Std

namespace Crust.Payment

-- Abstract natural-number model. The runtime supplies authorization and CPI outcomes.
structure State where
  source : Nat
  destination : Nat
  remaining : Nat
  nonce : Nat

def settle (s : State) (amount : Nat) (authorized childOK : Bool) : State :=
  if authorized = true ∧ childOK = true ∧ 0 < amount ∧ amount ≤ s.source ∧
      amount ≤ s.remaining ∧ s.destination + amount < 2^64 ∧ s.nonce + 1 < 2^64 then
    ⟨s.source - amount, s.destination + amount, s.remaining - amount, s.nonce + 1⟩
  else s

theorem failure_atomic (s : State) (a : Nat) (auth : Bool) :
    settle s a auth false = s := by
  simp [settle]

theorem unauthorized (s : State) (a : Nat) (ok : Bool) :
    settle s a false ok = s := by
  simp [settle]

theorem conservation (s : State) (a : Nat) (auth ok : Bool) :
    (settle s a auth ok).source + (settle s a auth ok).destination =
      s.source + s.destination := by
  unfold settle
  split
  · dsimp
    omega
  · rfl

theorem allowance (s : State) (a : Nat) (auth ok : Bool) :
    (settle s a auth ok).remaining ≤ s.remaining := by
  unfold settle
  split
  · exact Nat.sub_le _ _
  · exact Nat.le_refl _

#print axioms failure_atomic
#print axioms unauthorized
#print axioms conservation
#print axioms allowance
end Crust.Payment
