/-
SHRINCS signer-state model: separate reserve and save steps, two copies of
one signer, crash, backup restore, and broken-signer negative controls.

This is an abstract model of counter handling only. It contains no
cryptography, no key, no signature and no wire format. Fictional counter
values only. A proof about this model is not a proof about a wallet, a
device, a backup medium, or SHRINCS itself.

It is a separate model from `ShrincsState.lean` (cited, not resubmitted):
there, reserving durably advances the counter in one step and there is one
signer. Here reserve and save are separate steps, two copies of the same
signer race on one durable counter, and saving is a compare-and-swap: a
copy may sign only after its own save has moved the durable counter past
the value it reserved. A copy that loses that race, loses its counter, or
restores a backup becomes `uncertain` and can only take the stateless path.
-/
namespace Crust.ShrincsSignerCopies

/-- Phase of one copy of the signer.
`reserved i`: this copy has picked `i` but has not saved anything yet.
`armed i`: this copy saved first, the durable counter is already past `i`,
so `i` may be signed with exactly once.
`uncertain`: the copy does not know a safe counter value. It must never
sign statefully again; only the stateless path is open to it. -/
inductive Phase where
  | idle
  | reserved (i : Nat)
  | armed (i : Nat)
  | uncertain
deriving DecidableEq, Repr

/-- The whole world: one durable counter (`saved`, the next value nobody
has saved past yet), a budget (`cap`), the phase of each of the two copies
(`true` and `false`), ghost history of every stateful index ever released
(newest first), and a count of stateless signatures. -/
structure World where
  saved : Nat
  cap : Nat
  phases : Bool → Phase
  emitted : List Nat
  stateless : Nat

def init (cap : Nat) : World := ⟨0, cap, fun _ => .idle, [], 0⟩

inductive Event where
  /-- Pick the current durable value. Saves nothing, signs nothing. Both
  copies may reserve the same value; that alone is harmless. -/
  | reserve (c : Bool)
  /-- Compare-and-swap save: succeeds only if the durable counter still
  equals the reserved value, and then moves it one past. A copy whose
  reserved value is no longer current has lost the race (the other copy,
  or an earlier save, already moved the counter) and becomes uncertain. -/
  | save (c : Bool)
  /-- Release a stateful signature. Only an armed copy can do this, so a
  value is only ever signed with after it has been saved past. -/
  | sign (c : Bool)
  /-- Lose volatile state. A reserved value was never signed with, so it
  may be reserved again. An armed value is burned: the durable counter is
  already past it, so it can never be handed out again. An uncertain copy
  stays uncertain; a crash must not launder uncertainty into a fresh start. -/
  | crash (c : Bool)
  /-- Restore a backup. Whatever counter the backup claims (`k`), it is
  not trusted: the copy becomes uncertain. -/
  | restore (c : Bool) (k : Nat)
  /-- The copy notices its counter is lost or unreadable. -/
  | lose (c : Bool)
  /-- The stateless (recovery) path. Open only to an uncertain copy, and
  it releases no counter value. -/
  | statelessSign (c : Bool)
deriving DecidableEq, Repr

def setPhase (w : World) (c : Bool) (p : Phase) : World :=
  { w with phases := fun d => if d = c then p else w.phases d }

@[simp] theorem setPhase_saved (w : World) (c : Bool) (p : Phase) :
    (setPhase w c p).saved = w.saved := rfl
@[simp] theorem setPhase_cap (w : World) (c : Bool) (p : Phase) :
    (setPhase w c p).cap = w.cap := rfl
@[simp] theorem setPhase_emitted (w : World) (c : Bool) (p : Phase) :
    (setPhase w c p).emitted = w.emitted := rfl
@[simp] theorem setPhase_stateless (w : World) (c : Bool) (p : Phase) :
    (setPhase w c p).stateless = w.stateless := rfl
@[simp] theorem setPhase_self (w : World) (c : Bool) (p : Phase) :
    (setPhase w c p).phases c = p := by simp [setPhase]
theorem setPhase_of_ne (w : World) {c d : Bool} (h : d ≠ c) (p : Phase) :
    (setPhase w c p).phases d = w.phases d := by simp [setPhase, h]

