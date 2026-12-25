-- CLAWD SHRINCS Research: abstract signer-state model for a stateful
-- hash-based signature path. Synthetic and non-signing.
-- It contains no hash, key, signature or wire format, and proves nothing about
-- SHRINCS security, about any program, or about hardware rollback resistance.
-- Extension (follow-up): the model also covers two clones of one signer and
-- a silent (undetected) rollback, and shows one-time-index reuse in both.
-- Extension (attestation): a trusted monotonic counter that restores cannot
-- set discharges both assumptions — attested restores may keep signing, and
-- clones sharing one counter cannot reuse an index on any trace; the same
-- construction with the counter never consulted reuses in both settings.
-- The single-signer results therefore rest on two assumptions — restores are
-- detected, and there is one live instance — which are named in the
-- statements below (`RestoreDetected`, `SingleLive`) rather than left
-- implicit in the definitions.
namespace Crust.ShrincsState

/-- One signer. `next`, `cap` and `enabled` are durable; `pending` is volatile.
`emitted` is ghost history (newest first): every one-time index ever released. -/
structure Signer where
  next : Nat
  cap : Nat
  enabled : Bool
  pending : Option Nat
  emitted : List Nat

inductive Event where
  /-- Durably advance the counter, and only then hold the old value for signing. -/
  | reserve
  /-- Release the signature for the held index. -/
  | emit
  /-- Lose volatile state. A held index is burned. -/
  | crash
  /-- Restore a seed or backup. The restored counter is arbitrary. -/
  | restore (counter : Nat)
deriving DecidableEq

def init (cap : Nat) : Signer := ⟨0, cap, true, none, []⟩

def step (s : Signer) : Event → Signer
  | .reserve =>
    if s.enabled = true ∧ s.pending = none ∧ s.next < s.cap then
      { s with next := s.next + 1, pending := some s.next }
    else s
  | .emit =>
    match s.pending with
    | some i => { s with pending := none, emitted := i :: s.emitted }
    | none => s
  | .crash => { s with pending := none }
  | .restore k => { s with next := k, enabled := false, pending := none }

def run (s : Signer) (es : List Event) : Signer := es.foldl step s

structure Inv (s : Signer) : Prop where
  decreasing : s.emitted.Pairwise (· > ·)
  below : s.enabled = true → ∀ e ∈ s.emitted, e < s.next
  held : ∀ i, s.pending = some i →
    s.enabled = true ∧ i < s.next ∧ i < s.cap ∧ ∀ e ∈ s.emitted, e < i
  budget : ∀ e ∈ s.emitted, e < s.cap

theorem inv_init (cap : Nat) : Inv (init cap) := by
  constructor <;> simp [init]

theorem inv_step (s : Signer) (ev : Event) (h : Inv s) : Inv (step s ev) := by
  obtain ⟨hd, hb, hh, hc⟩ := h
  cases ev with
  | reserve =>
    simp only [step]
    split
    · rename_i g
      refine ⟨hd, ?_, ?_, hc⟩
      · intro _ e he
        exact Nat.lt_succ_of_lt (hb g.1 e he)
      · intro i hi
        cases hi
        exact ⟨g.1, Nat.lt_succ_self _, g.2.2, hb g.1⟩
    · exact ⟨hd, hb, hh, hc⟩
  | emit =>
    simp only [step]
    split
    · rename_i i hi
      obtain ⟨_, h1, h2, h3⟩ := hh i hi
      refine ⟨List.pairwise_cons.mpr ⟨fun e he => h3 e he, hd⟩, ?_, ?_, ?_⟩
      · intro hen e he
        rcases List.mem_cons.mp he with rfl | he
        · exact h1
        · exact hb hen e he
      · intro j hj
        cases hj
      · intro e he
        rcases List.mem_cons.mp he with rfl | he
        · exact h2
        · exact hc e he
    · exact ⟨hd, hb, hh, hc⟩
  | crash =>
    exact ⟨hd, hb, (fun _ hi => by cases hi), hc⟩
  | restore k =>
    exact ⟨hd, (fun h => by cases h), (fun _ hi => by cases hi), hc⟩

theorem inv_run (s : Signer) (es : List Event) (h : Inv s) : Inv (run s es) := by
  induction es generalizing s with
  | nil => exact h
  | cons e es ih => exact ih (step s e) (inv_step s e h)

/-- Released indices strictly increase over time (the list is newest first),
under any interleaving of reserves, releases, crashes and restores. -/
theorem index_strictly_increases (cap : Nat) (es : List Event) :
    (run (init cap) es).emitted.Pairwise (· > ·) :=
  (inv_run _ es (inv_init cap)).decreasing

/-- No one-time index is ever released twice. -/
theorem never_reuse (cap : Nat) (es : List Event) :
    (run (init cap) es).emitted.Nodup :=
  (index_strictly_increases cap es).imp (fun h => Nat.ne_of_gt h)

/-- Every released index is inside the tree's budget. -/
theorem within_budget (cap : Nat) (es : List Event) :
    ∀ e ∈ (run (init cap) es).emitted, e < cap := by
  have hcap : ∀ (es : List Event) (s : Signer), (run s es).cap = s.cap := by
    intro es
    induction es with
    | nil => intro s; rfl
    | cons e es ih =>
      intro s
      have : (step s e).cap = s.cap := by
        cases e <;> simp only [step] <;> split <;> rfl
      exact (ih (step s e)).trans this
  intro e he
  have := (inv_run _ es (inv_init cap)).budget e he
  rwa [hcap es (init cap)] at this

/-- A held index is always below the durable counter: persist, then sign. -/
theorem persisted_before_release (cap : Nat) (es : List Event) (i : Nat)
    (h : (run (init cap) es).pending = some i) : i < (run (init cap) es).next :=
  ((inv_run _ es (inv_init cap)).held i h).2.1

