"""Solana <-> Zcash shielded bridge routed through Clawd Chain: a MODEL.

A cross-domain composite model, not a sixth chain target. Three domains
share one Lean state: a Solana escrow program's records, a Clawd Chain
relay holding quorum attestations, and the shielded note pool of
``chains/zcash.py`` (``Crust.Zcash``, reused verbatim: ``Note``,
``removeId`` and its nullifier discipline).

Evidence class: model proof only. Kernel checks over this module are
statements about the model. There is no Sapling cryptography, no live
adapter, no asset bridge and no native Zcash compiler target, and the
Sapling primitives the model abstracts are elliptic-curve, not
post-quantum. Trust assumptions are hypotheses on steps
(``StepSound``), never axioms.
"""
from . import zcash

NAME = "solana_zcash_bridge"
DISPLAY = "Solana-Zcash bridge model (via Clawd Chain)"
NAMESPACE = "Crust.SolanaZcashBridge"
ABSTRACTS = ("Sapling cryptography (note commitments, the commitment tree, "
             "spend proofs, binding signatures, nullifier derivation), attester "
             "identities and signatures, consensus, reorgs, fees, rent, CPI and "
             "network transport are abstracted away; attester honesty at "
             "finality and Sapling soundness are explicit step hypotheses; the "
             "model tracks synthetic lock records, quorum attestations, shielded "
             "note values and nullifier sets")