def step (w : World) : Event → World
  | .reserve c =>
    if w.phases c = .idle ∧ w.saved < w.cap then
      setPhase w c (.reserved w.saved)
    else w
  | .save c =>
    match w.phases c with
    | .reserved i =>
      if i = w.saved then
        { setPhase w c (.armed i) with saved := i + 1 }
      else
        setPhase w c .uncertain
    | _ => w
  | .sign c =>
    match w.phases c with
    | .armed i => { setPhase w c .idle with emitted := i :: w.emitted }
    | _ => w
  | .crash c =>
    match w.phases c with
    | .reserved _ => setPhase w c .idle
    | .armed _ => setPhase w c .idle
    | _ => w
  | .restore c _ => setPhase w c .uncertain
  | .lose c => setPhase w c .uncertain
  | .statelessSign c =>
    if w.phases c = .uncertain then
      { w with stateless := w.stateless + 1 }
    else w

def runWith (f : World → Event → World) (w : World) (es : List Event) : World :=
  es.foldl f w

def run (w : World) (es : List Event) : World := runWith step w es

/-- Safety invariant. The load-bearing facts: released values are distinct
and already behind the durable counter; an armed value is behind the
durable counter, inside the budget, and not yet released; the two copies
are never armed with the same value; a reserved value is never ahead of
the durable counter, so a stale reservation can only fail its save. -/
structure Inv (w : World) : Prop where
  nodup : w.emitted.Nodup
  emitted_lt : ∀ e ∈ w.emitted, e < w.saved ∧ e < w.cap
  armed_ok : ∀ c i, w.phases c = .armed i →
    i < w.saved ∧ i < w.cap ∧ i ∉ w.emitted
  armed_distinct : ∀ c d i j, c ≠ d →
    w.phases c = .armed i → w.phases d = .armed j → i ≠ j
  reserved_ok : ∀ c i, w.phases c = .reserved i → i ≤ w.saved ∧ i < w.cap
  saved_le : w.saved ≤ w.cap

theorem inv_init (cap : Nat) : Inv (init cap) := by
  refine ⟨by simp [init], by simp [init], ?_, ?_, ?_, by simp [init]⟩ <;>
    simp [init]

