import Std

namespace CrustOwnershipCorrespondence

structure State where
  live : Bool
  readers : Nat
  writer : Bool
  deriving DecidableEq, Repr

def Valid (s : State) : Prop :=
  (s.writer = true → s.readers = 0) ∧
  (s.live = false → s.readers = 0 ∧ s.writer = false)

inductive Op where
  | shared | exclusive | endShared | endExclusive | consume
  deriving DecidableEq, Repr

-- Declarative relation on one abstract resource. End operations model
-- the checker exiting the corresponding existing lexical loan.
inductive Step : State → Op → State → Prop where
  | shared (s : State) (hl : s.live = true) (hw : s.writer = false) :
      Step s .shared {s with readers := s.readers + 1}
  | exclusive (s : State) (hl : s.live = true) (hw : s.writer = false)
      (hr : s.readers = 0) : Step s .exclusive {s with writer := true}
  | endShared (s : State) (hr : s.readers > 0) :
      Step s .endShared {s with readers := s.readers - 1}
  | endExclusive (s : State) (hw : s.writer = true) :
      Step s .endExclusive {s with writer := false}
  | consume (s : State) (hl : s.live = true) (hr : s.readers = 0)
      (hw : s.writer = false) : Step s .consume {s with live := false}

def next (s : State) (op : Op) : Option State :=
  match op with
  | .shared => if s.live && !s.writer then some {s with readers := s.readers + 1} else none
  | .exclusive => if s.live && !s.writer && s.readers == 0 then some {s with writer := true} else none
  | .endShared => if s.readers > 0 then some {s with readers := s.readers - 1} else none
  | .endExclusive => if s.writer then some {s with writer := false} else none
  | .consume => if s.live && s.readers == 0 && !s.writer then some {s with live := false} else none

theorem accepted_step (s t : State) (op : Op) (h : next s op = some t) :
    Step s op t := by
  cases op <;> simp [next] at h
  · obtain ⟨⟨hl, hw⟩, rfl⟩ := h
    exact .shared _ hl hw
  · obtain ⟨⟨⟨hl, hw⟩, hr⟩, rfl⟩ := h
    exact .exclusive _ hl hw hr
  · obtain ⟨hr, rfl⟩ := h
    exact .endShared _ hr
  · obtain ⟨hw, rfl⟩ := h
    exact .endExclusive _ hw
  · obtain ⟨⟨⟨hl, hr⟩, hw⟩, rfl⟩ := h
    exact .consume _ hl hr hw


theorem step_complete (s t : State) (op : Op) (h : Step s op t) :
    next s op = some t := by
  cases h with
  | shared hl hw => simp [next, hl, hw]
  | exclusive hl hw hr => simp [next, hl, hw, hr]
  | endShared hr => simp [next, Nat.ne_of_gt hr]
  | endExclusive hw => simp [next, hw]
  | consume hl hr hw => simp [next, hl, hr, hw]

theorem step_preserves (s t : State) (op : Op) (hs : Valid s) (h : Step s op t) :
    Valid t := by
  cases h with
  | shared hl hw => simp [Valid, hl, hw]
  | exclusive hl _hw hr => simp [Valid, hl, hr]
  | endShared _hr =>
      obtain ⟨hw, hl⟩ := hs
      unfold Valid
      constructor
      · intro h; simp [hw h]
      · intro h; obtain ⟨hr', hw'⟩ := hl h; simp [hr', hw']
  | endExclusive _hw =>
      obtain ⟨_, hl⟩ := hs
      unfold Valid
      constructor
      · simp
      · intro h; exact ⟨(hl h).1, rfl⟩
  | consume _hl hr hw => simp [Valid, hr, hw]

def run (s : State) : List Op → Option State
  | [] => some s
  | op :: rest => (next s op).bind (fun t => run t rest)

inductive Trace : State → List Op → State → Prop where
  | nil (s : State) : Trace s [] s
  | cons {s m t : State} {op : Op} {rest : List Op} :
      Step s op m → Trace m rest t → Trace s (op :: rest) t

theorem run_refines (ops : List Op) (s t : State)
    (h : run s ops = some t) : Trace s ops t := by
  induction ops generalizing s with
  | nil =>
      simp [run] at h
      subst t
      exact Trace.nil s
  | cons op rest ih =>
      cases hn : next s op with
      | none => simp [run, hn] at h
      | some m =>
          have hr : run m rest = some t := by simpa [run, hn] using h
          exact Trace.cons (accepted_step s m op hn) (ih m hr)

theorem trace_preserves (s t : State) (ops : List Op)
    (h : Trace s ops t) (hs : Valid s) : Valid t := by
  induction h with
  | nil => exact hs
  | cons hstep _ ih => exact ih (step_preserves _ _ _ hs hstep)

theorem run_preserves (ops : List Op) (s t : State)
    (hs : Valid s) (h : run s ops = some t) : Valid t :=
  trace_preserves s t ops (run_refines ops s t h) hs

