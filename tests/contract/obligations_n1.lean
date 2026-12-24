open Crust.EscrowN1 in
theorem release_released_rejects (s : State) (c d t : Nat)
    (he : (s.m_deals d).f_exists = true) (h : (s.m_deals d).f_status = 3) :
    release s c d t = Except.error "ERR_INVALID_STATUS" := by
  simp [release, he, h, bind, Except.bind]

open Crust.EscrowN1 in
theorem reclaim_needs_payer (s : State) (c d : Nat)
    (he : (s.m_deals d).f_exists = true) (hs : (s.m_deals d).f_status = 1)
    (hc : c ≠ (s.m_deals d).f_payer) :
    reclaim s c d = Except.error "ERR_UNAUTHORIZED_CALLER" := by
  simp [reclaim, he, hs, hc, bind, Except.bind]

#print axioms release_released_rejects
#print axioms reclaim_needs_payer