theorem inv_step (w : World) (ev : Event) (h : Inv w) : Inv (step w ev) := by
  obtain ⟨hnd, hlt, harm, hdist, hres, hle⟩ := h
  cases ev with
  | reserve c =>
    by_cases hg : w.phases c = .idle ∧ w.saved < w.cap
    · have hstep : step w (.reserve c) = setPhase w c (.reserved w.saved) := by
        simp [step, hg]
      rw [hstep]
      refine ⟨hnd, hlt, ?_, ?_, ?_, hle⟩
      · intro d i hd
        by_cases hdc : d = c
        · subst hdc; rw [setPhase_self] at hd; cases hd
        · rw [setPhase_of_ne w hdc] at hd; exact harm d i hd
      · intro a b i j hab ha hb
        by_cases hac : a = c
        · subst hac; rw [setPhase_self] at ha; cases ha
        · by_cases hbc : b = c
          · subst hbc; rw [setPhase_self] at hb; cases hb
          · rw [setPhase_of_ne w hac] at ha
            rw [setPhase_of_ne w hbc] at hb
            exact hdist a b i j hab ha hb
      · intro d i hd
        by_cases hdc : d = c
        · subst hdc; rw [setPhase_self] at hd; cases hd
          exact ⟨Nat.le_refl _, hg.2⟩
        · rw [setPhase_of_ne w hdc] at hd; exact hres d i hd
    · have hstep : step w (.reserve c) = w := by simp [step, hg]
      rw [hstep]; exact ⟨hnd, hlt, harm, hdist, hres, hle⟩
  | save c =>
    cases hp : w.phases c with
    | idle =>
      have hstep : step w (.save c) = w := by simp [step, hp]
      rw [hstep]; exact ⟨hnd, hlt, harm, hdist, hres, hle⟩
    | armed i =>
      have hstep : step w (.save c) = w := by simp [step, hp]
      rw [hstep]; exact ⟨hnd, hlt, harm, hdist, hres, hle⟩
    | uncertain =>
      have hstep : step w (.save c) = w := by simp [step, hp]
      rw [hstep]; exact ⟨hnd, hlt, harm, hdist, hres, hle⟩
    | reserved i =>
      by_cases hi : i = w.saved
      · have hstep : step w (.save c) =
            { setPhase w c (.armed i) with saved := i + 1 } := by
          simp [step, hp, hi]
        rw [hstep]
        have hic : i < w.cap := (hres c i hp).2
        refine ⟨hnd, ?_, ?_, ?_, ?_, by simp; omega⟩
        · intro e he
          have := hlt e he
          show e < i + 1 ∧ e < w.cap
          constructor <;> omega
        · intro d j hd
          by_cases hdc : d = c
          · subst hdc
            simp only at hd
            rw [setPhase_self] at hd; cases hd
            exact ⟨by simp, hic, by
              intro hmem; have := hlt i hmem; omega⟩
          · simp only at hd
            rw [setPhase_of_ne w hdc] at hd
            have := harm d j hd
            exact ⟨by simp; omega, this.2.1, this.2.2⟩
        · intro a b x y hab ha hb
          by_cases hac : a = c
          · subst hac
            simp only at ha hb
            rw [setPhase_self] at ha; cases ha
            rw [setPhase_of_ne w (Ne.symm hab)] at hb
            have := harm b y hb
            omega
          · by_cases hbc : b = c
            · subst hbc
              simp only at ha hb
              rw [setPhase_of_ne w hac] at ha
              rw [setPhase_self] at hb; cases hb
              have := harm a x ha
              omega
            · simp only at ha hb
              rw [setPhase_of_ne w hac] at ha
              rw [setPhase_of_ne w hbc] at hb
              exact hdist a b x y hab ha hb
        · intro d j hd
          by_cases hdc : d = c
          · subst hdc
            simp only at hd
            rw [setPhase_self] at hd; cases hd
          · simp only at hd
            rw [setPhase_of_ne w hdc] at hd
            have := hres d j hd
            exact ⟨by simp; omega, this.2⟩
      · have hstep : step w (.save c) = setPhase w c .uncertain := by
          simp [step, hp, hi]
        rw [hstep]
        refine ⟨hnd, hlt, ?_, ?_, ?_, hle⟩
        · intro d j hd
          by_cases hdc : d = c
          · subst hdc; rw [setPhase_self] at hd; cases hd
          · rw [setPhase_of_ne w hdc] at hd; exact harm d j hd
        · intro a b x y hab ha hb
          by_cases hac : a = c
          · subst hac; rw [setPhase_self] at ha; cases ha
          · by_cases hbc : b = c
            · subst hbc; rw [setPhase_self] at hb; cases hb
            · rw [setPhase_of_ne w hac] at ha
              rw [setPhase_of_ne w hbc] at hb
              exact hdist a b x y hab ha hb
        · intro d j hd
          by_cases hdc : d = c
          · subst hdc; rw [setPhase_self] at hd; cases hd
          · rw [setPhase_of_ne w hdc] at hd; exact hres d j hd
  | sign c =>
    cases hp : w.phases c with
    | idle =>
      have hstep : step w (.sign c) = w := by simp [step, hp]
      rw [hstep]; exact ⟨hnd, hlt, harm, hdist, hres, hle⟩
    | reserved i =>
      have hstep : step w (.sign c) = w := by simp [step, hp]
      rw [hstep]; exact ⟨hnd, hlt, harm, hdist, hres, hle⟩
    | uncertain =>
      have hstep : step w (.sign c) = w := by simp [step, hp]
      rw [hstep]; exact ⟨hnd, hlt, harm, hdist, hres, hle⟩
    | armed i =>
      have hstep : step w (.sign c) =
          { setPhase w c .idle with emitted := i :: w.emitted } := by
        simp [step, hp]
      rw [hstep]
      have hi := harm c i hp
      refine ⟨List.nodup_cons.mpr ⟨hi.2.2, hnd⟩, ?_, ?_, ?_, ?_, hle⟩
      · intro e he
        rw [List.mem_cons] at he
        rcases he with rfl | he
        · exact ⟨hi.1, hi.2.1⟩
        · exact hlt e he
      · intro d j hd
        by_cases hdc : d = c
        · subst hdc
          simp only at hd
          rw [setPhase_self] at hd; cases hd
        · simp only at hd
          rw [setPhase_of_ne w hdc] at hd
          have hj := harm d j hd
          refine ⟨hj.1, hj.2.1, ?_⟩
          simp only [List.mem_cons, not_or]
          exact ⟨hdist d c j i hdc hd hp, hj.2.2⟩
      · intro a b x y hab ha hb
        by_cases hac : a = c
        · subst hac
          simp only at ha
          rw [setPhase_self] at ha; cases ha
        · by_cases hbc : b = c
          · subst hbc
            simp only at hb
            rw [setPhase_self] at hb; cases hb
          · simp only at ha hb
            rw [setPhase_of_ne w hac] at ha
            rw [setPhase_of_ne w hbc] at hb
            exact hdist a b x y hab ha hb
      · intro d j hd
        by_cases hdc : d = c
        · subst hdc
          simp only at hd
          rw [setPhase_self] at hd; cases hd
        · simp only at hd
          rw [setPhase_of_ne w hdc] at hd
          exact hres d j hd
  | crash c =>
    cases hp : w.phases c with
    | idle =>
      have hstep : step w (.crash c) = w := by simp [step, hp]
      rw [hstep]; exact ⟨hnd, hlt, harm, hdist, hres, hle⟩
    | uncertain =>
      have hstep : step w (.crash c) = w := by simp [step, hp]
      rw [hstep]; exact ⟨hnd, hlt, harm, hdist, hres, hle⟩
    | reserved i =>
      have hstep : step w (.crash c) = setPhase w c .idle := by simp [step, hp]
      rw [hstep]
      refine ⟨hnd, hlt, ?_, ?_, ?_, hle⟩
      · intro d j hd
        by_cases hdc : d = c
        · subst hdc; rw [setPhase_self] at hd; cases hd
        · rw [setPhase_of_ne w hdc] at hd; exact harm d j hd
      · intro a b x y hab ha hb
        by_cases hac : a = c
        · subst hac; rw [setPhase_self] at ha; cases ha
        · by_cases hbc : b = c
          · subst hbc; rw [setPhase_self] at hb; cases hb
          · rw [setPhase_of_ne w hac] at ha
            rw [setPhase_of_ne w hbc] at hb
            exact hdist a b x y hab ha hb
      · intro d j hd
        by_cases hdc : d = c
        · subst hdc; rw [setPhase_self] at hd; cases hd
        · rw [setPhase_of_ne w hdc] at hd; exact hres d j hd
    | armed i =>
      have hstep : step w (.crash c) = setPhase w c .idle := by simp [step, hp]
      rw [hstep]
      refine ⟨hnd, hlt, ?_, ?_, ?_, hle⟩
      · intro d j hd
        by_cases hdc : d = c
        · subst hdc; rw [setPhase_self] at hd; cases hd
        · rw [setPhase_of_ne w hdc] at hd; exact harm d j hd
      · intro a b x y hab ha hb
        by_cases hac : a = c
        · subst hac; rw [setPhase_self] at ha; cases ha
        · by_cases hbc : b = c
          · subst hbc; rw [setPhase_self] at hb; cases hb
          · rw [setPhase_of_ne w hac] at ha
            rw [setPhase_of_ne w hbc] at hb
            exact hdist a b x y hab ha hb
      · intro d j hd
        by_cases hdc : d = c
        · subst hdc; rw [setPhase_self] at hd; cases hd
        · rw [setPhase_of_ne w hdc] at hd; exact hres d j hd
  | restore c k =>
    have hstep : step w (.restore c k) = setPhase w c .uncertain := rfl
    rw [hstep]
    refine ⟨hnd, hlt, ?_, ?_, ?_, hle⟩
    · intro d j hd
      by_cases hdc : d = c
      · subst hdc; rw [setPhase_self] at hd; cases hd
      · rw [setPhase_of_ne w hdc] at hd; exact harm d j hd
    · intro a b x y hab ha hb
      by_cases hac : a = c
      · subst hac; rw [setPhase_self] at ha; cases ha
      · by_cases hbc : b = c
        · subst hbc; rw [setPhase_self] at hb; cases hb
        · rw [setPhase_of_ne w hac] at ha
          rw [setPhase_of_ne w hbc] at hb
          exact hdist a b x y hab ha hb
    · intro d j hd
      by_cases hdc : d = c
      · subst hdc; rw [setPhase_self] at hd; cases hd
      · rw [setPhase_of_ne w hdc] at hd; exact hres d j hd
  | lose c =>
    have hstep : step w (.lose c) = setPhase w c .uncertain := rfl
    rw [hstep]
    refine ⟨hnd, hlt, ?_, ?_, ?_, hle⟩
    · intro d j hd
      by_cases hdc : d = c
      · subst hdc; rw [setPhase_self] at hd; cases hd
      · rw [setPhase_of_ne w hdc] at hd; exact harm d j hd
    · intro a b x y hab ha hb
      by_cases hac : a = c
      · subst hac; rw [setPhase_self] at ha; cases ha
      · by_cases hbc : b = c
        · subst hbc; rw [setPhase_self] at hb; cases hb
        · rw [setPhase_of_ne w hac] at ha
          rw [setPhase_of_ne w hbc] at hb
          exact hdist a b x y hab ha hb
    · intro d j hd
      by_cases hdc : d = c
      · subst hdc; rw [setPhase_self] at hd; cases hd
      · rw [setPhase_of_ne w hdc] at hd; exact hres d j hd
  | statelessSign c =>
    by_cases hg : w.phases c = .uncertain
    · have hstep : step w (.statelessSign c) =
          { w with stateless := w.stateless + 1 } := by simp [step, hg]
      rw [hstep]
      exact ⟨hnd, hlt, harm, hdist, hres, hle⟩
    · have hstep : step w (.statelessSign c) = w := by simp [step, hg]
      rw [hstep]; exact ⟨hnd, hlt, harm, hdist, hres, hle⟩

