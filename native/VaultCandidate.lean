/- Abstract vault transition. CPI refinement, ownership, and rollback are runtime assumptions.
   This file does not decode or certify the caller ELF. -/
namespace Crust.VaultCandidate

def limit : Nat := 18446744073709551615

structure State where
  counter : Nat
  source : Nat
  recipient : Nat
  nonce : Nat
deriving DecidableEq

def initState (authorized : Bool) (s : State) : Option State :=
  if authorized = true ∧ s.counter = 0 then some {s with counter := 1} else none

def payout (authorized cpi : Bool) (amount expected : Nat) (s : State) : Option State :=
  if authorized = true ∧ cpi = true ∧ 0 < s.counter ∧ s.counter < limit ∧
      expected = s.nonce ∧ s.nonce < limit ∧ 0 < amount ∧ amount ≤ s.source ∧
      s.recipient + amount ≤ limit then
    some ⟨s.counter+1, s.source-amount, s.recipient+amount, s.nonce+1⟩
  else none

def commit (before : State) (attempt : Option State) : State :=
  attempt.getD before

theorem init_once {a s t} (h : initState a s = some t) :
    t.counter = 1 ∧ initState a t = none := by
  unfold initState at h
  split at h
  · cases h
    simp [initState]
  · contradiction

theorem payout_success {a c n e s t} (h : payout a c n e s = some t) :
    a = true ∧ c = true ∧ t.source + t.recipient = s.source + s.recipient ∧
    t.nonce = s.nonce + 1 ∧ t.counter = s.counter + 1 ∧
    t.recipient ≤ limit ∧ t.nonce ≤ limit ∧ t.counter ≤ limit := by
  unfold payout at h
  split at h
  next hp =>
    cases h
    obtain ⟨ha, hc, _, hcounter, _, hnonce, _, hsrc, hdest⟩ := hp
    refine ⟨ha, hc, ?_, rfl, rfl, hdest, ?_, ?_⟩ <;> dsimp <;> omega
  next => contradiction

theorem failed_cpi_no_commit (a n e s) :
    commit s (payout a false n e s) = s := by
  simp [commit, payout]

theorem unauthorized_no_commit (c n e s) :
    commit s (payout false c n e s) = s := by
  simp [commit, payout]

theorem stale_nonce_no_commit (a c n e s) (h : e ≠ s.nonce) :
    commit s (payout a c n e s) = s := by
  simp [commit, payout, h]

#print axioms init_once
#print axioms payout_success
#print axioms failed_cpi_no_commit
#print axioms unauthorized_no_commit
#print axioms stale_nonce_no_commit
end Crust.VaultCandidate