BRIDGE_LEAN = r"""namespace Crust.SolanaZcashBridge

open Crust.Zcash

/-! A three-domain bridge MODEL: a Solana escrow, a Clawd Chain relay
    holding quorum attestations, and the Crust.Zcash note pool. Every
    trust assumption is a hypothesis on a step (`StepSound`), never an
    axiom. Units are synthetic naturals. -/

/-- A lock recorded by the Solana escrow program: lock id and lamports. -/
structure Lock where
  id : Nat
  amount : Nat
deriving DecidableEq, Repr

/-- Model parameters: attester quorum and finality depths. -/
structure Params where
  quorum : Nat
  solanaFinality : Nat
  zcashFinality : Nat
deriving DecidableEq, Repr

structure State where
  -- Solana: escrow account and its program's records
  escrow : Nat
  lockedTotal : Nat
  released : Nat
  lockLog : List Lock
  pendingLocks : List Lock
  releasedNfs : List Nat
  -- Clawd Chain: relay attestation state
  lockAttests : List Lock
  burnAttests : List Note
  -- Zcash: shielded pool (Crust.Zcash notes and nullifier set)
  notes : List Note
  nullified : List Nat
  minted : List Nat
  burnLog : List Note
  pendingBurns : List Note
deriving DecidableEq, Repr

def State.init : State :=
  ⟨0, 0, 0, [], [], [], [], [], [], [], [], [], []⟩

inductive Action where
  | lockOnSolana (l : Lock)
  | attestLockOnClawd (l : Lock) (signers depth : Nat)
  | mintShielded (l : Lock)
  | burnShielded (b : Note) (proofOk : Bool)
  | attestBurnOnClawd (b : Note) (signers depth : Nat)
  | releaseOnSolana (b : Note)
deriving DecidableEq, Repr

def removeLock (ls : List Lock) (id : Nat) : List Lock :=
  ls.filter (fun l => !(l.id == id))

/-- One transition. `none` means the step is rejected (state unchanged). -/
def apply (p : Params) (s : State) : Action → Option State
  | .lockOnSolana l =>
      if l.id ∈ s.lockLog.map Lock.id then none
      else some { s with escrow := s.escrow + l.amount,
                         lockedTotal := s.lockedTotal + l.amount,
                         lockLog := l :: s.lockLog,
                         pendingLocks := l :: s.pendingLocks }
  | .attestLockOnClawd l signers depth =>
      if p.quorum ≤ signers ∧ p.solanaFinality ≤ depth then
        some { s with lockAttests := l :: s.lockAttests }
      else none
  | .mintShielded l =>
      if l ∈ s.lockAttests ∧ l.id ∉ s.minted then
        some { s with notes := ⟨l.id, l.amount⟩ :: s.notes,
                      minted := l.id :: s.minted,
                      pendingLocks := removeLock s.pendingLocks l.id }
      else none
  | .burnShielded b proofOk =>
      if proofOk = true ∧ b.id ∉ s.nullified then
        some { s with notes := removeId s.notes b.id,
                      nullified := b.id :: s.nullified,
                      burnLog := b :: s.burnLog,
                      pendingBurns := b :: s.pendingBurns }
      else none
  | .attestBurnOnClawd b signers depth =>
      if p.quorum ≤ signers ∧ p.zcashFinality ≤ depth then
        some { s with burnAttests := b :: s.burnAttests }
      else none
  | .releaseOnSolana b =>
      if b ∈ s.burnAttests ∧ b.id ∉ s.releasedNfs ∧ b.value ≤ s.escrow then
        some { s with escrow := s.escrow - b.value,
                      released := s.released + b.value,
                      releasedNfs := b.id :: s.releasedNfs,
                      pendingBurns := removeId s.pendingBurns b.id }
      else none

/-- Every state reachable by any sequence of accepted transitions. -/
inductive Reachable (p : Params) : State → Prop
  | init : Reachable p State.init
  | step {s s' : State} (a : Action) :
      Reachable p s → apply p s a = some s' → Reachable p s'

/-! ### Trust assumptions, as hypotheses on each step -/

/-- Honest attester quorum at finality: a quorum attestation of a Solana
    lock at depth ≥ solanaFinality names a lock the escrow program
    really recorded. -/
def QuorumHonestSolana (p : Params) (s : State) : Action → Prop
  | .attestLockOnClawd l signers depth =>
      p.quorum ≤ signers → p.solanaFinality ≤ depth → l ∈ s.lockLog
  | _ => True

/-- Honest attester quorum at finality on the Zcash side. -/
def QuorumHonestZcash (p : Params) (s : State) : Action → Prop
  | .attestBurnOnClawd b signers depth =>
      p.quorum ≤ signers → p.zcashFinality ≤ depth → b ∈ s.burnLog
  | _ => True

/-- Sapling soundness, abstracted: an accepted spend proof and binding
    signature (`proofOk`) imply the burned note is an unspent note of
    exactly that value in the pool. -/
def SaplingSound (s : State) : Action → Prop
  | .burnShielded b proofOk => proofOk = true → b ∈ s.notes
  | _ => True

def StepSound (p : Params) (s : State) (a : Action) : Prop :=
  QuorumHonestSolana p s a ∧ QuorumHonestZcash p s a ∧ SaplingSound s a

/-- States reachable when every step satisfies the trust assumptions. -/
inductive TrustedReachable (p : Params) : State → Prop
  | init : TrustedReachable p State.init
  | step {s s' : State} (a : Action) :
      TrustedReachable p s → StepSound p s a → apply p s a = some s' →
      TrustedReachable p s'

/-! ### Accounting -/

def pendingMint (s : State) : Nat := (s.pendingLocks.map Lock.amount).sum
def shieldedSupply (s : State) : Nat := (s.notes.map Note.value).sum
def pendingRelease (s : State) : Nat := (s.pendingBurns.map Note.value).sum

structure Inv (s : State) : Prop where
  solana_books : s.lockedTotal = s.escrow + s.released
  escrow_backs : s.escrow = pendingMint s + shieldedSupply s + pendingRelease s
  pending_nodup : (s.pendingLocks.map Lock.id).Nodup
  notes_nodup : (s.notes.map Note.id).Nodup
  burns_nodup : (s.pendingBurns.map Note.id).Nodup
  notes_minted : ∀ n ∈ s.notes, n.id ∈ s.minted
  burns_nullified : ∀ b ∈ s.pendingBurns, b.id ∈ s.nullified
  pending_logged : ∀ l ∈ s.pendingLocks, l ∈ s.lockLog
  lock_attests_real : ∀ l ∈ s.lockAttests, l ∈ s.lockLog
  burn_attests_real : ∀ b ∈ s.burnAttests, b ∈ s.burnLog
  unminted_pending : ∀ l ∈ s.lockLog, l.id ∉ s.minted → l ∈ s.pendingLocks
  unreleased_pending : ∀ b ∈ s.burnLog, b.id ∉ s.releasedNfs → b ∈ s.pendingBurns
  minted_locked : ∀ id ∈ s.minted, ∃ amt, (⟨id, amt⟩ : Lock) ∈ s.lockLog
  released_burned : ∀ nf ∈ s.releasedNfs, ∃ v, (⟨nf, v⟩ : Note) ∈ s.burnLog

/-! ### Generic list lemmas -/

theorem filter_key_self {α : Type} (key : α → Nat) (l : List α) (k : Nat)
    (h : k ∉ l.map key) : l.filter (fun y => !(key y == k)) = l := by
  apply List.filter_eq_self.mpr
  intro a ha
  have hne : key a ≠ k := fun he => h (List.mem_map.mpr ⟨a, ha, he⟩)
  simp [hne]

theorem sum_filter_key {α : Type} (key val : α → Nat) :
    ∀ (l : List α) (x : α), (l.map key).Nodup → x ∈ l →
      (l.map val).sum = ((l.filter (fun y => !(key y == key x))).map val).sum + val x
  | [], _, _, hx => by simp at hx
  | y :: t, x, hnd, hx => by
      have hnd' := List.nodup_cons.mp hnd
      rcases List.mem_cons.mp hx with rfl | hxt
      · have hf := filter_key_self key t (key x) hnd'.1
        simp [hf, Nat.add_comm]
      · have hne : key y ≠ key x := by
          intro he; apply hnd'.1; rw [he]; exact List.mem_map.mpr ⟨x, hxt, rfl⟩
        have ih := sum_filter_key key val t x hnd'.2 hxt
        simp [hne, ih]
        omega

theorem nodup_filter_key {α : Type} (key : α → Nat) (p : α → Bool) (l : List α)
    (h : (l.map key).Nodup) : ((l.filter p).map key).Nodup :=
  List.Nodup.sublist (List.Sublist.map key List.filter_sublist) h

theorem mem_of_mem_filter {α : Type} {p : α → Bool} {l : List α} {x : α}
    (h : x ∈ l.filter p) : x ∈ l := (List.mem_filter.mp h).1

theorem mem_filter_key {α : Type} (key : α → Nat) {l : List α} {x : α} {k : Nat}
    (hx : x ∈ l) (hk : key x ≠ k) : x ∈ l.filter (fun y => !(key y == k)) :=
  List.mem_filter.mpr ⟨hx, by simp [hk]⟩

theorem mem_map_of_mem' {α : Type} (f : α → Nat) {l : List α} {x : α} (h : x ∈ l) :
    f x ∈ l.map f := List.mem_map.mpr ⟨x, h, rfl⟩

/-! ### Invariant: holds initially, preserved by every trusted step -/

theorem inv_init : Inv State.init := by
  refine ⟨?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_⟩ <;>
    simp [State.init, pendingMint, shieldedSupply, pendingRelease]

theorem inv_lock (s : State) (l : Lock) (hi : Inv s) (hfresh : l.id ∉ s.lockLog.map Lock.id) :
    Inv { s with escrow := s.escrow + l.amount,
                 lockedTotal := s.lockedTotal + l.amount,
                 lockLog := l :: s.lockLog,
                 pendingLocks := l :: s.pendingLocks } := by
  have hb := hi.escrow_backs
  unfold pendingMint shieldedSupply pendingRelease at hb
  refine ⟨?_, ?_, ?_, hi.notes_nodup, hi.burns_nodup, hi.notes_minted, hi.burns_nullified,
    ?_, ?_, hi.burn_attests_real, ?_, hi.unreleased_pending, ?_, hi.released_burned⟩
  · simp; have := hi.solana_books; omega
  · simp [pendingMint, shieldedSupply, pendingRelease]; omega
  · refine List.nodup_cons.mpr ⟨?_, hi.pending_nodup⟩
    intro hm
    obtain ⟨x, hx, hxid⟩ := List.mem_map.mp hm
    exact hfresh (List.mem_map.mpr ⟨x, hi.pending_logged x hx, hxid⟩)
  · intro x hx
    rcases List.mem_cons.mp hx with rfl | hx
    · exact List.mem_cons_self
    · exact List.mem_cons_of_mem _ (hi.pending_logged x hx)
  · intro x hx; exact List.mem_cons_of_mem _ (hi.lock_attests_real x hx)
  · intro x hx hm
    rcases List.mem_cons.mp hx with rfl | hx
    · exact List.mem_cons_self
    · exact List.mem_cons_of_mem _ (hi.unminted_pending x hx hm)
  · intro id hid
    obtain ⟨amt, h⟩ := hi.minted_locked id hid
    exact ⟨amt, List.mem_cons_of_mem _ h⟩

theorem inv_attest_lock (s : State) (l : Lock) (hi : Inv s) (hreal : l ∈ s.lockLog) :
    Inv { s with lockAttests := l :: s.lockAttests } := by
  refine ⟨hi.solana_books, hi.escrow_backs, hi.pending_nodup, hi.notes_nodup, hi.burns_nodup,
    hi.notes_minted, hi.burns_nullified, hi.pending_logged, ?_, hi.burn_attests_real,
    hi.unminted_pending, hi.unreleased_pending, hi.minted_locked, hi.released_burned⟩
  intro x hx
  rcases List.mem_cons.mp hx with rfl | hx
  · exact hreal
  · exact hi.lock_attests_real x hx

theorem inv_attest_burn (s : State) (b : Note) (hi : Inv s) (hreal : b ∈ s.burnLog) :
    Inv { s with burnAttests := b :: s.burnAttests } := by
  refine ⟨hi.solana_books, hi.escrow_backs, hi.pending_nodup, hi.notes_nodup, hi.burns_nodup,
    hi.notes_minted, hi.burns_nullified, hi.pending_logged, hi.lock_attests_real, ?_,
    hi.unminted_pending, hi.unreleased_pending, hi.minted_locked, hi.released_burned⟩
  intro x hx
  rcases List.mem_cons.mp hx with rfl | hx
  · exact hreal
  · exact hi.burn_attests_real x hx

theorem inv_mint (s : State) (l : Lock) (hi : Inv s) (hatt : l ∈ s.lockAttests)
    (hnew : l.id ∉ s.minted) :
    Inv { s with notes := ⟨l.id, l.amount⟩ :: s.notes,
                 minted := l.id :: s.minted,
                 pendingLocks := removeLock s.pendingLocks l.id } := by
  have hlog := hi.lock_attests_real l hatt
  have hpend := hi.unminted_pending l hlog hnew
  have hsum := sum_filter_key Lock.id Lock.amount s.pendingLocks l hi.pending_nodup hpend
  have hb := hi.escrow_backs
  unfold pendingMint shieldedSupply pendingRelease at hb
  refine ⟨hi.solana_books, ?_, ?_, ?_, hi.burns_nodup, ?_, hi.burns_nullified, ?_,
    hi.lock_attests_real, hi.burn_attests_real, ?_, hi.unreleased_pending, ?_, hi.released_burned⟩
  · simp only [pendingMint, shieldedSupply, pendingRelease, removeLock]
    simp only [List.map_cons, List.sum_cons]
    omega
  · exact nodup_filter_key Lock.id _ _ hi.pending_nodup
  · refine List.nodup_cons.mpr ⟨?_, hi.notes_nodup⟩
    intro hm
    obtain ⟨x, hx, hxid⟩ := List.mem_map.mp hm
    have hx' : x.id = l.id := hxid
    exact hnew (hx' ▸ hi.notes_minted x hx)
  · intro x hx
    rcases List.mem_cons.mp hx with rfl | hx
    · exact List.mem_cons_self
    · exact List.mem_cons_of_mem _ (hi.notes_minted x hx)
  · intro x hx; exact hi.pending_logged x (mem_of_mem_filter hx)
  · intro x hx hm
    have hne : x.id ≠ l.id := fun he => hm (he ▸ List.mem_cons_self)
    have hm' : x.id ∉ s.minted := fun h => hm (List.mem_cons_of_mem _ h)
    exact mem_filter_key Lock.id (hi.unminted_pending x hx hm') hne
  · intro id hid
    rcases List.mem_cons.mp hid with rfl | hid
    · exact ⟨l.amount, hlog⟩
    · exact hi.minted_locked id hid

theorem inv_burn (s : State) (b : Note) (hi : Inv s) (hnote : b ∈ s.notes)
    (hnew : b.id ∉ s.nullified) :
    Inv { s with notes := removeId s.notes b.id,
                 nullified := b.id :: s.nullified,
                 burnLog := b :: s.burnLog,
                 pendingBurns := b :: s.pendingBurns } := by
  have hsum := sum_filter_key Note.id Note.value s.notes b hi.notes_nodup hnote
  have hb := hi.escrow_backs
  unfold pendingMint shieldedSupply pendingRelease at hb
  refine ⟨hi.solana_books, ?_, hi.pending_nodup, ?_, ?_, ?_, ?_, hi.pending_logged,
    hi.lock_attests_real, ?_, hi.unminted_pending, ?_, hi.minted_locked, ?_⟩
  · simp only [pendingMint, shieldedSupply, pendingRelease, removeId]
    simp only [List.map_cons, List.sum_cons]
    omega
  · exact nodup_filter_key Note.id _ _ hi.notes_nodup
  · refine List.nodup_cons.mpr ⟨?_, hi.burns_nodup⟩
    intro hm
    obtain ⟨x, hx, hxid⟩ := List.mem_map.mp hm
    exact hnew (hxid ▸ hi.burns_nullified x hx)
  · intro x hx; exact hi.notes_minted x (mem_of_mem_filter hx)
  · intro x hx
    rcases List.mem_cons.mp hx with rfl | hx
    · exact List.mem_cons_self
    · exact List.mem_cons_of_mem _ (hi.burns_nullified x hx)
  · intro x hx; exact List.mem_cons_of_mem _ (hi.burn_attests_real x hx)
  · intro x hx hr
    rcases List.mem_cons.mp hx with rfl | hx
    · exact List.mem_cons_self
    · exact List.mem_cons_of_mem _ (hi.unreleased_pending x hx hr)
  · intro nf hnf
    obtain ⟨v, h⟩ := hi.released_burned nf hnf
    exact ⟨v, List.mem_cons_of_mem _ h⟩

theorem inv_release (s : State) (b : Note) (hi : Inv s) (hatt : b ∈ s.burnAttests)
    (hnew : b.id ∉ s.releasedNfs) (hle : b.value ≤ s.escrow) :
    Inv { s with escrow := s.escrow - b.value,
                 released := s.released + b.value,
                 releasedNfs := b.id :: s.releasedNfs,
                 pendingBurns := removeId s.pendingBurns b.id } := by
  have hlog := hi.burn_attests_real b hatt
  have hpend := hi.unreleased_pending b hlog hnew
  have hsum := sum_filter_key Note.id Note.value s.pendingBurns b hi.burns_nodup hpend
  have hb := hi.escrow_backs
  have hs := hi.solana_books
  unfold pendingMint shieldedSupply pendingRelease at hb
  refine ⟨?_, ?_, hi.pending_nodup, hi.notes_nodup, ?_, hi.notes_minted, ?_, hi.pending_logged,
    hi.lock_attests_real, hi.burn_attests_real, hi.unminted_pending, ?_, hi.minted_locked, ?_⟩
  · simp only; omega
  · simp only [pendingMint, shieldedSupply, pendingRelease, removeId]
    omega
  · exact nodup_filter_key Note.id _ _ hi.burns_nodup
  · intro x hx; exact hi.burns_nullified x (mem_of_mem_filter hx)
  · intro x hx hr
    have hne : x.id ≠ b.id := fun he => hr (he ▸ List.mem_cons_self)
    have hr' : x.id ∉ s.releasedNfs := fun h => hr (List.mem_cons_of_mem _ h)
    exact mem_filter_key Note.id (hi.unreleased_pending x hx hr') hne
  · intro nf hnf
    rcases List.mem_cons.mp hnf with rfl | hnf
    · exact ⟨b.value, hlog⟩
    · exact hi.released_burned nf hnf

/-- Every accepted step that satisfies the trust assumptions preserves `Inv`. -/
theorem inv_step (p : Params) (s s' : State) (a : Action) (hi : Inv s)
    (hs : StepSound p s a) (ha : apply p s a = some s') : Inv s' := by
  obtain ⟨hq1, hq2, hsap⟩ := hs
  cases a with
  | lockOnSolana l =>
      simp only [apply] at ha
      split at ha
      · contradiction
      · next h => injection ha with ha; subst ha; exact inv_lock s l hi h
  | attestLockOnClawd l signers depth =>
      simp only [apply] at ha
      split at ha
      · next h =>
          injection ha with ha; subst ha
          exact inv_attest_lock s l hi (hq1 h.1 h.2)
      · contradiction
  | mintShielded l =>
      simp only [apply] at ha
      split at ha
      · next h => injection ha with ha; subst ha; exact inv_mint s l hi h.1 h.2
      · contradiction
  | burnShielded b proofOk =>
      simp only [apply] at ha
      split at ha
      · next h => injection ha with ha; subst ha; exact inv_burn s b hi (hsap h.1) h.2
      · contradiction
  | attestBurnOnClawd b signers depth =>
      simp only [apply] at ha
      split at ha
      · next h =>
          injection ha with ha; subst ha
          exact inv_attest_burn s b hi (hq2 h.1 h.2)
      · contradiction
  | releaseOnSolana b =>
      simp only [apply] at ha
      split at ha
      · next h => injection ha with ha; subst ha; exact inv_release s b hi h.1 h.2.1 h.2.2
      · contradiction

theorem inv_of_trustedReachable (p : Params) (s : State) (h : TrustedReachable p s) : Inv s := by
  induction h with
  | init => exact inv_init
  | step a _ hs ha ih => exact inv_step p _ _ a ih hs ha

/-! ### Step-level guards (no trust assumption needed) -/

theorem mint_needs_attestation (p : Params) (s s' : State) (l : Lock)
    (h : apply p s (.mintShielded l) = some s') : l ∈ s.lockAttests ∧ l.id ∉ s.minted := by
  simp only [apply] at h
  split at h
  · next hc => exact hc
  · contradiction

theorem release_needs_attested_burn (p : Params) (s s' : State) (b : Note)
    (h : apply p s (.releaseOnSolana b) = some s') : b ∈ s.burnAttests ∧ b.id ∉ s.releasedNfs := by
  simp only [apply] at h
  split at h
  · next hc => exact ⟨hc.1, hc.2.1⟩
  · contradiction

theorem burn_needs_proof_and_fresh_nullifier (p : Params) (s s' : State) (b : Note) (ok : Bool)
    (h : apply p s (.burnShielded b ok) = some s') : ok = true ∧ b.id ∉ s.nullified := by
  simp only [apply] at h
  split at h
  · next hc => exact hc
  · contradiction

theorem attest_needs_quorum_lock (p : Params) (s s' : State) (l : Lock) (n d : Nat)
    (h : apply p s (.attestLockOnClawd l n d) = some s') : p.quorum ≤ n ∧ p.solanaFinality ≤ d := by
  simp only [apply] at h
  split at h
  · next hc => exact hc
  · contradiction

theorem attest_needs_quorum_burn (p : Params) (s s' : State) (b : Note) (n d : Nat)
    (h : apply p s (.attestBurnOnClawd b n d) = some s') : p.quorum ≤ n ∧ p.zcashFinality ≤ d := by
  simp only [apply] at h
  split at h
  · next hc => exact hc
  · contradiction

/-! ### Unconditional safety over every reachable state -/

structure Logs (s : State) : Prop where
  minted_nodup : s.minted.Nodup
  released_nodup : s.releasedNfs.Nodup
  burns_nullified : ∀ b ∈ s.burnLog, b.id ∈ s.nullified

theorem logs_step (p : Params) (s s' : State) (a : Action) (hl : Logs s)
    (ha : apply p s a = some s') : Logs s' := by
  cases a with
  | lockOnSolana l =>
      simp only [apply] at ha; split at ha
      · contradiction
      · injection ha with ha; subst ha; exact ⟨hl.minted_nodup, hl.released_nodup, hl.burns_nullified⟩
  | attestLockOnClawd l n d =>
      simp only [apply] at ha; split at ha
      · injection ha with ha; subst ha; exact ⟨hl.minted_nodup, hl.released_nodup, hl.burns_nullified⟩
      · contradiction
  | mintShielded l =>
      simp only [apply] at ha; split at ha
      · next h =>
          injection ha with ha; subst ha
          exact ⟨List.nodup_cons.mpr ⟨h.2, hl.minted_nodup⟩, hl.released_nodup, hl.burns_nullified⟩
      · contradiction
  | burnShielded b ok =>
      simp only [apply] at ha; split at ha
      · injection ha with ha; subst ha
        refine ⟨hl.minted_nodup, hl.released_nodup, ?_⟩
        intro x hx
        rcases List.mem_cons.mp hx with rfl | hx
        · exact List.mem_cons_self
        · exact List.mem_cons_of_mem _ (hl.burns_nullified x hx)
      · contradiction
  | attestBurnOnClawd b n d =>
      simp only [apply] at ha; split at ha
      · injection ha with ha; subst ha; exact ⟨hl.minted_nodup, hl.released_nodup, hl.burns_nullified⟩
      · contradiction
  | releaseOnSolana b =>
      simp only [apply] at ha; split at ha
      · next h =>
          injection ha with ha; subst ha
          exact ⟨hl.minted_nodup, List.nodup_cons.mpr ⟨h.2.1, hl.released_nodup⟩, hl.3⟩
      · contradiction

theorem logs_of_reachable (p : Params) (s : State) (h : Reachable p s) : Logs s := by
  induction h with
  | init => exact ⟨List.nodup_nil, List.nodup_nil, by simp [State.init]⟩
  | step a _ ha ih => exact logs_step p _ _ a ih ha

theorem reachable_of_trusted (p : Params) (s : State) (h : TrustedReachable p s) :
    Reachable p s := by
  induction h with
  | init => exact Reachable.init
  | step a _ _ ha ih => exact Reachable.step a ih ha

/-! ### Headline results -/

/-- (a) No double mint: over every reachable state, the shielded mint log
    holds each lock id at most once. No trust assumption. -/
theorem no_double_mint (p : Params) (s : State) (h : Reachable p s) : s.minted.Nodup :=
  (logs_of_reachable p s h).minted_nodup

/-- (a') A lock id already minted can never be minted again. -/
theorem mint_rejected_once_minted (p : Params) (s : State) (l : Lock)
    (h : l.id ∈ s.minted) : apply p s (.mintShielded l) = none := by
  simp [apply, h]

/-- (b) No replayed nullifier: each burn nullifier releases at most once. -/
theorem no_replayed_release (p : Params) (s : State) (h : Reachable p s) : s.releasedNfs.Nodup :=
  (logs_of_reachable p s h).released_nodup

/-- (b') A nullifier already used for a release is rejected. -/
theorem release_rejected_once_released (p : Params) (s : State) (b : Note)
    (h : b.id ∈ s.releasedNfs) : apply p s (.releaseOnSolana b) = none := by
  simp [apply, h]

/-- (c) Value conservation under the trust assumptions: lamports ever locked
    equal value awaiting mint + shielded supply + value awaiting release +
    lamports released, in every trusted-reachable state. -/
theorem conservation (p : Params) (s : State) (h : TrustedReachable p s) :
    s.lockedTotal = pendingMint s + shieldedSupply s + pendingRelease s + s.released := by
  have hi := inv_of_trustedReachable p s h
  have h1 := hi.solana_books
  have h2 := hi.escrow_backs
  omega

/-- (c') With nothing in flight: locked = shielded supply + released, and the
    escrow balance equals the shielded supply. -/
theorem conservation_quiescent (p : Params) (s : State) (h : TrustedReachable p s)
    (hl : s.pendingLocks = []) (hb : s.pendingBurns = []) :
    s.lockedTotal = shieldedSupply s + s.released ∧ s.escrow = shieldedSupply s := by
  have hi := inv_of_trustedReachable p s h
  have h1 := hi.solana_books
  have h2 := hi.escrow_backs
  simp [pendingMint, pendingRelease, hl, hb] at h2
  constructor <;> omega

/-- (d) Under the trust assumptions, every released nullifier was revealed
    by an accepted burn on the Zcash side (and is in the nullifier set). -/
theorem release_requires_prior_burn (p : Params) (s : State) (h : TrustedReachable p s)
    (nf : Nat) (hr : nf ∈ s.releasedNfs) :
    ∃ v, (⟨nf, v⟩ : Note) ∈ s.burnLog ∧ nf ∈ s.nullified := by
  obtain ⟨v, hv⟩ := (inv_of_trustedReachable p s h).released_burned nf hr
  exact ⟨v, hv, (logs_of_reachable p s (reachable_of_trusted p s h)).burns_nullified _ hv⟩

/-- (e) Under the trust assumptions, every minted lock id corresponds to a
    lock the Solana escrow program recorded. -/
theorem mint_requires_solana_lock (p : Params) (s : State) (h : TrustedReachable p s)
    (id : Nat) (hm : id ∈ s.minted) : ∃ amt, (⟨id, amt⟩ : Lock) ∈ s.lockLog :=
  (inv_of_trustedReachable p s h).minted_locked id hm

/-- The Sapling-soundness hypothesis is load-bearing: without it, one
    accepted burn of a note that is not in the pool breaks conservation in
    a reachable state. -/
theorem unsound_burn_breaks_conservation (p : Params) :
    ∃ s, Reachable p s ∧
      s.lockedTotal ≠ pendingMint s + shieldedSupply s + pendingRelease s + s.released :=
  ⟨_, Reachable.step (.burnShielded ⟨1, 5⟩ true) Reachable.init
        (by simp [apply, State.init]; rfl),
   by simp [pendingMint, shieldedSupply, pendingRelease, removeId]⟩

/-- The quorum hypothesis is load-bearing too: attesters who lie can release
    the whole escrow without a single burn. -/
theorem dishonest_quorum_drains_escrow (p : Params) :
    ∃ s, Reachable p s ∧ s.burnLog = [] ∧ s.escrow = 0 ∧ s.released = 5 := by
  have h1 := Reachable.step (p := p) (.lockOnSolana ⟨1, 5⟩) Reachable.init (by simp [apply, State.init]; rfl)
  have h2 := Reachable.step (.attestBurnOnClawd ⟨9, 5⟩ p.quorum p.zcashFinality) h1 (by simp [apply]; rfl)
  have h3 := Reachable.step (.releaseOnSolana ⟨9, 5⟩) h2 (by simp [apply]; rfl)
  exact ⟨_, h3, rfl, rfl, rfl⟩

end Crust.SolanaZcashBridge
"""