theorem inv_run (w : World) (es : List Event) (h : Inv w) :
    Inv (run w es) := by
  induction es generalizing w with
  | nil => exact h
  | cons e es ih =>
    have : run w (e :: es) = run (step w e) es := rfl
    rw [this]
    exact ih (step w e) (inv_step w e h)

/-- No counter value is ever released twice, under any interleaving of the
two copies' reserves, saves, signs, crashes, restores and losses. -/
theorem never_reuse (cap : Nat) (es : List Event) :
    (run (init cap) es).emitted.Nodup :=
  (inv_run _ es (inv_init cap)).nodup

theorem step_cap (w : World) (ev : Event) : (step w ev).cap = w.cap := by
  cases ev <;> simp only [step] <;> (try split) <;> (try split) <;> rfl

theorem run_cap (w : World) (es : List Event) : (run w es).cap = w.cap := by
  induction es generalizing w with
  | nil => rfl
  | cons e es ih =>
    have hrun : run w (e :: es) = run (step w e) es := rfl
    rw [hrun, ih, step_cap]

/-- Every released value is inside the budget. -/
theorem within_budget (cap : Nat) (es : List Event) :
    ∀ e ∈ (run (init cap) es).emitted, e < cap := by
  intro e he
  have h := ((inv_run _ es (inv_init cap)).emitted_lt e he).2
  rwa [run_cap] at h

