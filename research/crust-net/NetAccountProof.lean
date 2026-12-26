/-
Crust Net P0 — Lean 4.36.0 model proof of the Crust accounting functions in
`net_account.crust`.

SCOPE: this is a MODEL proof of the arithmetic and resource-budget invariants
of the pure accounting functions only. It is NOT a proof of the Crust compiler
or interpreter, NOT an exact-artifact proof, and NOT HTTP, TLS or
whole-protocol verification. Correspondence between this model and the Crust
source is checked only by finite differential testing (test_net_account.py).

All quantities are natural numbers; u64 inputs are assumed <= U64_MAX where stated.
No Mathlib. No `sorry`.
-/

namespace CrustNet

def U64_MAX : Nat := 18446744073709551615

/-! ### Status classification -/

def classifyStatus (s : Nat) : Nat :=
  if 200 ≤ s ∧ s ≤ 299 then 1
  else if 300 ≤ s ∧ s ≤ 399 then 2
  else if 400 ≤ s ∧ s ≤ 599 then 3
  else 0

theorem status_ok_iff (s : Nat) : classifyStatus s = 1 ↔ 200 ≤ s ∧ s ≤ 299 := by
  unfold classifyStatus
  by_cases h1 : 200 ≤ s ∧ s ≤ 299
  · simp [h1]
  · by_cases h2 : 300 ≤ s ∧ s ≤ 399
    · simp [h1, h2]
    · by_cases h3 : 400 ≤ s ∧ s ≤ 599 <;> simp [h1, h2, h3]

theorem status_redirect_iff (s : Nat) : classifyStatus s = 2 ↔ 300 ≤ s ∧ s ≤ 399 := by
  unfold classifyStatus
  by_cases h1 : 200 ≤ s ∧ s ≤ 299
  · simp [h1]; omega
  · by_cases h2 : 300 ≤ s ∧ s ≤ 399
    · simp [h1, h2]
    · by_cases h3 : 400 ≤ s ∧ s ≤ 599 <;> simp [h1, h2, h3] <;> omega

theorem status_error_iff (s : Nat) : classifyStatus s = 3 ↔ 400 ≤ s ∧ s ≤ 599 := by
  unfold classifyStatus
  by_cases h1 : 200 ≤ s ∧ s ≤ 299
  · simp [h1]; omega
  · by_cases h2 : 300 ≤ s ∧ s ≤ 399
    · simp [h1, h2]; omega
    · by_cases h3 : 400 ≤ s ∧ s ≤ 599 <;> simp [h1, h2, h3] <;> omega

theorem status_invalid_outside (s : Nat) (h : s < 200 ∨ 599 < s) : classifyStatus s = 0 := by
  unfold classifyStatus
  by_cases h1 : 200 ≤ s ∧ s ≤ 299
  · omega
  · by_cases h2 : 300 ≤ s ∧ s ≤ 399
    · simp [h1, h2]; omega
    · by_cases h3 : 400 ≤ s ∧ s ≤ 599 <;> simp [h1, h2, h3] <;> omega

theorem status_range (s : Nat) : classifyStatus s ≤ 3 := by
  unfold classifyStatus
  by_cases h1 : 200 ≤ s ∧ s ≤ 299
  · simp [h1]
  · by_cases h2 : 300 ≤ s ∧ s ≤ 399
    · simp [h1, h2]
    · by_cases h3 : 400 ≤ s ∧ s ≤ 599 <;> simp [h1, h2, h3]

/-! ### Overflow-safe arithmetic -/

def addFits (a b : Nat) : Bool := decide (b ≤ U64_MAX - a)

def satAdd (a b : Nat) : Nat := if addFits a b then a + b else U64_MAX

theorem addFits_iff (a b : Nat) (ha : a ≤ U64_MAX) : addFits a b = true ↔ a + b ≤ U64_MAX := by
  unfold addFits U64_MAX at *; simp; omega