/-- At exhaustion the stateful path refuses: nothing changes. -/
theorem exhausted_refuses (s : Signer) (h : s.cap ≤ s.next) :
    step s .reserve = s := by
  simp [step, Nat.not_lt.mpr h]

/-- Once disabled with nothing held, nothing is ever released again. -/
theorem disabled_is_final (s : Signer) (es : List Event)
    (hd : s.enabled = false) (hp : s.pending = none) :
    (run s es).emitted = s.emitted ∧ (run s es).enabled = false := by
  induction es generalizing s with
  | nil => exact ⟨rfl, hd⟩
  | cons e es ih =>
    have key : (step s e).enabled = false ∧ (step s e).pending = none ∧
        (step s e).emitted = s.emitted := by
      cases e <;> simp [step, hd, hp]
    have := ih (step s e) key.1 key.2.1
    exact ⟨this.1.trans key.2.2, this.2⟩

/-- After any restore, whatever counter it brings back, the stateful path
releases nothing. -/
theorem restore_disables_stateful (s : Signer) (k : Nat) (es : List Event) :
    (run (step s (.restore k)) es).emitted = s.emitted :=
  (disabled_is_final (step s (.restore k)) es rfl rfl).1

/-! Negative controls: the two unsafe designs do reuse an index. -/

/-- Unsafe: a restore that trusts the backed-up counter. -/
def trustingRestore (s : Signer) (k : Nat) : Signer :=
  { s with next := k, pending := none }

theorem trusting_restore_reuses :
    ¬ (run (trustingRestore (run (init 4) [.reserve, .emit]) 0)
        [.reserve, .emit]).emitted.Nodup := by
  decide

/-- Unsafe: release first, persist after. A crash in between loses the
increment, so the durable counter does not move. -/
def emitThenCrash (s : Signer) : Signer :=
  { s with emitted := s.next :: s.emitted }

theorem emit_before_persist_reuses :
    ¬ (emitThenCrash (emitThenCrash (init 4))).emitted.Nodup := by
  decide

/-! The assumptions, named. The results above quantify over one signer and
one trace, so two deployment assumptions are easy to miss:

* restore detection — `Inv` survives a restore only because `step` disables
  the signer on restore. A real restore is under no obligation to announce
  itself; the model *defines* it as announced.
* single live instance — the model contains exactly one `Signer`, so there
  is no second evolving copy of the same durable past.

Both are stated below as named, checkable predicates; the no-reuse result
is restated with them as hypotheses; and the constructions after this
section show each one is load-bearing: drop either and reuse is reachable. -/

/-- Restore detection, as a property of a step function: every restore
leaves the signer disabled, whatever counter it brings back. -/
def RestoreDetected (f : Signer → Event → Signer) : Prop :=
  ∀ (s : Signer) (k : Nat), (f s (.restore k)).enabled = false

/-- The model's `step` detects restores — by definition, since its restore
case sets `enabled := false`. A modelling choice, not a fact about backups,
storage or hardware. -/
theorem restore_detected : RestoreDetected step := by
  intro s k
  rfl

/-- No one-time index is ever released twice, with the restore-detection
assumption named as a hypothesis. The hypothesis is a property of `step`
itself (proved as `restore_detected`); naming it keeps the dependence
visible in the statement and stops the statement from being carried over
to a step function that does not detect restores — for `stepSilent` below
the hypothesis is false (`silent_restore_undetected`) and the conclusion
fails (`silent_rollback_reuses`). The other half of the story, a single
live instance, is the `SingleLive` hypothesis of
`clones_single_live_no_reuse` below. -/
theorem never_reuse_checked (cap : Nat) (es : List Event)
    (_h_detect : RestoreDetected step) :
    (run (init cap) es).emitted.Nodup :=
  never_reuse cap es

/-! Silent rollback: a restore the signer cannot see. `trustingRestore`
above is this flaw as a one-off function; here it is a step function, so a
silent restore is a trace event that interleaves with ordinary events. -/

/-- Like `step`, except a restore does NOT disable the signer: the counter
rolls back to the backed-up value and signing continues. -/
def stepSilent (s : Signer) : Event → Signer
  | .restore k => { s with next := k, pending := none }
  | ev => step s ev

def runSilent (s : Signer) (es : List Event) : Signer :=
  es.foldl stepSilent s

/-- `stepSilent` does not detect restores: after one, the signer is still
enabled. -/
theorem silent_restore_undetected : ¬ RestoreDetected stepSilent := by
  intro h
  have h2 := h (init 4) 0
  simp [stepSilent, init] at h2

/-- Unsafe: after index 0 is released, a silent restore rolls the counter
back to 0, and index 0 is released a second time. -/
theorem silent_rollback_reuses :
    ¬ (runSilent (init 4)
        [.reserve, .emit, .restore 0, .reserve, .emit]).emitted.Nodup := by
  decide

/-! Characterising what an event releases, for the clone model below. -/

/-- The index an event releases from a signer, if any: `emit` releases the
held index; every other event releases nothing. -/
def emitOf (s : Signer) (ev : Event) : Option Nat :=
  match ev with
  | .emit => s.pending
  | _ => none

/-- If an event releases nothing, the signer's history is unchanged. -/
theorem emitOf_eq_none {s : Signer} {ev : Event} (h : emitOf s ev = none) :
    (step s ev).emitted = s.emitted := by
  cases ev with
  | reserve =>
    simp only [step]
    split <;> rfl
  | emit =>
    have hp : s.pending = none := h
    simp [step, hp]
  | crash => rfl
  | restore k => rfl