/-- A copy that may sign is always behind the durable counter: the save
landed before the signature could be released. -/
theorem saved_before_sign (cap : Nat) (es : List Event) (c : Bool) (i : Nat)
    (h : (run (init cap) es).phases c = .armed i) :
    i < (run (init cap) es).saved :=
  ((inv_run _ es (inv_init cap)).armed_ok c i h).1

/-- A reserved-but-unsaved value cannot be signed with. -/
theorem reserved_cannot_sign (w : World) (c : Bool) (i : Nat)
    (h : w.phases c = .reserved i) :
    (step w (.sign c)).emitted = w.emitted := by
  simp [step, h]

/-- Once uncertain, a copy stays uncertain under every event, including
crashes and restores. Uncertainty cannot be laundered. -/
theorem step_uncertain (w : World) (ev : Event) (c : Bool)
    (h : w.phases c = .uncertain) :
    (step w ev).phases c = .uncertain := by
  cases ev with
  | reserve d =>
    by_cases hdc : d = c
    · subst hdc; simp [step, h]
    · by_cases hg : w.phases d = .idle ∧ w.saved < w.cap
      · have hstep : step w (.reserve d) = setPhase w d (.reserved w.saved) := by
          simp [step, hg]
        rw [hstep, setPhase_of_ne w (Ne.symm hdc)]; exact h
      · have hstep : step w (.reserve d) = w := by simp [step, hg]
        rw [hstep]; exact h
  | save d =>
    by_cases hdc : d = c
    · subst hdc; simp [step, h]
    · cases hp : w.phases d with
      | idle => simp [step, hp, h]
      | armed i => simp [step, hp, h]
      | uncertain => simp [step, hp, h]
      | reserved i =>
        by_cases hi : i = w.saved
        · have hstep : step w (.save d) =
              { setPhase w d (.armed i) with saved := i + 1 } := by
            simp [step, hp, hi]
          rw [hstep]
          simp only
          rw [setPhase_of_ne w (Ne.symm hdc)]; exact h
        · have hstep : step w (.save d) = setPhase w d .uncertain := by
            simp [step, hp, hi]
          rw [hstep, setPhase_of_ne w (Ne.symm hdc)]; exact h
  | sign d =>
    by_cases hdc : d = c
    · subst hdc; simp [step, h]
    · cases hp : w.phases d with
      | idle => simp [step, hp, h]
      | reserved i => simp [step, hp, h]
      | uncertain => simp [step, hp, h]
      | armed i =>
        have hstep : step w (.sign d) =
            { setPhase w d .idle with emitted := i :: w.emitted } := by
          simp [step, hp]
        rw [hstep]
        simp only
        rw [setPhase_of_ne w (Ne.symm hdc)]; exact h
  | crash d =>
    by_cases hdc : d = c
    · subst hdc; simp [step, h]
    · cases hp : w.phases d with
      | idle => simp [step, hp, h]
      | uncertain => simp [step, hp, h]
      | reserved i =>
        have hstep : step w (.crash d) = setPhase w d .idle := by simp [step, hp]
        rw [hstep, setPhase_of_ne w (Ne.symm hdc)]; exact h
      | armed i =>
        have hstep : step w (.crash d) = setPhase w d .idle := by simp [step, hp]
        rw [hstep, setPhase_of_ne w (Ne.symm hdc)]; exact h
  | restore d k =>
    by_cases hdc : d = c
    · subst hdc; simp [step]
    · have hstep : step w (.restore d k) = setPhase w d .uncertain := rfl
      rw [hstep, setPhase_of_ne w (Ne.symm hdc)]; exact h
  | lose d =>
    by_cases hdc : d = c
    · subst hdc; simp [step]
    · have hstep : step w (.lose d) = setPhase w d .uncertain := rfl
      rw [hstep, setPhase_of_ne w (Ne.symm hdc)]; exact h
  | statelessSign d =>
    by_cases hg : w.phases d = .uncertain
    · have hstep : step w (.statelessSign d) =
          { w with stateless := w.stateless + 1 } := by simp [step, hg]
      rw [hstep]; exact h
    · have hstep : step w (.statelessSign d) = w := by simp [step, hg]
      rw [hstep]; exact h