theorem satAdd_eq_add (a b : Nat) (h : a + b ≤ U64_MAX) : satAdd a b = a + b := by
  unfold satAdd addFits U64_MAX at *; simp; omega

theorem satAdd_le_max (a b : Nat) (ha : a ≤ U64_MAX) : satAdd a b ≤ U64_MAX := by
  unfold satAdd addFits U64_MAX at *; split <;> simp_all <;> omega

theorem satAdd_monotone_left (a a' b : Nat) (h : a ≤ a') (ha' : a' ≤ U64_MAX) :
    satAdd a b ≤ satAdd a' b := by
  unfold satAdd addFits U64_MAX at *; split <;> split <;> simp_all <;> omega

/-! ### Chunk accumulation -/

def chunkOverflows (acc chunk : Nat) : Bool := !(addFits acc chunk)

def chunkStep (acc chunk : Nat) : Nat := satAdd acc chunk

theorem chunk_step_exact (acc chunk : Nat) (h : chunkOverflows acc chunk = false) :
    chunkStep acc chunk = acc + chunk := by
  unfold chunkOverflows at h
  unfold chunkStep satAdd
  cases hf : addFits acc chunk <;> simp_all

theorem chunk_step_monotone (acc c c' : Nat) (h : c ≤ c') (hacc : acc ≤ U64_MAX) :
    chunkStep acc c ≤ chunkStep acc c' := by
  unfold chunkStep satAdd addFits U64_MAX at *; split <;> split <;> simp_all <;> omega

/-! ### Byte and budget limits -/

def byteCheck (ov : Bool) (body maxBody used total : Nat) : Nat :=
  if ov then 1
  else if body > maxBody then 2
  else if !(addFits used body) then 3
  else if used + body > total then 4
  else 0

theorem byteCheck_within_iff (ov : Bool) (body maxBody used total : Nat) (hu : used ≤ U64_MAX) :
    byteCheck ov body maxBody used total = 0 ↔
      ov = false ∧ body ≤ maxBody ∧ used + body ≤ U64_MAX ∧ used + body ≤ total := by
  unfold byteCheck addFits U64_MAX at *
  cases ov
  · simp only [Bool.false_eq_true, ↓reduceIte]
    by_cases h1 : body > maxBody
    · simp [h1]; omega
    · by_cases h2 : body ≤ 18446744073709551615 - used
      · by_cases h3 : used + body > total
        · simp [h1, h2, h3]
        · simp [h1, h2, h3]; omega
      · simp [h1, h2]; omega
  · simp

/-- A body accepted by the byte check never exceeds the configured body limit. -/
theorem accepted_body_bounded (ov : Bool) (body maxBody used total : Nat)
    (h : byteCheck ov body maxBody used total = 0) : body ≤ maxBody := by
  unfold byteCheck at h
  cases ov
  · simp only [Bool.false_eq_true, ↓reduceIte] at h
    by_cases h1 : body > maxBody
    · simp [h1] at h
    · omega
  · simp at h

/-- A body accepted by the byte check never pushes the running total over budget. -/
theorem accepted_budget_bounded (ov : Bool) (body maxBody used total : Nat)
    (h : byteCheck ov body maxBody used total = 0) : used + body ≤ total := by
  unfold byteCheck at h
  cases ov
  · simp only [Bool.false_eq_true, ↓reduceIte] at h
    by_cases h1 : body > maxBody
    · simp [h1] at h
    · by_cases h2 : (!(addFits used body)) = true
      · simp [h1, h2] at h
      · by_cases h3 : used + body > total
        · simp [h1, h2, h3] at h
        · omega
  · simp at h

/-- An overflowed accumulation is never accepted. -/
theorem overflow_rejected (body maxBody used total : Nat) :
    byteCheck true body maxBody used total ≠ 0 := by
  simp [byteCheck]