/-- If an event releases an index, the event is `emit`, the index is the
held one, and it lands on the signer's history. -/
theorem emitOf_eq_some {s : Signer} {ev : Event} {i : Nat}
    (h : emitOf s ev = some i) :
    ev = .emit ∧ s.pending = some i ∧
      (step s ev).emitted = i :: s.emitted := by
  cases ev with
  | reserve =>
    have h0 : emitOf s .reserve = none := rfl
    rw [h0] at h
    cases h
  | emit =>
    have hp : s.pending = some i := h
    refine ⟨rfl, hp, ?_⟩
    simp [step, hp]
  | crash =>
    have h0 : emitOf s .crash = none := rfl
    rw [h0] at h
    cases h
  | restore k =>
    have h0 : emitOf s (.restore k) = none := rfl
    rw [h0] at h
    cases h

/-! Two clones of one signer: the single-live-instance assumption dropped. -/

/-- Two signer instances cloned from the same durable state, plus a ghost
history of every index released by either clone since the cloning (newest
first). Each component keeps its own `emitted` list — both contain the
shared pre-clone history — so `released` is the pair-level history: it
counts each post-clone release once. -/
structure ClonePair where
  a : Signer
  b : Signer
  released : List Nat

/-- Clone a signer: both instances start from exactly the same state —
same counter, same cap, same held index, same history. -/
def clone (s : Signer) : ClonePair := ⟨s, s, []⟩

inductive CloneEvent where
  /-- Deliver an event to the left clone. -/
  | left (ev : Event)
  /-- Deliver an event to the right clone. -/
  | right (ev : Event)
deriving DecidableEq

def stepClone (p : ClonePair) : CloneEvent → ClonePair
  | .left ev =>
    ⟨step p.a ev, p.b,
      match emitOf p.a ev with
      | some i => i :: p.released
      | none => p.released⟩
  | .right ev =>
    ⟨p.a, step p.b ev,
      match emitOf p.b ev with
      | some i => i :: p.released
      | none => p.released⟩

def runClone (p : ClonePair) (es : List CloneEvent) : ClonePair :=
  es.foldl stepClone p

/-- Single live instance, as a property of a clone trace: every event is
delivered to the left clone. The right clone may exist — a backup image,
a restored copy — but it is never run. -/
def SingleLive (es : List CloneEvent) : Prop :=
  ∀ e ∈ es, ∃ ev, e = .left ev

/-- The trace used below: a signer that has already released index 0 is
cloned, then each clone in turn reserves and releases. -/
def cloneTrace : List CloneEvent :=
  [.left .reserve, .left .emit, .right .reserve, .right .emit]

/-- The cloned system after `cloneTrace`. -/
def clonedRun : ClonePair :=
  runClone (clone (run (init 4) [.reserve, .emit])) cloneTrace

/-- Unsafe: the two clones release the same one-time index. A concrete
trace, machine-checked by `decide`: both clones inherit counter 1, both
hold and release index 1, and the pair's ghost history is `[1, 1]`. -/
theorem clones_reuse_index : ¬ clonedRun.released.Nodup := by
  decide

/-- The same fact from the components' own histories: index 1 appears in
both clones' `emitted` lists. -/
theorem clones_both_release_one :
    1 ∈ clonedRun.a.emitted ∧ 1 ∈ clonedRun.b.emitted := by
  decide

/-- The reuse trace is not single-live: it runs the right clone. -/
theorem clone_trace_not_single_live : ¬ SingleLive cloneTrace := by
  intro h
  obtain ⟨ev, hev⟩ := h (.right .reserve) (by decide)
  cases hev