theorem run_uncertain (w : World) (es : List Event) (c : Bool)
    (h : w.phases c = .uncertain) :
    (run w es).phases c = .uncertain := by
  induction es generalizing w with
  | nil => exact h
  | cons e es ih =>
    have hrun : run w (e :: es) = run (step w e) es := rfl
    rw [hrun]
    exact ih (step w e) (step_uncertain w e c h)

/-- An uncertain copy can never sign statefully again. Its only signing
transition is the stateless one. -/
theorem uncertain_cannot_sign (w : World) (c : Bool)
    (h : w.phases c = .uncertain) :
    (step w (.sign c)).emitted = w.emitted := by
  simp [step, h]

/-- The stateless path is open to an uncertain copy and releases no
counter value. -/
theorem stateless_available (w : World) (c : Bool)
    (h : w.phases c = .uncertain) :
    (step w (.statelessSign c)).stateless = w.stateless + 1 ∧
    (step w (.statelessSign c)).emitted = w.emitted := by
  simp [step, h]

/-! Worked traces (concrete checks, separate from the proofs above). -/

/-- Both copies reserve 0. The first save wins, the second copy's save
fails and it becomes uncertain, then signs statelessly. -/
theorem race_trace :
    let w := run (init 4)
      [.reserve true, .reserve false, .save true, .save false,
       .sign true, .statelessSign false]
    w.emitted = [0] ∧ w.phases false = .uncertain ∧ w.stateless = 1 := by
  decide