/-- Budget usage after an accepted response stays within the total budget and is monotone. -/
theorem budget_progress (ov : Bool) (body maxBody used total : Nat)
    (h : byteCheck ov body maxBody used total = 0) :
    used ≤ used + body ∧ used + body ≤ total :=
  ⟨Nat.le_add_right _ _, accepted_budget_bounded ov body maxBody used total h⟩

def declaredLengthOk (hasCl : Bool) (cl maxBody : Nat) : Bool :=
  if hasCl then decide (cl ≤ maxBody) else true

def lengthConsistent (hasCl : Bool) (cl body : Nat) : Bool :=
  if hasCl then decide (cl = body) else true

/-! ### Request count -/

def requestAllowed (started maxRequests : Nat) : Bool := decide (started < maxRequests)

theorem request_limit_enforced (started maxRequests : Nat)
    (h : requestAllowed started maxRequests = true) : started < maxRequests := by
  simpa [requestAllowed] using h

theorem request_count_bounded (started maxRequests : Nat)
    (h : requestAllowed started maxRequests = true) : started + 1 ≤ maxRequests := by
  have := request_limit_enforced started maxRequests h; omega

/-! ### Lifecycle -/

def isTerminal (s : Nat) : Bool := decide (1 ≤ s ∧ s ≤ 4)

def transition (state event : Nat) : Nat :=
  if state ≠ 0 then state
  else match event with
    | 1 => 1
    | 2 => 2
    | 3 => 3
    | 4 => 4
    | _ => 0

/-- Terminal states absorb every later event (cancel/timeout/completion races cannot rewrite them). -/
theorem terminal_absorbing (state event : Nat) (h : isTerminal state = true) :
    transition state event = state := by
  unfold isTerminal at h
  simp at h
  unfold transition
  have : state ≠ 0 := by omega
  simp [this]

/-- Known states stay known under any event. -/
theorem transition_known (state event : Nat) (h : state ≤ 4) : transition state event ≤ 4 := by
  unfold transition
  split
  · exact h
  · split <;> omega

/-- Once terminal, a state stays terminal under any later event. -/
theorem terminal_stays_terminal (state event : Nat) (h : isTerminal state = true) :
    isTerminal (transition state event) = true := by
  rw [terminal_absorbing state event h]; exact h

/-! ### Result classification -/

def classifyResult (status state : Nat) (ov : Bool) (body maxBody used total : Nat)
    (hasCl : Bool) (cl started maxRequests : Nat) : Nat :=
  if !(requestAllowed started maxRequests) then 9
  else if state = 2 then 5
  else if state = 3 then 6
  else if state = 4 then 4
  else if state = 0 then 7
  else if state ≠ 1 then 10
  else if byteCheck ov body maxBody used total ≠ 0 then 4
  else if !(declaredLengthOk hasCl cl maxBody) then 4
  else if !(lengthConsistent hasCl cl body) then 8
  else classifyStatus status

/-- An "ok" result implies a completed lifecycle, no overflow, body within limit,
    budget respected, consistent declared length, request count within limit, and a 2xx status. -/