MODEL_LEAN = zcash.MODEL_LEAN.rstrip() + "\n\n" + BRIDGE_LEAN

SIMP_DEFS = ["apply", "removeLock", "pendingMint", "shieldedSupply",
             "pendingRelease", "State.init"]


# ----------------------------------------------------------- Python mirror

def init():
    """Python mirror of ``State.init``."""
    return {"escrow": 0, "lockedTotal": 0, "released": 0, "lockLog": [],
            "pendingLocks": [], "releasedNfs": [], "lockAttests": [],
            "burnAttests": [], "notes": [], "nullified": [], "minted": [],
            "burnLog": [], "pendingBurns": []}


def apply(params, s, action):
    """Python mirror of the Lean ``apply``. params: dict with quorum,
    solanaFinality, zcashFinality. Locks and notes are (id, amount)
    tuples. action: (kind, *args). Returns a new state dict or None."""
    kind, *args = action
    s = {k: (list(v) if isinstance(v, list) else v) for k, v in s.items()}
    if kind == "lockOnSolana":
        (lid, amt), = args
        if lid in [l[0] for l in s["lockLog"]]:
            return None
        s["escrow"] += amt
        s["lockedTotal"] += amt
        s["lockLog"].insert(0, (lid, amt))
        s["pendingLocks"].insert(0, (lid, amt))
        return s
    if kind == "attestLockOnClawd":
        lock, signers, depth = args
        if not (params["quorum"] <= signers and params["solanaFinality"] <= depth):
            return None
        s["lockAttests"].insert(0, tuple(lock))
        return s
    if kind == "mintShielded":
        lock, = args
        lock = tuple(lock)
        if not (lock in s["lockAttests"] and lock[0] not in s["minted"]):
            return None
        s["notes"].insert(0, lock)
        s["minted"].insert(0, lock[0])
        s["pendingLocks"] = [l for l in s["pendingLocks"] if l[0] != lock[0]]
        return s
    if kind == "burnShielded":
        note, proof_ok = args
        note = tuple(note)
        if not (proof_ok is True and note[0] not in s["nullified"]):
            return None
        s["notes"] = [n for n in s["notes"] if n[0] != note[0]]
        s["nullified"].insert(0, note[0])
        s["burnLog"].insert(0, note)
        s["pendingBurns"].insert(0, note)
        return s
    if kind == "attestBurnOnClawd":
        note, signers, depth = args
        if not (params["quorum"] <= signers and params["zcashFinality"] <= depth):
            return None
        s["burnAttests"].insert(0, tuple(note))
        return s
    if kind == "releaseOnSolana":
        note, = args
        note = tuple(note)
        if not (note in s["burnAttests"] and note[0] not in s["releasedNfs"]
                and note[1] <= s["escrow"]):
            return None
        s["escrow"] -= note[1]
        s["released"] += note[1]
        s["releasedNfs"].insert(0, note[0])
        s["pendingBurns"] = [b for b in s["pendingBurns"] if b[0] != note[0]]
        return s
    raise ValueError(f"unknown action {kind!r}")


def step_sound(params, s, action):
    """Python mirror of ``StepSound``: the trust assumptions for one step."""
    kind, *args = action
    if kind == "attestLockOnClawd":
        lock, signers, depth = args
        return not (params["quorum"] <= signers and params["solanaFinality"] <= depth) \
            or tuple(lock) in s["lockLog"]
    if kind == "attestBurnOnClawd":
        note, signers, depth = args
        return not (params["quorum"] <= signers and params["zcashFinality"] <= depth) \
            or tuple(note) in s["burnLog"]
    if kind == "burnShielded":
        note, proof_ok = args
        return proof_ok is not True or tuple(note) in s["notes"]
    return True


def pending_mint(s):
    return sum(a for _, a in s["pendingLocks"])


def shielded_supply(s):
    return sum(v for _, v in s["notes"])


def pending_release(s):
    return sum(v for _, v in s["pendingBurns"])