theorem trace_complete (s t : State) (ops : List Op)
    (h : Trace s ops t) : run s ops = some t := by
  induction h with
  | nil => rfl
  | cons hstep _ ih => simp [run, step_complete _ _ _ hstep, ih]

#print axioms step_complete
#print axioms step_preserves
#print axioms run_refines
#print axioms trace_preserves
#print axioms run_preserves
#print axioms trace_complete

#print axioms accepted_step

-- Resource identifiers are abstract keys; the environment may contain any
-- number of resources. Name lookup/loan handles form a separate layer.
abbrev Env := Nat → State
def EnvValid (e : Env) : Prop := ∀ k, Valid (e k)
def update (e : Env) (k : Nat) (s : State) : Env :=
  fun j => if j = k then s else e j

def envNext (e : Env) (k : Nat) (op : Op) : Option Env :=
  (next (e k) op).map (update e k)

theorem update_other (e : Env) (k j : Nat) (s : State) (h : j ≠ k) :
    update e k s j = e j := by simp [update, h]

theorem env_step_preserves (e f : Env) (k : Nat) (op : Op)
    (he : EnvValid e) (h : envNext e k op = some f) : EnvValid f := by
  cases hn : next (e k) op with
  | none => simp [envNext, hn] at h
  | some s =>
      have hf : update e k s = f := by simpa [envNext, hn] using h
      subst f
      intro j
      by_cases hj : j = k
      · subst j
        simpa [update] using step_preserves (e k) s op (he k) (accepted_step (e k) s op hn)
      · simpa [update, hj] using he j

def envRun (e : Env) : List (Nat × Op) → Option Env
  | [] => some e
  | (k, op) :: rest => (envNext e k op).bind (fun f => envRun f rest)

theorem env_run_preserves (ops : List (Nat × Op)) (e f : Env)
    (he : EnvValid e) (h : envRun e ops = some f) : EnvValid f := by
  induction ops generalizing e with
  | nil =>
      simp [envRun] at h
      subst f
      exact he
  | cons x rest ih =>
      obtain ⟨k, op⟩ := x
      cases hn : envNext e k op with
      | none => simp [envRun, hn] at h
      | some m =>
          have hr : envRun m rest = some f := by simpa [envRun, hn] using h
          exact ih m (env_step_preserves e m k op he hn) hr

-- A lexical name environment is a stack of frames. A local binding is
-- visible until that frame is removed; lookup selects the innermost match.
abbrev Frame := List (Nat × Nat)
abbrev Scope := List Frame

def lookupFrame (n : Nat) : Frame → Option Nat
  | [] => none
  | (name, key) :: rest => if n = name then some key else lookupFrame n rest

def lookup (n : Nat) : Scope → Option Nat
  | [] => none
  | frame :: rest => (lookupFrame n frame).orElse (fun _ => lookup n rest)

theorem scope_local (n k : Nat) (frame : Frame) (rest : Scope) :
    lookup n (((n, k) :: frame) :: rest) = some k := by simp [lookup, lookupFrame]

theorem scope_empty (n : Nat) (rest : Scope) :
    lookup n ([] :: rest) = lookup n rest := by simp [lookup, lookupFrame]

def enter (frame : Frame) (rest : Scope) : Scope := frame :: rest
def leave : Scope → Scope
  | [] => []
  | _ :: rest => rest

theorem scope_restore (n : Nat) (frame : Frame) (rest : Scope) :
    lookup n (leave (enter frame rest)) = lookup n rest := rfl

#print axioms update_other
#print axioms env_step_preserves
#print axioms env_run_preserves
#print axioms scope_local
#print axioms scope_empty
#print axioms scope_restore


-- Native-lowering contract for the tiny pure scalar expression fragment.
-- This is an abstract target semantics, not Rust machine-code semantics.
inductive Src where
  | lit (n : Nat)
  | choose (flag : Bool) (left right : Src)
  | ownedRead (n : Nat)
  | movedRead (n : Nat)

inductive Target where
  | lit (n : Nat)
  | branch (flag : Bool) (left right : Target)
  | boxRead (n : Nat)
  | boxMoveRead (n : Nat)

def sourceValue : Src → Nat
  | .lit n => n
  | .choose flag l r => if flag then sourceValue l else sourceValue r
  | .ownedRead n => n
  | .movedRead n => n

def lower : Src → Target
  | .lit n => .lit n
  | .choose flag l r => .branch flag (lower l) (lower r)
  | .ownedRead n => .boxRead n
  | .movedRead n => .boxMoveRead n

def targetValue : Target → Nat
  | .lit n => n
  | .branch flag l r => if flag then targetValue l else targetValue r
  | .boxRead n => n
  | .boxMoveRead n => n

theorem lowering_value (s : Src) : targetValue (lower s) = sourceValue s := by
  induction s with
  | lit n => rfl
  | choose flag l r ihl ihr => simp [lower, targetValue, sourceValue, ihl, ihr]
  | ownedRead n => rfl
  | movedRead n => rfl

#print axioms lowering_value

end CrustOwnershipCorrespondence