theorem ok_result_sound (status state : Nat) (ov : Bool) (body maxBody used total : Nat)
    (hasCl : Bool) (cl started maxRequests : Nat)
    (h : classifyResult status state ov body maxBody used total hasCl cl started maxRequests = 1) :
    state = 1 ∧ ov = false ∧ body ≤ maxBody ∧ used + body ≤ total ∧
      started < maxRequests ∧ 200 ≤ status ∧ status ≤ 299 ∧
      (hasCl = true → cl = body ∧ cl ≤ maxBody) := by
  unfold classifyResult at h
  have hreq : requestAllowed started maxRequests = true := by
    cases hr : requestAllowed started maxRequests <;> simp_all
  have hst : started < maxRequests := request_limit_enforced _ _ hreq
  simp only [hreq, Bool.not_true, Bool.false_eq_true, ↓reduceIte] at h
  by_cases h2 : state = 2
  · rw [ite_eq_left h2] at h; omega
  rw [ite_eq_right h2] at h
  by_cases h3 : state = 3
  · rw [ite_eq_left h3] at h; omega
  rw [ite_eq_right h3] at h
  by_cases h4 : state = 4
  · rw [ite_eq_left h4] at h; omega
  rw [ite_eq_right h4] at h
  by_cases h0 : state = 0
  · rw [ite_eq_left h0] at h; omega
  rw [ite_eq_right h0] at h
  by_cases h1 : state = 1
  · rw [ite_eq_right (by simp [h1])] at h
    by_cases hb : byteCheck ov body maxBody used total = 0
    · rw [ite_eq_right (by simp [hb])] at h
      have hbody : body ≤ maxBody := accepted_body_bounded _ _ _ _ _ hb
      have hbud : used + body ≤ total := accepted_budget_bounded _ _ _ _ _ hb
      have hov : ov = false := by
        unfold byteCheck at hb; cases ov <;> simp_all
      by_cases hd : declaredLengthOk hasCl cl maxBody = true
      · simp only [hd, Bool.not_true, Bool.false_eq_true, ↓reduceIte] at h
        by_cases hl : lengthConsistent hasCl cl body = true
        · simp only [hl, Bool.not_true, Bool.false_eq_true, ↓reduceIte] at h
          have hs := (status_ok_iff status).1 h
          refine ⟨h1, hov, hbody, hbud, hst, hs.1, hs.2, ?_⟩
          intro hc
          constructor
          · unfold lengthConsistent at hl; simp [hc] at hl; exact hl
          · unfold declaredLengthOk at hd; simp [hc] at hd; exact hd
        · simp only [hl, Bool.not_false, ↓reduceIte] at h; omega
      · simp only [hd, Bool.not_false, ↓reduceIte] at h; omega
    · rw [ite_eq_left hb] at h; omega
  · rw [ite_eq_left h1] at h; omega

/-- Redirects are never reported as ok. -/
theorem redirect_not_ok (status state : Nat) (ov : Bool) (body maxBody used total : Nat)
    (hasCl : Bool) (cl started maxRequests : Nat) (hr : 300 ≤ status ∧ status ≤ 399)
    (h : classifyResult status state ov body maxBody used total hasCl cl started maxRequests = 1) :
    False := by
  have := ok_result_sound status state ov body maxBody used total hasCl cl started maxRequests h
  omega

/-- Cancellation and timeout are reported distinctly and take precedence over status. -/
theorem canceled_reported (status : Nat) (ov : Bool) (body maxBody used total : Nat)
    (hasCl : Bool) (cl started maxRequests : Nat) (h : started < maxRequests) :
    classifyResult status 2 ov body maxBody used total hasCl cl started maxRequests = 5 := by
  simp [classifyResult, requestAllowed, h]

theorem timed_out_reported (status : Nat) (ov : Bool) (body maxBody used total : Nat)
    (hasCl : Bool) (cl started maxRequests : Nat) (h : started < maxRequests) :
    classifyResult status 3 ov body maxBody used total hasCl cl started maxRequests = 6 := by
  simp [classifyResult, requestAllowed, h]

theorem over_limit_state_reported (status : Nat) (ov : Bool) (body maxBody used total : Nat)
    (hasCl : Bool) (cl started maxRequests : Nat) (h : started < maxRequests) :
    classifyResult status 4 ov body maxBody used total hasCl cl started maxRequests = 4 := by
  simp [classifyResult, requestAllowed, h]

theorem request_limit_reported (status state : Nat) (ov : Bool) (body maxBody used total : Nat)
    (hasCl : Bool) (cl started maxRequests : Nat) (h : maxRequests ≤ started) :
    classifyResult status state ov body maxBody used total hasCl cl started maxRequests = 9 := by
  simp [classifyResult, requestAllowed, h]

end CrustNet
