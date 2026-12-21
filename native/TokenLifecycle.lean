/- Abstract aggregate model. The executable and Solana transaction runtime are not proved here. -/
namespace Crust.TokenLifecycle

structure Ledger where
  supply : Nat
  left : Nat
  right : Nat
  cap : Nat

def valid (s : Ledger) : Prop := s.supply = s.left + s.right ∧ s.supply ≤ s.cap

def fresh (cap : Nat) : Ledger := ⟨0, 0, 0, cap⟩

theorem fresh_valid (cap : Nat) : valid (fresh cap) := by simp [fresh, valid]

theorem mint_valid {s : Ledger} {n : Nat} (hs : valid s) (hc : s.supply + n ≤ s.cap) :
    valid {s with supply := s.supply + n, left := s.left + n} := by
  obtain ⟨h, _⟩ := hs
  refine ⟨?_, hc⟩
  dsimp
  omega

theorem transfer_valid {s : Ledger} {n : Nat} (hs : valid s) (hn : n ≤ s.left) :
    valid {s with left := s.left - n, right := s.right + n} := by
  obtain ⟨h, hc⟩ := hs
  refine ⟨?_, hc⟩
  dsimp
  omega

theorem burn_valid {s : Ledger} {n : Nat} (hs : valid s) (hn : n ≤ s.right) :
    valid {s with supply := s.supply - n, right := s.right - n} := by
  obtain ⟨h, hc⟩ := hs
  constructor <;> dsimp <;> omega

#print axioms fresh_valid
#print axioms mint_valid
#print axioms transfer_valid
#print axioms burn_valid
end Crust.TokenLifecycle