/-- Helper for `clones_single_live_no_reuse`: while a clone trace stays
single-live, the right clone never moves, the left clone keeps its
invariant, and the pair's ghost history stays inside the left clone's own
history, inheriting its strict decrease. -/
theorem run_clone_left_only (b : Signer) :
    ∀ (a : Signer) (released : List Nat) (es : List CloneEvent),
      SingleLive es → Inv a → (∀ e ∈ released, e ∈ a.emitted) →
        released.Pairwise (· > ·) →
        (runClone ⟨a, b, released⟩ es).released.Pairwise (· > ·) ∧
          (runClone ⟨a, b, released⟩ es).b = b ∧
          Inv (runClone ⟨a, b, released⟩ es).a ∧
          ∀ e ∈ (runClone ⟨a, b, released⟩ es).released,
            e ∈ (runClone ⟨a, b, released⟩ es).a.emitted := by
  intro a released es
  induction es generalizing a released with
  | nil => intro _ ha hsub hdec; exact ⟨hdec, rfl, ha, hsub⟩
  | cons e es ih =>
    intro hsl ha hsub hdec
    obtain ⟨ev, rfl⟩ := hsl e List.mem_cons_self
    have hsl' : SingleLive es := fun x hx => hsl x (List.mem_cons_of_mem _ hx)
    have hsub' : ∀ e ∈ (match emitOf a ev with
        | some i => i :: released
        | none => released), e ∈ (step a ev).emitted := by
      cases hem : emitOf a ev with
      | none =>
        rw [emitOf_eq_none hem]
        exact hsub
      | some i =>
        obtain ⟨_hev, hpend, hem'⟩ := emitOf_eq_some hem
        intro e he
        have he' : e ∈ i :: released := he
        rcases List.mem_cons.mp he' with rfl | he
        · rw [hem']; exact List.mem_cons_self
        · rw [hem']; exact List.mem_cons_of_mem i (hsub e he)
    have hdec' : (match emitOf a ev with
        | some i => i :: released
        | none => released).Pairwise (· > ·) := by
      cases hem : emitOf a ev with
      | none => exact hdec
      | some i =>
        obtain ⟨_hev, hpend, _hem'⟩ := emitOf_eq_some hem
        exact List.pairwise_cons.mpr
          ⟨fun e he => (ha.held i hpend).2.2.2 e (hsub e he), hdec⟩
    have hstep : runClone ⟨a, b, released⟩ (.left ev :: es)
        = runClone ⟨step a ev, b,
            match emitOf a ev with
            | some i => i :: released
            | none => released⟩ es := rfl
    rw [hstep]
    exact ih _ _ hsl' (inv_step a ev ha) hsub' hdec'

/-- With the single-live-instance assumption restored, the cloned system
is safe: if every event is delivered to one clone, no index is released
twice. The assumption is exactly what the reuse trace violates
(`clone_trace_not_single_live`), so the two results together isolate what
the single-signer theorems were assuming: one live instance, not the
impossibility of a second copy existing. -/
theorem clones_single_live_no_reuse (s : Signer) (hs : Inv s)
    (es : List CloneEvent) (h_single : SingleLive es) :
    (runClone (clone s) es).released.Nodup := by
  have h := (run_clone_left_only s s [] es h_single hs
    (fun e he => by simp at he) (by simp)).1
  exact h.imp (fun hxy => Nat.ne_of_gt hxy)

/-! Monotonic-counter attestation: the mitigation the two named
assumptions point at. The single-signer results are safe because restores
disable the signer; the clone results are safe only under `SingleLive`.
A trusted monotonic counter — durable state that lives outside any
backup, that no event decreases and that a restore cannot set — can
discharge both. The attested step below consults it at exactly the two
points where a stale counter could otherwise be adopted or used:

* restore: a restore presenting counter value `k` is honoured — the
  signer adopts `k` and keeps its enabled flag — only when `k` has caught
  up with the trusted counter (`mono ≤ k`). Otherwise the restore is
  rejected: the signer keeps its own counter and disables.
* reserve: the local counter must have caught up with the trusted
  counter (`mono ≤ next`). A lagging clone therefore cannot reserve an
  index the other clone has already consumed; it must first present an
  attested restore that skips it past the consumed indices.

The counter advances past an index when the index is reserved, and
nothing else moves it. -/

/-- One attested step, as a transition on a signer plus the trusted
monotonic counter. The release and crash cases are the base model's. -/
def stepAttOn (s : Signer) (mono : Nat) : Event → Signer × Nat
  | .reserve =>
    if s.enabled = true ∧ s.pending = none ∧ s.next < s.cap ∧ mono ≤ s.next then
      ({ s with next := s.next + 1, pending := some s.next }, s.next + 1)
    else (s, mono)
  | .emit => (step s .emit, mono)
  | .crash => (step s .crash, mono)
  | .restore k =>
    if mono ≤ k then ({ s with next := k, pending := none }, mono)
    else ({ s with enabled := false, pending := none }, mono)

/-- A signer together with the trusted monotonic counter. The counter is
not part of the state that gets backed up or restored. -/
structure AttState where
  signer : Signer
  mono : Nat

/-- A fresh attested signer: local counter 0, trusted counter 0. -/
def initAtt (cap : Nat) : AttState := ⟨init cap, 0⟩

def stepAtt (st : AttState) (ev : Event) : AttState :=
  ⟨(stepAttOn st.signer st.mono ev).1, (stepAttOn st.signer st.mono ev).2⟩

def runAtt (st : AttState) (es : List Event) : AttState := es.foldl stepAtt st

/-- The per-signer attested invariant: the base invariant, and every
released or held index is below the trusted counter — the counter has
been advanced past each of them, so no restore the counter vouches for
can adopt one of them again. -/
structure AttInv1 (s : Signer) (mono : Nat) : Prop where
  inv : Inv s
  belowMono : ∀ e ∈ s.emitted, e < mono
  heldMono : ∀ i, s.pending = some i → i < mono

/-- The single-signer attested invariant: `AttInv1`, and the local
counter never lags the trusted one. One signer maintains this — an
honoured restore sets the local counter to a value the trusted counter
has already reached, and a rejected restore moves nothing. Two clones
cannot both maintain it; the lagging clone is the one the reserve guard
stops. -/
structure AttInv (st : AttState) : Prop where
  inv1 : AttInv1 st.signer st.mono
  monoLe : st.mono ≤ st.signer.next

theorem step_emit_next (s : Signer) : (step s .emit).next = s.next := by
  cases hp : s.pending <;> simp [step, hp]

theorem step_emit_pending (s : Signer) : (step s .emit).pending = none := by
  cases hp : s.pending <;> simp [step, hp]

/-- When an attested reserve fires, its signer half is the base model's
reserve, and the trusted counter advances to the new local counter. -/
theorem stepAttOn_reserve (s : Signer) (mono : Nat)
    (g : s.enabled = true ∧ s.pending = none ∧ s.next < s.cap ∧ mono ≤ s.next) :
    stepAttOn s mono .reserve = (step s .reserve, s.next + 1) := by
  simp [stepAttOn, step, g]

/-- An attested step preserves the per-signer invariant, and the trusted
counter never decreases. -/
theorem stepAttOn_attInv1 (s : Signer) (mono : Nat) (ev : Event)
    (h : AttInv1 s mono) :
    AttInv1 (stepAttOn s mono ev).1 (stepAttOn s mono ev).2 ∧
      mono ≤ (stepAttOn s mono ev).2 := by
  cases ev with
  | reserve =>
    by_cases g : s.enabled = true ∧ s.pending = none ∧ s.next < s.cap ∧ mono ≤ s.next
    · rw [stepAttOn_reserve s mono g]
      show AttInv1 (step s .reserve) (s.next + 1) ∧ mono ≤ s.next + 1
      refine ⟨⟨inv_step s .reserve h.inv, ?_, ?_⟩, by omega⟩
      · intro e he
        have he2 : e ∈ s.emitted := by
          have h0 : (step s .reserve).emitted = s.emitted :=
            emitOf_eq_none rfl
          rw [h0] at he
          exact he
        have h1 := h.belowMono e he2
        omega
      · intro i hi
        have hp : (step s .reserve).pending = some s.next := by
          have g3 : s.enabled = true ∧ s.pending = none ∧ s.next < s.cap :=
            ⟨g.1, g.2.1, g.2.2.1⟩
          simp [step, g3]
        rw [hp] at hi
        cases hi
        omega
    · have hstep : stepAttOn s mono .reserve = (s, mono) := by
        simp [stepAttOn, g]
      rw [hstep]
      exact ⟨h, Nat.le_refl mono⟩
  | emit =>
    show AttInv1 (step s .emit) mono ∧ mono ≤ mono
    refine ⟨⟨inv_step s .emit h.inv, ?_, ?_⟩, Nat.le_refl mono⟩
    · intro e he
      cases hp : s.pending with
      | none =>
        have h0 : (step s .emit).emitted = s.emitted := by simp [step, hp]
        rw [h0] at he
        exact h.belowMono e he
      | some i =>
        have hem : (step s .emit).emitted = i :: s.emitted := by simp [step, hp]
        rw [hem] at he
        rcases List.mem_cons.mp he with hEq | he
        · rw [hEq]
          exact h.heldMono i hp
        · exact h.belowMono e he
    · intro i hi
      rw [step_emit_pending] at hi
      cases hi
  | crash =>
    show AttInv1 (step s .crash) mono ∧ mono ≤ mono
    refine ⟨⟨inv_step s .crash h.inv, ?_, ?_⟩, Nat.le_refl mono⟩
    · intro e he
      exact h.belowMono e he
    · intro i hi
      cases hi
  | restore k =>
    by_cases hk : mono ≤ k
    · have hstep : stepAttOn s mono (.restore k)
          = ({ s with next := k, pending := none }, mono) := by
        simp [stepAttOn, hk]
      rw [hstep]
      show AttInv1 { s with next := k, pending := none } mono ∧ mono ≤ mono
      refine ⟨⟨⟨h.inv.decreasing, ?_, ?_, h.inv.budget⟩, ?_, ?_⟩, Nat.le_refl mono⟩
      · intro _ e he
        exact Nat.lt_of_lt_of_le (h.belowMono e he) hk
      · intro i hi
        cases hi
      · intro e he
        exact h.belowMono e he
      · intro i hi
        cases hi
    · have hstep : stepAttOn s mono (.restore k)
          = ({ s with enabled := false, pending := none }, mono) := by
        simp [stepAttOn, hk]
      rw [hstep]
      show AttInv1 { s with enabled := false, pending := none } mono ∧ mono ≤ mono
      refine ⟨⟨⟨h.inv.decreasing, ?_, ?_, h.inv.budget⟩, ?_, ?_⟩, Nat.le_refl mono⟩
      · intro hen
        cases hen
      · intro i hi
        cases hi
      · intro e he
        exact h.belowMono e he
      · intro i hi
        cases hi

/-- An attested step never lets the local counter lag the trusted one:
after the step, the trusted counter is at most the local counter. -/
theorem stepAttOn_mono_next (s : Signer) (mono : Nat) (ev : Event)
    (hle : mono ≤ s.next) :
    (stepAttOn s mono ev).2 ≤ (stepAttOn s mono ev).1.next := by
  cases ev with
  | reserve =>
    by_cases g : s.enabled = true ∧ s.pending = none ∧ s.next < s.cap ∧ mono ≤ s.next
    · rw [stepAttOn_reserve s mono g]
      show s.next + 1 ≤ (step s .reserve).next
      have g3 : s.enabled = true ∧ s.pending = none ∧ s.next < s.cap :=
        ⟨g.1, g.2.1, g.2.2.1⟩
      have hnext : (step s .reserve).next = s.next + 1 := by simp [step, g3]
      rw [hnext]
      exact Nat.le_refl _
    · have hstep : stepAttOn s mono .reserve = (s, mono) := by
        simp [stepAttOn, g]
      rw [hstep]
      exact hle
  | emit =>
    show mono ≤ (step s .emit).next
    rw [step_emit_next]
    exact hle
  | crash =>
    exact hle
  | restore k =>
    by_cases hk : mono ≤ k
    · have hstep : stepAttOn s mono (.restore k)
          = ({ s with next := k, pending := none }, mono) := by
        simp [stepAttOn, hk]
      rw [hstep]
      exact hk
    · have hstep : stepAttOn s mono (.restore k)
          = ({ s with enabled := false, pending := none }, mono) := by
        simp [stepAttOn, hk]
      rw [hstep]
      exact hle

theorem attInv_init (cap : Nat) : AttInv (initAtt cap) := by
  refine ⟨⟨inv_init cap, ?_, ?_⟩, Nat.zero_le _⟩
  · intro e he
    simp [initAtt, init] at he
  · intro i hi
    simp [initAtt, init] at hi

theorem attInv_step (st : AttState) (ev : Event) (h : AttInv st) :
    AttInv (stepAtt st ev) := by
  have h1 := stepAttOn_attInv1 st.signer st.mono ev h.inv1
  have h2 := stepAttOn_mono_next st.signer st.mono ev h.monoLe
  exact ⟨h1.1, h2⟩

theorem attInv_run (st : AttState) (es : List Event) (h : AttInv st) :
    AttInv (runAtt st es) := by
  induction es generalizing st with
  | nil => exact h
  | cons e es ih => exact ih _ (attInv_step st e h)

/-- With the attestation check enforced, no one-time index is ever
released twice — the attested analogue of `never_reuse`, except that
attested restores (below) may keep signing. -/
theorem attested_never_reuse (cap : Nat) (es : List Event) :
    (runAtt (initAtt cap) es).signer.emitted.Nodup :=
  ((attInv_run _ es (attInv_init cap)).inv1.inv.decreasing).imp
    (fun h => Nat.ne_of_gt h)

/-- The silent-rollback trace of `silent_rollback_reuses`, under the
attested step: the restore presents counter 0, the trusted counter is
already at 1, the restore is rejected, and index 0 is released exactly
once. Machine-checked by `decide`. -/
theorem silent_rollback_rejected :
    (runAtt (initAtt 4)
      [.reserve, .emit, .restore 0, .reserve, .emit]).signer.emitted = [0] := by
  decide

/-- An attested restore can keep signing: the restore presents counter 1,
which the trusted counter has reached, so it is honoured, and the signer
goes on to release index 1. The base model releases nothing after any
restore (`restore_disables_stateful`); the attested model releases, but
never reuses. Machine-checked by `decide`. -/
theorem attested_restore_continues :
    (runAtt (initAtt 4)
      [.reserve, .emit, .restore 1, .reserve, .emit]).signer.emitted = [1, 0] := by
  decide

/-! Negative control: the same construction with the counter never
consulted. The trusted counter is still there and still advances — it is
simply never checked, at restore or at reserve — and the silent rollback
reuses index 0 again. The attestation check, not the counter's presence,
is what the positive results rest on. -/

/-- Like `stepAttOn`, except the trusted counter is never consulted: a
restore always adopts the presented counter, and a reserve never checks
the local counter against the trusted one. -/
def stepAttFreeOn (s : Signer) (mono : Nat) : Event → Signer × Nat
  | .reserve =>
    if s.enabled = true ∧ s.pending = none ∧ s.next < s.cap then
      ({ s with next := s.next + 1, pending := some s.next }, s.next + 1)
    else (s, mono)
  | .emit => (step s .emit, mono)
  | .crash => (step s .crash, mono)
  | .restore k => ({ s with next := k, pending := none }, mono)

def stepAttFree (st : AttState) (ev : Event) : AttState :=
  ⟨(stepAttFreeOn st.signer st.mono ev).1, (stepAttFreeOn st.signer st.mono ev).2⟩

def runAttFree (st : AttState) (es : List Event) : AttState :=
  es.foldl stepAttFree st

/-- Unsafe: with the counter never consulted, the silent-rollback trace
releases index 0 twice. Machine-checked by `decide`. -/
theorem unattested_rollback_reuses :
    ¬ (runAttFree (initAtt 4)
        [.reserve, .emit, .restore 0, .reserve, .emit]).signer.emitted.Nodup := by
  decide

/-! Two clones of one signer, sharing one trusted counter. -/

/-- Two signer instances cloned from the same durable state, one trusted
monotonic counter shared by both, and a ghost history of every index
released by either clone since the cloning (newest first). Unlike
`ClonePair`, the counter is pair-level state: it is not cloned, because
it does not live in the backed-up signer state. -/
structure AttClonePair where
  a : Signer
  b : Signer
  mono : Nat
  released : List Nat

/-- Clone a signer under a trusted counter: both instances start from
exactly the same signer state, and share the one counter. -/
def cloneAtt (s : Signer) (mono : Nat) : AttClonePair := ⟨s, s, mono, []⟩

def stepAttClone (p : AttClonePair) : CloneEvent → AttClonePair
  | .left ev =>
    ⟨(stepAttOn p.a p.mono ev).1, p.b, (stepAttOn p.a p.mono ev).2,
      match emitOf p.a ev with
      | some i => i :: p.released
      | none => p.released⟩
  | .right ev =>
    ⟨p.a, (stepAttOn p.b p.mono ev).1, (stepAttOn p.b p.mono ev).2,
      match emitOf p.b ev with
      | some i => i :: p.released
      | none => p.released⟩

def runAttClone (p : AttClonePair) (es : List CloneEvent) : AttClonePair :=
  es.foldl stepAttClone p

/-- If an attested step releases nothing, the signer's history is
unchanged. -/
theorem stepAttOn_emitted (s : Signer) (mono : Nat) (ev : Event)
    (h : emitOf s ev = none) : (stepAttOn s mono ev).1.emitted = s.emitted := by
  cases ev with
  | reserve =>
    simp only [stepAttOn]
    split <;> rfl
  | emit =>
    have hp : s.pending = none := h
    show (step s .emit).emitted = s.emitted
    simp [step, hp]
  | crash => rfl
  | restore k =>
    simp only [stepAttOn]
    split <;> rfl

/-- What an attested step can leave held: either the index that was
already held, or — a reserve that fired — the pre-reserve counter, which
the trusted counter has already reached. -/
theorem stepAttOn_pending (s : Signer) (mono : Nat) (ev : Event) {i : Nat}
    (h : (stepAttOn s mono ev).1.pending = some i) :
    s.pending = some i ∨ (i = s.next ∧ mono ≤ i) := by
  cases ev with
  | reserve =>
    by_cases g : s.enabled = true ∧ s.pending = none ∧ s.next < s.cap ∧ mono ≤ s.next
    · rw [stepAttOn_reserve s mono g] at h
      have h1 : (step s .reserve).pending = some i := h
      have hp : (step s .reserve).pending = some s.next := by
        have g3 : s.enabled = true ∧ s.pending = none ∧ s.next < s.cap :=
          ⟨g.1, g.2.1, g.2.2.1⟩
        simp [step, g3]
      rw [hp] at h1
      cases h1
      exact Or.inr ⟨rfl, g.2.2.2⟩
    · have hstep : stepAttOn s mono .reserve = (s, mono) := by
        simp [stepAttOn, g]
      rw [hstep] at h
      exact Or.inl h
  | emit =>
    have h1 : (step s .emit).pending = some i := h
    rw [step_emit_pending] at h1
    cases h1
  | crash =>
    have h1 : (step s .crash).pending = some i := h
    cases h1
  | restore k =>
    have h1 : (stepAttOn s mono (.restore k)).1.pending = none := by
      simp only [stepAttOn]
      split <;> rfl
    rw [h1] at h
    cases h

/-- The pair invariant for two clones sharing one trusted counter. The
per-signer parts are `AttInv1` for each clone against the shared counter;
the pair parts say the ghost history stays below the counter, a held
index is never already in the history, the two clones never hold the
same index, and the history has no duplicates. Note what is absent:
neither clone is required to keep its local counter at or past the
trusted one — the lagging clone is allowed to exist, it just cannot
reserve until it catches up. -/
structure AttInv2 (p : AttClonePair) : Prop where
  invA : Inv p.a
  invB : Inv p.b
  emA : ∀ e ∈ p.a.emitted, e < p.mono
  emB : ∀ e ∈ p.b.emitted, e < p.mono
  hldA : ∀ i, p.a.pending = some i → i < p.mono
  hldB : ∀ i, p.b.pending = some i → i < p.mono
  relMono : ∀ e ∈ p.released, e < p.mono
  pendNeA : ∀ i, p.a.pending = some i → i ∉ p.released
  pendNeB : ∀ i, p.b.pending = some i → i ∉ p.released
  pendNeBoth : ∀ i j, p.a.pending = some i → p.b.pending = some j → i ≠ j
  nodup : p.released.Nodup

/-- A clone pair starts in the invariant when the signer is at rest
(nothing held — the state a backup is taken from) and the trusted
counter already covers the signer's history. -/
theorem attInv2_clone {s : Signer} {mono : Nat} (hs : Inv s)
    (hem : ∀ e ∈ s.emitted, e < mono) (hq : s.pending = none) :
    AttInv2 (cloneAtt s mono) := by
  have hpend : ∀ i, s.pending = some i → i < mono := by
    intro i hi
    rw [hq] at hi
    cases hi
  refine ⟨hs, hs, hem, hem, hpend, hpend, ?_, ?_, ?_, ?_, List.nodup_nil⟩
  · intro e he
    have he1 : e ∈ ([] : List Nat) := he
    exact absurd he1 List.not_mem_nil
  · intro i _
    exact List.not_mem_nil
  · intro i _
    exact List.not_mem_nil
  · intro i j hi _
    have hi1 : s.pending = some i := hi
    rw [hq] at hi1
    cases hi1

/-- One attested step on the left clone preserves the pair invariant.
The right-clone case follows by symmetry (`attInv2_step`). -/
theorem attInv2_step_left (p : AttClonePair) (h : AttInv2 p) (ev : Event) :
    AttInv2 (stepAttClone p (.left ev)) := by
  have hstep1 := stepAttOn_attInv1 p.a p.mono ev ⟨h.invA, h.emA, h.hldA⟩
  have hA := hstep1.1
  have hm := hstep1.2
  cases hem : emitOf p.a ev with
  | none =>
    have hstep : stepAttClone p (.left ev)
        = ⟨(stepAttOn p.a p.mono ev).1, p.b, (stepAttOn p.a p.mono ev).2,
            p.released⟩ := by
      simp only [stepAttClone, hem]
    rw [hstep]
    refine ⟨hA.inv, h.invB, ?_, ?_, hA.heldMono, ?_, ?_, ?_, h.pendNeB, ?_,
      h.nodup⟩
    · intro e he
      have he1 : e ∈ (stepAttOn p.a p.mono ev).1.emitted := he
      rw [stepAttOn_emitted p.a p.mono ev hem] at he1
      exact Nat.lt_of_lt_of_le (h.emA e he1) hm
    · intro e he
      exact Nat.lt_of_lt_of_le (h.emB e he) hm
    · intro i hi
      exact Nat.lt_of_lt_of_le (h.hldB i hi) hm
    · intro e he
      exact Nat.lt_of_lt_of_le (h.relMono e he) hm
    · intro i hi
      have hi1 : (stepAttOn p.a p.mono ev).1.pending = some i := hi
      rcases stepAttOn_pending p.a p.mono ev hi1 with h1 | ⟨rfl, hmi⟩
      · exact h.pendNeA i h1
      · intro he
        exact Nat.lt_irrefl _ (Nat.lt_of_lt_of_le (h.relMono _ he) hmi)
    · intro i j hi hj
      have hi1 : (stepAttOn p.a p.mono ev).1.pending = some i := hi
      rcases stepAttOn_pending p.a p.mono ev hi1 with h1 | ⟨rfl, hmi⟩
      · exact h.pendNeBoth i j h1 hj
      · intro hEq
        subst hEq
        exact Nat.lt_irrefl _ (Nat.lt_of_lt_of_le (h.hldB _ hj) hmi)
  | some i =>
    obtain ⟨rfl, hpend, hem'⟩ := emitOf_eq_some hem
    have hstep : stepAttClone p (.left .emit)
        = ⟨step p.a .emit, p.b, p.mono, i :: p.released⟩ := by
      simp only [stepAttClone, stepAttOn, hem]
    rw [hstep]
    refine ⟨hA.inv, h.invB, ?_, h.emB, hA.heldMono, h.hldB, ?_, ?_, ?_, ?_,
      ?_⟩
    · intro e he
      have he1 : e ∈ (step p.a .emit).emitted := he
      rw [hem'] at he1
      rcases List.mem_cons.mp he1 with hEq | he1
      · rw [hEq]
        exact h.hldA i hpend
      · exact h.emA e he1
    · intro e he
      rcases List.mem_cons.mp he with hEq | he
      · rw [hEq]
        exact h.hldA i hpend
      · exact h.relMono e he
    · intro j hj
      have hj1 : (step p.a .emit).pending = some j := hj
      rw [step_emit_pending] at hj1
      cases hj1
    · intro j hj he
      rcases List.mem_cons.mp he with hEq | he
      · exact h.pendNeBoth i j hpend hj hEq.symm
      · exact h.pendNeB j hj he
    · intro j k hj _
      have hj1 : (step p.a .emit).pending = some j := hj
      rw [step_emit_pending] at hj1
      cases hj1
    · exact List.nodup_cons.mpr ⟨h.pendNeA i hpend, h.nodup⟩

/-- Swapping the two clones of an attested pair. -/
def swapAtt (p : AttClonePair) : AttClonePair := ⟨p.b, p.a, p.mono, p.released⟩

theorem attInv2_swap {p : AttClonePair} (h : AttInv2 p) : AttInv2 (swapAtt p) :=
  ⟨h.invB, h.invA, h.emB, h.emA, h.hldB, h.hldA, h.relMono, h.pendNeB,
    h.pendNeA,
    fun i j hi hj hEq => h.pendNeBoth j i hj hi hEq.symm, h.nodup⟩

theorem stepAttClone_swap (p : AttClonePair) (ev : Event) :
    stepAttClone (swapAtt p) (.left ev) = swapAtt (stepAttClone p (.right ev)) :=
  rfl

theorem attInv2_step (p : AttClonePair) (cev : CloneEvent) (h : AttInv2 p) :
    AttInv2 (stepAttClone p cev) := by
  cases cev with
  | left ev => exact attInv2_step_left p h ev
  | right ev =>
    have h1 := attInv2_step_left (swapAtt p) (attInv2_swap h) ev
    rw [stepAttClone_swap] at h1
    exact attInv2_swap h1

theorem attInv2_run (p : AttClonePair) (es : List CloneEvent)
    (h : AttInv2 p) : AttInv2 (runAttClone p es) := by
  induction es generalizing p with
  | nil => exact h
  | cons e es ih => exact ih _ (attInv2_step p e h)

/-- With the trusted counter consulted, two clones of one signer cannot
release the same one-time index on ANY trace — no `SingleLive`
hypothesis, and no restore-detection assumption: the counter is the
mechanism that replaces both. The cloned signer must be at rest
(nothing held) and the trusted counter must already cover its history,
which is exactly the state a backup-and-clone operation starts from. -/
theorem attested_clones_no_reuse {s : Signer} {mono : Nat} (hs : Inv s)
    (hem : ∀ e ∈ s.emitted, e < mono) (hq : s.pending = none)
    (es : List CloneEvent) :
    (runAttClone (cloneAtt s mono) es).released.Nodup :=
  (attInv2_run _ es (attInv2_clone hs hem hq)).nodup

/-! Negative control for the clones: the same pair construction with the
counter never consulted. -/

/-- Like `stepAttClone`, except each clone steps by `stepAttFreeOn`: the
shared counter is present and advances, but is never checked. -/
def stepAttFreeClone (p : AttClonePair) : CloneEvent → AttClonePair
  | .left ev =>
    ⟨(stepAttFreeOn p.a p.mono ev).1, p.b, (stepAttFreeOn p.a p.mono ev).2,
      match emitOf p.a ev with
      | some i => i :: p.released
      | none => p.released⟩
  | .right ev =>
    ⟨p.a, (stepAttFreeOn p.b p.mono ev).1, (stepAttFreeOn p.b p.mono ev).2,
      match emitOf p.b ev with
      | some i => i :: p.released
      | none => p.released⟩

def runAttFreeClone (p : AttClonePair) (es : List CloneEvent) : AttClonePair :=
  es.foldl stepAttFreeClone p

/-- The clone trace of `clones_reuse_index`, run on the unchecked pair:
a signer that has released index 0 is cloned under counter 1, and each
clone in turn reserves and releases. -/
def attClonedFreeRun : AttClonePair :=
  runAttFreeClone (cloneAtt (run (init 4) [.reserve, .emit]) 1) cloneTrace

/-- Unsafe: with the counter never consulted, the two clones release the
same one-time index — the pair's ghost history is `[1, 1]`, exactly as
in `clones_reuse_index`. Machine-checked by `decide`. -/
theorem unattested_clones_reuse : ¬ attClonedFreeRun.released.Nodup := by
  decide

#print axioms index_strictly_increases
#print axioms never_reuse
#print axioms within_budget
#print axioms persisted_before_release
#print axioms exhausted_refuses
#print axioms disabled_is_final
#print axioms restore_disables_stateful
#print axioms trusting_restore_reuses
#print axioms emit_before_persist_reuses
#print axioms restore_detected
#print axioms never_reuse_checked
#print axioms silent_restore_undetected
#print axioms silent_rollback_reuses
#print axioms emitOf_eq_none
#print axioms emitOf_eq_some
#print axioms clones_reuse_index
#print axioms clones_both_release_one
#print axioms clone_trace_not_single_live
#print axioms run_clone_left_only
#print axioms clones_single_live_no_reuse
#print axioms stepAttOn_attInv1
#print axioms stepAttOn_mono_next
#print axioms attInv_step
#print axioms attested_never_reuse
#print axioms silent_rollback_rejected
#print axioms attested_restore_continues
#print axioms unattested_rollback_reuses
#print axioms attInv2_step
#print axioms attested_clones_no_reuse
#print axioms unattested_clones_reuse

end Crust.ShrincsState