/-- Crash after save burns the value: 0 is never released, the next
signature uses 1. -/
theorem crash_after_save_burns :
    (run (init 4)
      [.reserve true, .save true, .crash true,
       .reserve true, .save true, .sign true]).emitted = [1] := by
  decide

/-- Crash before save is harmless: nothing was signed, so the same value
may be reserved again and then used once. -/
theorem crash_before_save_safe :
    (run (init 4)
      [.reserve true, .crash true,
       .reserve true, .save true, .sign true]).emitted = [0] := by
  decide

/-- Restoring an old backup (claiming counter 0 after 0 was used) makes
the copy uncertain: it cannot reserve or sign statefully, only stateless. -/
theorem restore_trace :
    let w := run (init 4)
      [.reserve true, .save true, .sign true, .restore true 0,
       .reserve true, .sign true, .statelessSign true]
    w.emitted = [0] ∧ w.phases true = .uncertain ∧ w.stateless = 1 := by
  decide

/-! Negative controls: four broken signers, each caught reusing a value.
Each one changes exactly one rule of `step`. -/

/-- Broken 1: signs from `reserved`, before saving. A crash (or simply
reserving again, since nothing was saved) hands the same value out twice. -/
def stepSignBeforeSave (w : World) : Event → World
  | .sign c =>
    match w.phases c with
    | .reserved i => { setPhase w c .idle with emitted := i :: w.emitted }
    | _ => step w (.sign c)
  | ev => step w ev

theorem sign_before_save_reuses :
    ¬ (runWith stepSignBeforeSave (init 4)
        [.reserve true, .sign true, .crash true,
         .reserve true, .sign true]).emitted.Nodup := by
  decide

/-- Broken 2: trusts a restored backup counter and resumes statefully. -/
def stepTrustingRestore (w : World) : Event → World
  | .restore c k => { setPhase w c .idle with saved := k }
  | ev => step w ev

theorem trusting_restore_reuses :
    ¬ (runWith stepTrustingRestore (init 4)
        [.reserve true, .save true, .sign true, .restore true 0,
         .reserve true, .save true, .sign true]).emitted.Nodup := by
  decide

/-- Broken 3: save without compare-and-swap. Both copies reserve 0, both
"save", both sign with 0. This is the two-copies failure the CAS prevents. -/
def stepSaveWithoutCas (w : World) : Event → World
  | .save c =>
    match w.phases c with
    | .reserved i => { setPhase w c (.armed i) with saved := i + 1 }
    | _ => step w (.save c)
  | ev => step w ev

theorem save_without_cas_reuses :
    ¬ (runWith stepSaveWithoutCas (init 4)
        [.reserve true, .reserve false, .save true, .save false,
         .sign true, .sign false]).emitted.Nodup := by
  decide

/-- Broken 4: the save is only kept in memory, so the durable counter
never moves and the same value is handed out again after signing. -/
def stepVolatileSave (w : World) : Event → World
  | .save c =>
    match w.phases c with
    | .reserved i => setPhase w c (.armed i)
    | _ => step w (.save c)
  | ev => step w ev

theorem volatile_save_reuses :
    ¬ (runWith stepVolatileSave (init 4)
        [.reserve true, .save true, .sign true, .crash true,
         .reserve true, .save true, .sign true]).emitted.Nodup := by
  decide

#print axioms never_reuse
#print axioms within_budget
#print axioms saved_before_sign
#print axioms reserved_cannot_sign
#print axioms run_uncertain
#print axioms uncertain_cannot_sign
#print axioms stateless_available
#print axioms sign_before_save_reuses
#print axioms trusting_restore_reuses
#print axioms save_without_cas_reuses
#print axioms volatile_save_reuses

end Crust.ShrincsSignerCopies
