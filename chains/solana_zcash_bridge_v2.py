"""Solana <-> Zcash bridge MODEL, version 2: accounting when things go wrong.

Version 1 (``chains/solana_zcash_bridge.py``) assumes finality and has no way out
for a lock that is never minted. This model adds reorgs on both chains, relayers
that stop, and refunds, and states each trust assumption separately with a proof
that dropping it breaks the accounting.

Like version 1 it is a cross-domain composite, not a sixth chain target, and its
evidence class is model proof only. There is no Sapling cryptography, adapter,
program or bridge behind it, and nothing here is post-quantum.
"""
NAME = "solana_zcash_bridge_v2"
DISPLAY = "Solana-Zcash bridge model v2 (reorgs, stalls, refunds)"
NAMESPACE = "Crust.SolanaZcashBridgeV2"
ABSTRACTS = ("Sapling cryptography, transfers inside the pool, attester signatures and keys, "
             "how Zcash would enforce the mint and cancel rules, reorgs of the relay chain, who "
             "receives a payment, which asset the notes are, fees, rent and network transport are "
             "abstracted away; no reorg below finality, honest non-faulty attesters and Sapling "
             "soundness are explicit step hypotheses; the model tracks synthetic amounts, ids and "
             "heights on two chain logs and one attestation log")

MODEL_LEAN = r"""namespace Crust.SolanaZcashBridgeV2

/-! A bridge accounting MODEL that includes failure: reorgs on both chains,
    relayers that stop, and refunds.

    Each chain is a log of records with the height at which they landed. A
    balance is always computed from the log, never stored, so a reorg is just
    "forget every record above height h" and can never leave a stale balance
    behind. Trust assumptions are hypotheses on steps, never axioms. -/

/-- A lock, note, burn or refund: an id and an amount. As in v1, a note keeps the
    id of the lock that minted it, and that id doubles as its nullifier. -/
structure Msg where
  id : Nat
  amount : Nat
deriving DecidableEq, Repr

/-- A message on a chain's log, with the height at which it landed. -/
structure Rec where
  height : Nat
  msg : Msg
deriving DecidableEq, Repr

structure Params where
  /-- Everyone allowed to sign. -/
  committee : List Nat
  /-- Signatures needed. -/
  quorum : Nat
  /-- The attesters who may sign anything. Not known to the bridge: it appears
      only in assumptions. -/
  faulty : List Nat
  /-- Blocks until a record counts as final. -/
  solanaDepth : Nat
  zcashDepth : Nat
  /-- `some t` lets the escrow refund a lock after `t` blocks with no certificate.
      `none` is the safe design; `timeout_refund_breaks_backing` says why. -/
  timeoutRefund : Option Nat
deriving DecidableEq, Repr

structure State where
  -- Solana: tip, highest final height, and the escrow program's records
  solTip : Nat
  solFinal : Nat
  locks : List Rec
  releases : List Rec
  refunds : List Rec
  -- Zcash: tip, highest final height, and the bridge's records
  zecTip : Nat
  zecFinal : Nat
  mints : List Rec
  burns : List Rec
  cancels : List Rec
  -- CLAWD Chain relay: attestations, append-only
  lockAtts : List Msg
  burnAtts : List Msg
  cancelAtts : List Msg
deriving DecidableEq, Repr

def State.init : State := ⟨0, 0, [], [], [], 0, 0, [], [], [], [], [], []⟩

def msgs (l : List Rec) : List Msg := l.map Rec.msg
def ids (l : List Rec) : List Nat := l.map (fun r => r.msg.id)
def total (l : List Rec) : Nat := (l.map (fun r => r.msg.amount)).sum
/-- The records that survive a reorg back to height `h`. -/
def upTo (h : Nat) (l : List Rec) : List Rec := l.filter (fun r => r.height ≤ h)
/-- The records of `l` whose id is not in `used`. -/
def open_ (l : List Rec) (used : List Nat) : List Rec := l.filter (fun r => !(used.contains r.msg.id))
/-- `m` is on the log at or below height `h`. -/
def FinalIn (l : List Rec) (h : Nat) (m : Msg) : Prop := ∃ r ∈ l, r.msg = m ∧ r.height ≤ h

instance (l : List Rec) (h : Nat) (m : Msg) : Decidable (FinalIn l h m) :=
  inferInstanceAs (Decidable (∃ r ∈ l, r.msg = m ∧ r.height ≤ h))

/-- What the escrow account holds. -/
def escrow (s : State) : Nat := total s.locks - (total s.releases + total s.refunds)
/-- Unspent notes in the shielded pool. -/
def supply (s : State) : Nat := total (open_ s.mints (ids s.burns))
/-- Locked, and neither minted nor refunded. -/
def awaitingMint (s : State) : Nat := total (open_ s.locks (ids s.mints ++ ids s.refunds))
/-- Burned, and not yet released. -/
def awaitingRelease (s : State) : Nat := total (open_ s.burns (ids s.releases))

/-- Enough distinct committee members signed. -/
def Quorum (p : Params) (signers : List Nat) : Prop :=
  signers.Nodup ∧ (∀ a ∈ signers, a ∈ p.committee) ∧ p.quorum ≤ signers.length

instance (p : Params) (signers : List Nat) : Decidable (Quorum p signers) :=
  inferInstanceAs (Decidable (_ ∧ _ ∧ _))

inductive Action where
  -- time and failure
  | advanceSolana
  | advanceZcash
  | reorgSolana (toHeight : Nat)
  | reorgZcash (toHeight : Nat)
  -- the way out to Zcash
  | lock (m : Msg)
  | attestLock (m : Msg) (signers : List Nat)
  | mint (m : Msg)
  -- the way back
  | burn (m : Msg) (proofOk : Bool)
  | attestBurn (m : Msg) (signers : List Nat)
  | release (m : Msg)
  -- recovery: cancel on Zcash, attest that, then refund on Solana
  | cancel (m : Msg)
  | attestCancel (m : Msg) (signers : List Nat)
  | refund (m : Msg)
  | refundByTimeout (m : Msg)
deriving DecidableEq, Repr

/-- One transition. `none` means the step is rejected. Reorgs are never rejected:
    nobody asks the bridge. -/
def apply (p : Params) (s : State) : Action → Option State
  | .advanceSolana =>
      some { s with solTip := s.solTip + 1, solFinal := max s.solFinal (s.solTip + 1 - p.solanaDepth) }
  | .advanceZcash =>
      some { s with zecTip := s.zecTip + 1, zecFinal := max s.zecFinal (s.zecTip + 1 - p.zcashDepth) }
  | .reorgSolana h =>
      some { s with solTip := min h s.solTip, locks := upTo h s.locks,
                    releases := upTo h s.releases, refunds := upTo h s.refunds }
  | .reorgZcash h =>
      some { s with zecTip := min h s.zecTip, mints := upTo h s.mints,
                    burns := upTo h s.burns, cancels := upTo h s.cancels }
  | .lock m =>
      if m.id ∉ ids s.locks then some { s with locks := ⟨s.solTip, m⟩ :: s.locks } else none
  | .attestLock m signers =>
      if Quorum p signers then some { s with lockAtts := m :: s.lockAtts } else none
  | .mint m =>
      if m ∈ s.lockAtts ∧ m.id ∉ ids s.mints ∧ m.id ∉ ids s.cancels then
        some { s with mints := ⟨s.zecTip, m⟩ :: s.mints }
      else none
  | .burn m proofOk =>
      if proofOk = true ∧ m.id ∉ ids s.burns then
        some { s with burns := ⟨s.zecTip, m⟩ :: s.burns }
      else none
  | .attestBurn m signers =>
      if Quorum p signers then some { s with burnAtts := m :: s.burnAtts } else none
  | .release m =>
      if m ∈ s.burnAtts ∧ m.id ∉ ids s.releases ∧ m.amount ≤ escrow s then
        some { s with releases := ⟨s.solTip, m⟩ :: s.releases }
      else none
  | .cancel m =>
      if m ∈ s.lockAtts ∧ m.id ∉ ids s.mints ∧ m.id ∉ ids s.cancels then
        some { s with cancels := ⟨s.zecTip, m⟩ :: s.cancels }
      else none
  | .attestCancel m signers =>
      if Quorum p signers then some { s with cancelAtts := m :: s.cancelAtts } else none
  | .refund m =>
      if m ∈ s.cancelAtts ∧ m.id ∉ ids s.refunds ∧ m.amount ≤ escrow s then
        some { s with refunds := ⟨s.solTip, m⟩ :: s.refunds }
      else none
  | .refundByTimeout m =>
      match p.timeoutRefund with
      | none => none
      | some t =>
          if t ≤ s.solTip ∧ FinalIn s.locks (s.solTip - t) m ∧ m.id ∉ ids s.refunds ∧ m.amount ≤ escrow s then
            some { s with refunds := ⟨s.solTip, m⟩ :: s.refunds }
          else none

/-! ### The assumptions, each on its own -/

/-- FINALITY. No reorg goes below a height that was already final. -/
def NoDeepReorg (s : State) : Action → Prop
  | .reorgSolana h => s.solFinal ≤ h
  | .reorgZcash h => s.zecFinal ≤ h
  | _ => True

/-- HONEST SIGNERS. An attester who is not faulty signs only what is final. -/
def HonestSigners (p : Params) (s : State) : Action → Prop
  | .attestLock m signers => ∀ a ∈ signers, a ∉ p.faulty → FinalIn s.locks s.solFinal m
  | .attestBurn m signers => ∀ a ∈ signers, a ∉ p.faulty → FinalIn s.burns s.zecFinal m
  | .attestCancel m signers => ∀ a ∈ signers, a ∉ p.faulty → FinalIn s.cancels s.zecFinal m
  | _ => True

/-- SAPLING. An accepted spend proof is for a note that was minted. -/
def SaplingSound (s : State) : Action → Prop
  | .burn m proofOk => proofOk = true → m ∈ msgs s.mints
  | _ => True

def StepSound (p : Params) (s : State) (a : Action) : Prop :=
  NoDeepReorg s a ∧ HonestSigners p s a ∧ SaplingSound s a

/-- The two choices a deployment makes: fewer faulty attesters than the quorum,
    and no refund on a timer. -/
def Sound (p : Params) : Prop := p.faulty.length < p.quorum ∧ p.timeoutRefund = none

/-- States reached from `s` when every step satisfies `A`. -/
inductive Run (p : Params) (A : State → Action → Prop) (s : State) : State → Prop where
  | refl : Run p A s s
  | step {t u : State} (a : Action) : Run p A s t → A t a → apply p t a = some u → Run p A s u

/-- Reachable with no assumption at all: any reorg, any signer, any proof. -/
def Reachable (p : Params) (s : State) : Prop := Run p (fun _ _ => True) State.init s
/-- Reachable when every step satisfies all three assumptions. -/
def Trusted (p : Params) (s : State) : Prop := Run p (StepSound p) State.init s

/-! ### Lists -/

theorem mem_ids {r : Rec} {l : List Rec} (h : r ∈ l) : r.msg.id ∈ ids l :=
  List.mem_map.mpr ⟨r, h, rfl⟩

theorem of_mem_ids {i : Nat} {l : List Rec} (h : i ∈ ids l) : ∃ r ∈ l, r.msg.id = i :=
  List.mem_map.mp h

theorem nodup_cons_ids {x : Rec} {t : List Rec} :
    (ids (x :: t)).Nodup ↔ x.msg.id ∉ ids t ∧ (ids t).Nodup := List.nodup_cons

theorem mem_upTo {r : Rec} {h : Nat} {l : List Rec} : r ∈ upTo h l ↔ r ∈ l ∧ r.height ≤ h := by
  simp [upTo]

theorem ids_upTo {i h : Nat} {l : List Rec} (hi : i ∈ ids (upTo h l)) : i ∈ ids l := by
  obtain ⟨r, hr, rfl⟩ := of_mem_ids hi
  exact mem_ids (mem_upTo.mp hr).1

theorem nodup_upTo {h : Nat} {l : List Rec} (hn : (ids l).Nodup) : (ids (upTo h l)).Nodup :=
  List.Nodup.sublist (List.Sublist.map _ List.filter_sublist) hn

theorem finalIn_upTo {l : List Rec} {f h : Nat} {m : Msg} (hf : FinalIn l f m) (hh : f ≤ h) :
    FinalIn (upTo h l) f m := by
  obtain ⟨r, hr, hm, hle⟩ := hf
  exact ⟨r, mem_upTo.mpr ⟨hr, Nat.le_trans hle hh⟩, hm, hle⟩

theorem finalIn_cons {l : List Rec} {f f' : Nat} {m : Msg} {x : Rec} (hf : FinalIn l f m)
    (hh : f ≤ f') : FinalIn (x :: l) f' m := by
  obtain ⟨r, hr, hm, hle⟩ := hf
  exact ⟨r, List.mem_cons_of_mem _ hr, hm, Nat.le_trans hle hh⟩

theorem finalIn_mono {l : List Rec} {f f' : Nat} {m : Msg} (hf : FinalIn l f m) (hh : f ≤ f') :
    FinalIn l f' m := by
  obtain ⟨r, hr, hm, hle⟩ := hf
  exact ⟨r, hr, hm, Nat.le_trans hle hh⟩

/-- Two records with one id on a log without repeats are the same record. -/
theorem rec_unique {l : List Rec} (hn : (ids l).Nodup) {a b : Rec} (ha : a ∈ l) (hb : b ∈ l)
    (h : a.msg.id = b.msg.id) : a = b := by
  induction l with
  | nil => cases ha
  | cons x t ih =>
    have hn' := nodup_cons_ids.mp hn
    rcases List.mem_cons.mp ha with hax | hat <;> rcases List.mem_cons.mp hb with hbx | hbt
    · rw [hax, hbx]
    · exact absurd (hax ▸ h ▸ mem_ids hbt) hn'.1
    · exact absurd (hbx ▸ h ▸ mem_ids hat) hn'.1
    · exact ih hn'.2 hat hbt

theorem total_remove {l : List Rec} (hn : (ids l).Nodup) {x : Rec} (hx : x ∈ l) :
    total l = x.msg.amount + total (l.filter (fun r => !(r.msg.id == x.msg.id))) := by
  induction l with
  | nil => cases hx
  | cons y t ih =>
    have hn' := nodup_cons_ids.mp hn
    rcases List.mem_cons.mp hx with rfl | hxt
    · have hf : t.filter (fun r => !(r.msg.id == x.msg.id)) = t := by
        apply List.filter_eq_self.mpr
        intro r hr
        have : r.msg.id ≠ x.msg.id := fun he => hn'.1 (he ▸ mem_ids hr)
        simp [this]
      simp [hf, total]
    · have hne : y.msg.id ≠ x.msg.id := fun he => hn'.1 (he ▸ mem_ids hxt)
      have := ih hn'.2 hxt
      simp only [total] at this ⊢
      simp [hne, this]
      omega

/-- If every record of `b` is matched in `a`, then `a` is `b` plus what `b` leaves open. -/
theorem total_split : ∀ (b a : List Rec), (ids a).Nodup → (ids b).Nodup →
    (∀ r ∈ b, r.msg ∈ msgs a) → total a = total b + total (open_ a (ids b))
  | [], a, _, _, _ => by
      have : open_ a (ids []) = a := by
        apply List.filter_eq_self.mpr; intro r _; simp [ids]
      simp [this, total]
  | x :: t, a, ha, hb, hsub => by
      have hb' := nodup_cons_ids.mp hb
      obtain ⟨y, hy, hyx⟩ := List.mem_map.mp (hsub x List.mem_cons_self)
      have hid : y.msg.id = x.msg.id := by rw [hyx]
      let a' := a.filter (fun r => !(r.msg.id == y.msg.id))
      have ha' : (ids a').Nodup := List.Nodup.sublist (List.Sublist.map _ List.filter_sublist) ha
      have hsub' : ∀ r ∈ t, r.msg ∈ msgs a' := by
        intro r hr
        obtain ⟨z, hz, hzr⟩ := List.mem_map.mp (hsub r (List.mem_cons_of_mem _ hr))
        have hne : z.msg.id ≠ y.msg.id := by
          rw [hzr, hid]; exact fun he => hb'.1 (he ▸ mem_ids hr)
        exact List.mem_map.mpr ⟨z, List.mem_filter.mpr ⟨hz, by simp [hne]⟩, hzr⟩
      have ih := total_split t a' ha' hb'.2 hsub'
      have hrem := total_remove ha hy
      have hopen : open_ a' (ids t) = open_ a (ids (x :: t)) := by
        simp only [open_, a', List.filter_filter]
        apply List.filter_congr
        intro r _
        by_cases he : r.msg.id = x.msg.id <;> simp [ids, hid, he]
      have hx : total (x :: t) = x.msg.amount + total t := by simp [total]
      have hya : y.msg.amount = x.msg.amount := by rw [hyx]
      rw [hrem, ih, hopen, hx, hya]; omega

theorem le_total {x : Rec} {l : List Rec} (h : x ∈ l) : x.msg.amount ≤ total l := by
  induction l with
  | nil => cases h
  | cons y t ih =>
    rcases List.mem_cons.mp h with rfl | h
    · simp [total]
    · have := ih h; simp [total] at *; omega

theorem length_le_of_nodup_subset : ∀ (a b : List Nat), a.Nodup → (∀ x ∈ a, x ∈ b) → a.length ≤ b.length
  | [], _, _, _ => Nat.zero_le _
  | x :: t, b, hn, hs => by
      have hn' := List.nodup_cons.mp hn
      have hx := hs x List.mem_cons_self
      have : t.length ≤ (b.erase x).length := by
        apply length_le_of_nodup_subset t _ hn'.2
        intro y hy
        have hne : y ≠ x := fun he => hn'.1 (he ▸ hy)
        exact (List.mem_erase_of_ne hne).mpr (hs y (List.mem_cons_of_mem _ hy))
      rw [List.length_erase_of_mem hx] at this
      have : 0 < b.length := List.length_pos_of_mem hx
      simp; omega

/-- With fewer faulty attesters than the quorum, every quorum has an honest signer. -/
theorem quorum_has_honest {p : Params} (hp : p.faulty.length < p.quorum) {signers : List Nat}
    (hq : Quorum p signers) : ∃ a ∈ signers, a ∉ p.faulty := by
  by_cases h : ∃ a ∈ signers, a ∉ p.faulty
  · exact h
  · have hall : ∀ a ∈ signers, a ∈ p.faulty := by
      intro a ha
      by_cases hf : a ∈ p.faulty
      · exact hf
      · exact absurd ⟨a, ha, hf⟩ h
    have := length_le_of_nodup_subset signers p.faulty hq.1 hall
    have := hq.2.2
    omega

/-! ### What holds with no assumption at all -/

/-- Ids are used once on each log, and nothing is both minted and cancelled. -/
structure Once (s : State) : Prop where
  locks : (ids s.locks).Nodup
  releases : (ids s.releases).Nodup
  refunds : (ids s.refunds).Nodup
  mints : (ids s.mints).Nodup
  burns : (ids s.burns).Nodup
  apart : ∀ i ∈ ids s.mints, i ∉ ids s.cancels

theorem once_step {p : Params} {s t : State} {a : Action} (h : Once s) (ha : apply p s a = some t) :
    Once t := by
  cases a with
  | advanceSolana => simp only [apply, Option.some.injEq] at ha; subst ha; exact ⟨h.1, h.2, h.3, h.4, h.5, h.6⟩
  | advanceZcash => simp only [apply, Option.some.injEq] at ha; subst ha; exact ⟨h.1, h.2, h.3, h.4, h.5, h.6⟩
  | reorgSolana k =>
    simp only [apply, Option.some.injEq] at ha; subst ha
    exact ⟨nodup_upTo h.1, nodup_upTo h.2, nodup_upTo h.3, h.4, h.5, h.6⟩
  | reorgZcash k =>
    simp only [apply, Option.some.injEq] at ha; subst ha
    exact ⟨h.1, h.2, h.3, nodup_upTo h.4, nodup_upTo h.5, fun i hi hc => h.6 i (ids_upTo hi) (ids_upTo hc)⟩
  | lock m =>
    simp only [apply] at ha; split at ha
    · next hc => injection ha with ha; subst ha; exact ⟨List.nodup_cons.mpr ⟨hc, h.1⟩, h.2, h.3, h.4, h.5, h.6⟩
    · contradiction
  | attestLock m q =>
    simp only [apply] at ha; split at ha
    · injection ha with ha; subst ha; exact ⟨h.1, h.2, h.3, h.4, h.5, h.6⟩
    · contradiction
  | attestBurn m q =>
    simp only [apply] at ha; split at ha
    · injection ha with ha; subst ha; exact ⟨h.1, h.2, h.3, h.4, h.5, h.6⟩
    · contradiction
  | attestCancel m q =>
    simp only [apply] at ha; split at ha
    · injection ha with ha; subst ha; exact ⟨h.1, h.2, h.3, h.4, h.5, h.6⟩
    · contradiction
  | mint m =>
    simp only [apply] at ha; split at ha
    · next hc =>
      injection ha with ha; subst ha
      refine ⟨h.1, h.2, h.3, List.nodup_cons.mpr ⟨hc.2.1, h.4⟩, h.5, ?_⟩
      intro i hi
      rcases List.mem_cons.mp hi with rfl | hi
      · exact hc.2.2
      · exact h.6 i hi
    · contradiction
  | cancel m =>
    simp only [apply] at ha; split at ha
    · next hc =>
      injection ha with ha; subst ha
      refine ⟨h.1, h.2, h.3, h.4, h.5, ?_⟩
      intro i hi hcn
      rcases List.mem_cons.mp hcn with rfl | hcn
      · exact hc.2.1 hi
      · exact h.6 i hi hcn
    · contradiction
  | burn m ok =>
    simp only [apply] at ha; split at ha
    · next hc => injection ha with ha; subst ha; exact ⟨h.1, h.2, h.3, h.4, List.nodup_cons.mpr ⟨hc.2, h.5⟩, h.6⟩
    · contradiction
  | release m =>
    simp only [apply] at ha; split at ha
    · next hc => injection ha with ha; subst ha; exact ⟨h.1, List.nodup_cons.mpr ⟨hc.2.1, h.2⟩, h.3, h.4, h.5, h.6⟩
    · contradiction
  | refund m =>
    simp only [apply] at ha; split at ha
    · next hc => injection ha with ha; subst ha; exact ⟨h.1, h.2, List.nodup_cons.mpr ⟨hc.2.1, h.3⟩, h.4, h.5, h.6⟩
    · contradiction
  | refundByTimeout m =>
    simp only [apply] at ha; split at ha
    · contradiction
    · split at ha
      · next hc => injection ha with ha; subst ha; exact ⟨h.1, h.2, List.nodup_cons.mpr ⟨hc.2.2.1, h.3⟩, h.4, h.5, h.6⟩
      · contradiction

theorem once_init : Once State.init := by constructor <;> simp [State.init, ids]

theorem once_run {p : Params} {A : State → Action → Prop} {s t : State} (hs : Once s)
    (h : Run p A s t) : Once t := by
  induction h with
  | refl => exact hs
  | step a _ _ ha ih => exact once_step ih ha

/-! ### The invariant under the assumptions -/

structure Inv (s : State) : Prop where
  once : Once s
  lockAtts : ∀ m ∈ s.lockAtts, FinalIn s.locks s.solFinal m
  burnAtts : ∀ m ∈ s.burnAtts, FinalIn s.burns s.zecFinal m
  cancelAtts : ∀ m ∈ s.cancelAtts, FinalIn s.cancels s.zecFinal m
  mints : ∀ r ∈ s.mints, r.msg ∈ s.lockAtts ∧ r.height ≤ s.zecTip
  cancels : ∀ r ∈ s.cancels, r.msg ∈ s.lockAtts ∧ r.height ≤ s.zecTip
  burns : ∀ r ∈ s.burns, FinalIn s.mints r.height r.msg ∧ r.height ≤ s.zecTip
  releases : ∀ r ∈ s.releases, r.msg ∈ s.burnAtts
  refunds : ∀ r ∈ s.refunds, r.msg ∈ s.cancelAtts
  locks : ∀ r ∈ s.locks, r.height ≤ s.solTip

theorem inv_init : Inv State.init := by
  constructor <;> first | exact once_init | simp [State.init]

theorem inv_step {p : Params} (hp : Sound p) {s t : State} {a : Action} (h : Inv s)
    (hs : StepSound p s a) (ha : apply p s a = some t) : Inv t := by
  have ho := once_step h.once ha
  obtain ⟨hdeep, hhon, hsap⟩ := hs
  cases a with
  | advanceSolana =>
    simp only [apply, Option.some.injEq] at ha; subst ha
    exact ⟨ho, fun m hm => finalIn_mono (h.lockAtts m hm) (Nat.le_max_left _ _), h.burnAtts, h.cancelAtts,
      h.mints, h.cancels, h.burns, h.releases, h.refunds, fun r hr => Nat.le_succ_of_le (h.locks r hr)⟩
  | advanceZcash =>
    simp only [apply, Option.some.injEq] at ha; subst ha
    exact ⟨ho, h.lockAtts, fun m hm => finalIn_mono (h.burnAtts m hm) (Nat.le_max_left _ _),
      fun m hm => finalIn_mono (h.cancelAtts m hm) (Nat.le_max_left _ _),
      fun r hr => ⟨(h.mints r hr).1, Nat.le_succ_of_le (h.mints r hr).2⟩,
      fun r hr => ⟨(h.cancels r hr).1, Nat.le_succ_of_le (h.cancels r hr).2⟩,
      fun r hr => ⟨(h.burns r hr).1, Nat.le_succ_of_le (h.burns r hr).2⟩, h.releases, h.refunds, h.locks⟩
  | reorgSolana k =>
    simp only [apply, Option.some.injEq] at ha; subst ha
    exact ⟨ho, fun m hm => finalIn_upTo (h.lockAtts m hm) hdeep, h.burnAtts, h.cancelAtts, h.mints, h.cancels,
      h.burns, fun r hr => h.releases r (mem_upTo.mp hr).1, fun r hr => h.refunds r (mem_upTo.mp hr).1,
      fun r hr => Nat.le_min.mpr ⟨(mem_upTo.mp hr).2, h.locks r (mem_upTo.mp hr).1⟩⟩
  | reorgZcash k =>
    simp only [apply, Option.some.injEq] at ha; subst ha
    refine ⟨ho, h.lockAtts, fun m hm => finalIn_upTo (h.burnAtts m hm) hdeep,
      fun m hm => finalIn_upTo (h.cancelAtts m hm) hdeep, ?_, ?_, ?_, h.releases, h.refunds, h.locks⟩
    · intro r hr; have hr := mem_upTo.mp hr
      exact ⟨(h.mints r hr.1).1, Nat.le_min.mpr ⟨hr.2, (h.mints r hr.1).2⟩⟩
    · intro r hr; have hr := mem_upTo.mp hr
      exact ⟨(h.cancels r hr.1).1, Nat.le_min.mpr ⟨hr.2, (h.cancels r hr.1).2⟩⟩
    · intro r hr; have hr := mem_upTo.mp hr
      exact ⟨finalIn_upTo (h.burns r hr.1).1 hr.2, Nat.le_min.mpr ⟨hr.2, (h.burns r hr.1).2⟩⟩
  | lock m =>
    simp only [apply] at ha; split at ha
    · injection ha with ha; subst ha
      refine ⟨ho, fun x hx => finalIn_cons (h.lockAtts x hx) (Nat.le_refl _), h.burnAtts, h.cancelAtts, h.mints,
        h.cancels, h.burns, h.releases, h.refunds, ?_⟩
      intro r hr
      rcases List.mem_cons.mp hr with rfl | hr
      · exact Nat.le_refl _
      · exact h.locks r hr
    · contradiction
  | attestLock m q =>
    simp only [apply] at ha; split at ha
    · next hq =>
      injection ha with ha; subst ha
      obtain ⟨x, hx, hxf⟩ := quorum_has_honest hp.1 hq
      refine ⟨ho, ?_, h.burnAtts, h.cancelAtts, fun r hr => ⟨List.mem_cons_of_mem _ (h.mints r hr).1, (h.mints r hr).2⟩,
        fun r hr => ⟨List.mem_cons_of_mem _ (h.cancels r hr).1, (h.cancels r hr).2⟩, h.burns, h.releases, h.refunds, h.locks⟩
      intro y hy
      rcases List.mem_cons.mp hy with rfl | hy
      · exact hhon x hx hxf
      · exact h.lockAtts y hy
    · contradiction
  | attestBurn m q =>
    simp only [apply] at ha; split at ha
    · next hq =>
      injection ha with ha; subst ha
      obtain ⟨x, hx, hxf⟩ := quorum_has_honest hp.1 hq
      refine ⟨ho, h.lockAtts, ?_, h.cancelAtts, h.mints, h.cancels, h.burns,
        fun r hr => List.mem_cons_of_mem _ (h.releases r hr), h.refunds, h.locks⟩
      intro y hy
      rcases List.mem_cons.mp hy with rfl | hy
      · exact hhon x hx hxf
      · exact h.burnAtts y hy
    · contradiction
  | attestCancel m q =>
    simp only [apply] at ha; split at ha
    · next hq =>
      injection ha with ha; subst ha
      obtain ⟨x, hx, hxf⟩ := quorum_has_honest hp.1 hq
      refine ⟨ho, h.lockAtts, h.burnAtts, ?_, h.mints, h.cancels, h.burns, h.releases,
        fun r hr => List.mem_cons_of_mem _ (h.refunds r hr), h.locks⟩
      intro y hy
      rcases List.mem_cons.mp hy with rfl | hy
      · exact hhon x hx hxf
      · exact h.cancelAtts y hy
    · contradiction
  | mint m =>
    simp only [apply] at ha; split at ha
    · next hc =>
      injection ha with ha; subst ha
      refine ⟨ho, h.lockAtts, h.burnAtts, h.cancelAtts, ?_, h.cancels,
        fun r hr => ⟨finalIn_cons (h.burns r hr).1 (Nat.le_refl _), (h.burns r hr).2⟩, h.releases, h.refunds, h.locks⟩
      intro r hr
      rcases List.mem_cons.mp hr with rfl | hr
      · exact ⟨hc.1, Nat.le_refl _⟩
      · exact h.mints r hr
    · contradiction
  | cancel m =>
    simp only [apply] at ha; split at ha
    · next hc =>
      injection ha with ha; subst ha
      refine ⟨ho, h.lockAtts, h.burnAtts, fun x hx => finalIn_cons (h.cancelAtts x hx) (Nat.le_refl _), h.mints, ?_,
        h.burns, h.releases, h.refunds, h.locks⟩
      intro r hr
      rcases List.mem_cons.mp hr with rfl | hr
      · exact ⟨hc.1, Nat.le_refl _⟩
      · exact h.cancels r hr
    · contradiction
  | burn m ok =>
    simp only [apply] at ha; split at ha
    · next hc =>
      injection ha with ha; subst ha
      refine ⟨ho, h.lockAtts, fun x hx => finalIn_cons (h.burnAtts x hx) (Nat.le_refl _), h.cancelAtts, h.mints, h.cancels,
        ?_, h.releases, h.refunds, h.locks⟩
      intro r hr
      rcases List.mem_cons.mp hr with rfl | hr
      · obtain ⟨q, hq, hqm⟩ := List.mem_map.mp (hsap hc.1)
        exact ⟨⟨q, hq, hqm, (h.mints q hq).2⟩, Nat.le_refl _⟩
      · exact h.burns r hr
    · contradiction
  | release m =>
    simp only [apply] at ha; split at ha
    · next hc =>
      injection ha with ha; subst ha
      refine ⟨ho, h.lockAtts, h.burnAtts, h.cancelAtts, h.mints, h.cancels, h.burns, ?_, h.refunds, h.locks⟩
      intro r hr
      rcases List.mem_cons.mp hr with rfl | hr
      · exact hc.1
      · exact h.releases r hr
    · contradiction
  | refund m =>
    simp only [apply] at ha; split at ha
    · next hc =>
      injection ha with ha; subst ha
      refine ⟨ho, h.lockAtts, h.burnAtts, h.cancelAtts, h.mints, h.cancels, h.burns, h.releases, ?_, h.locks⟩
      intro r hr
      rcases List.mem_cons.mp hr with rfl | hr
      · exact hc.1
      · exact h.refunds r hr
    · contradiction
  | refundByTimeout m => simp [apply, hp.2] at ha

theorem inv_run {p : Params} (hp : Sound p) {s t : State} (hs : Inv s) (h : Run p (StepSound p) s t) : Inv t := by
  induction h with
  | refl => exact hs
  | step a _ hsound ha ih => exact inv_step hp ih hsound ha

theorem inv_trusted {p : Params} (hp : Sound p) {s : State} (h : Trusted p s) : Inv s :=
  inv_run hp inv_init h

/-! ### Accounting, in every trusted state: mid-reorg, mid-stall, mid-refund -/

theorem lock_of_final {s : State} {m : Msg} (h : FinalIn s.locks s.solFinal m) : m ∈ msgs s.locks := by
  obtain ⟨r, hr, rfl, _⟩ := h; exact List.mem_map.mpr ⟨r, hr, rfl⟩

theorem refund_cancelled {s : State} (h : Inv s) {r : Rec} (hr : r ∈ s.refunds) :
    ∃ c ∈ s.cancels, c.msg = r.msg := by
  obtain ⟨c, hc, hm, _⟩ := h.cancelAtts _ (h.refunds r hr); exact ⟨c, hc, hm⟩

/-- A lock is never both minted and refunded. -/
theorem mint_refund_apart {s : State} (h : Inv s) : ∀ i ∈ ids s.mints, i ∉ ids s.refunds := by
  intro i hi hr
  obtain ⟨r, hr', hid⟩ := of_mem_ids hr
  obtain ⟨c, hc, hm⟩ := refund_cancelled h hr'
  exact h.once.apart _ hi (hid ▸ hm ▸ mem_ids hc)

theorem ids_append (a b : List Rec) : ids (a ++ b) = ids a ++ ids b := by simp [ids]
theorem total_append (a b : List Rec) : total (a ++ b) = total a + total b := by simp [total]

theorem locks_split {s : State} (h : Inv s) :
    total s.locks = total s.mints + total s.refunds + awaitingMint s := by
  have hn : (ids (s.mints ++ s.refunds)).Nodup := by
    rw [ids_append]
    exact List.nodup_append.mpr ⟨h.once.mints, h.once.refunds,
      fun a ha b hb he => mint_refund_apart h a ha (he ▸ hb)⟩
  have := total_split (s.mints ++ s.refunds) s.locks h.once.locks hn (by
    intro r hr
    rcases List.mem_append.mp hr with hr | hr
    · exact lock_of_final (h.lockAtts _ (h.mints r hr).1)
    · obtain ⟨c, hc, hm⟩ := refund_cancelled h hr
      exact hm ▸ lock_of_final (h.lockAtts _ (h.cancels c hc).1))
  rw [ids_append, total_append] at this
  exact this

theorem mints_split {s : State} (h : Inv s) : total s.mints = total s.burns + supply s :=
  total_split s.burns s.mints h.once.mints h.once.burns (by
    intro r hr
    obtain ⟨q, hq, hm, _⟩ := (h.burns r hr).1
    exact List.mem_map.mpr ⟨q, hq, hm⟩)

theorem burns_split {s : State} (h : Inv s) : total s.burns = total s.releases + awaitingRelease s :=
  total_split s.releases s.burns h.once.burns h.once.releases (by
    intro r hr
    obtain ⟨q, hq, hm, _⟩ := h.burnAtts _ (h.releases r hr)
    exact List.mem_map.mpr ⟨q, hq, hm⟩)

theorem accounting_inv {s : State} (h : Inv s) :
    total s.locks = awaitingMint s + supply s + awaitingRelease s + total s.releases + total s.refunds := by
  have := locks_split h; have := mints_split h; have := burns_split h; omega

theorem escrow_inv {s : State} (h : Inv s) :
    escrow s = awaitingMint s + supply s + awaitingRelease s := by
  have := accounting_inv h; unfold escrow; omega

/-! ### Headline results -/

theorem accounting (p : Params) (hp : Sound p) (s : State) (h : Trusted p s) :
    total s.locks = awaitingMint s + supply s + awaitingRelease s + total s.releases + total s.refunds :=
  accounting_inv (inv_trusted hp h)

theorem escrow_covers_every_claim (p : Params) (hp : Sound p) (s : State) (h : Trusted p s) :
    escrow s = awaitingMint s + supply s + awaitingRelease s :=
  escrow_inv (inv_trusted hp h)

theorem never_minted_and_refunded (p : Params) (hp : Sound p) (s : State) (h : Trusted p s) :
    ∀ i ∈ ids s.mints, i ∉ ids s.refunds :=
  mint_refund_apart (inv_trusted hp h)

/-- No assumption: on each chain's current log an id mints, releases and refunds at most once. -/
theorem once_each (p : Params) (s : State) (h : Reachable p s) :
    (ids s.mints).Nodup ∧ (ids s.releases).Nodup ∧ (ids s.refunds).Nodup := by
  have := once_run once_init h; exact ⟨this.mints, this.releases, this.refunds⟩

/-- No assumption: nothing is both minted and cancelled. -/
theorem never_minted_and_cancelled (p : Params) (s : State) (h : Reachable p s) :
    ∀ i ∈ ids s.mints, i ∉ ids s.cancels := (once_run once_init h).apart

/-- FINALITY at work: a final lock is still there after any allowed reorg. -/
theorem final_lock_survives_reorg (p : Params) (s t : State) (k : Nat) (m : Msg)
    (hf : FinalIn s.locks s.solFinal m) (hs : StepSound p s (.reorgSolana k))
    (ha : apply p s (.reorgSolana k) = some t) : FinalIn t.locks t.solFinal m := by
  simp only [apply, Option.some.injEq] at ha; subst ha
  exact finalIn_upTo hf hs.1

/-! ### Relayers that stop -/

/-- A step that needs no attester. -/
def NoAttester : Action → Prop
  | .attestLock _ _ => False
  | .attestBurn _ _ => False
  | .attestCancel _ _ => False
  | _ => True

theorem atts_unchanged {p : Params} {s t : State} {a : Action} (hq : NoAttester a)
    (ha : apply p s a = some t) : t.lockAtts = s.lockAtts := by
  cases a <;> simp only [apply, NoAttester] at ha hq <;>
    first
    | (injection ha with ha; subst ha; rfl)
    | (split at ha <;> first | contradiction | (injection ha with ha; subst ha; rfl)
                             | (split at ha <;> first | contradiction | (injection ha with ha; subst ha; rfl)))

/-- STALL. If the attesters stop before a final lock is attested, then for as long as they
    are gone it is neither minted nor refunded. It stays in escrow: stuck, and not lost. -/
theorem stalled_lock_is_stuck_not_lost (p : Params) (hp : Sound p) (s t : State) (m : Msg)
    (hs : Trusted p s) (hf : FinalIn s.locks s.solFinal m) (hn : m ∉ s.lockAtts)
    (h : Run p (fun u a => StepSound p u a ∧ NoAttester a) s t) :
    m ∈ msgs t.locks ∧ m.id ∉ ids t.mints ∧ m.id ∉ ids t.refunds ∧ m.amount ≤ escrow t := by
  have key : Inv t ∧ t.lockAtts = s.lockAtts ∧ FinalIn t.locks t.solFinal m := by
    induction h with
    | refl => exact ⟨inv_trusted hp hs, rfl, hf⟩
    | @step u v a _ hA ha ih =>
      obtain ⟨hi, hl, hfu⟩ := ih
      refine ⟨inv_step hp hi hA.1 ha, (atts_unchanged hA.2 ha).trans hl, ?_⟩
      have hdeep := hA.1.1
      cases a <;> simp only [apply] at ha
      case advanceSolana => injection ha with ha; subst ha; exact finalIn_mono hfu (Nat.le_max_left _ _)
      case reorgSolana k => injection ha with ha; subst ha; exact finalIn_upTo hfu hdeep
      case lock x =>
        split at ha
        · injection ha with ha; subst ha; exact finalIn_cons hfu (Nat.le_refl _)
        · contradiction
      all_goals
        first
        | (injection ha with ha; subst ha; exact hfu)
        | (split at ha <;> first | contradiction | (injection ha with ha; subst ha; exact hfu)
                                 | (split at ha <;> first | contradiction | (injection ha with ha; subst ha; exact hfu)))
  obtain ⟨hi, hl, hft⟩ := key
  have hlock := lock_of_final hft
  obtain ⟨r, hr, hrm⟩ := List.mem_map.mp hlock
  -- anything attested with this id would be this very lock
  have same : ∀ x : Msg, x ∈ t.lockAtts → x.id = m.id → False := by
    intro x hx hid
    obtain ⟨q, hq, hqx, _⟩ := hi.lockAtts x hx
    have : q = r := rec_unique hi.once.locks hq hr (by rw [hqx, hrm]; exact hid)
    exact hn (hl ▸ (by rw [← hrm, ← this, hqx]; exact hx))
  have hnm : m.id ∉ ids t.mints := by
    intro hc; obtain ⟨q, hq, hid⟩ := of_mem_ids hc
    exact same _ (hi.mints q hq).1 hid
  have hnr : m.id ∉ ids t.refunds := by
    intro hc; obtain ⟨q, hq, hid⟩ := of_mem_ids hc
    obtain ⟨c, hc, hcm⟩ := refund_cancelled hi hq
    exact same _ (hi.cancels c hc).1 (by rw [hcm]; exact hid)
  refine ⟨hlock, hnm, hnr, ?_⟩
  have hopen : r ∈ open_ t.locks (ids t.mints ++ ids t.refunds) := by
    refine List.mem_filter.mpr ⟨hr, ?_⟩
    simp [hrm, hnm, hnr]
  have := le_total hopen
  rw [hrm] at this
  rw [escrow_inv hi]; unfold awaitingMint; omega

/-! ### Recovery: what is possible once a quorum answers again -/

theorem run_trans {p : Params} {A : State → Action → Prop} {s t u : State} (h1 : Run p A s t)
    (h2 : Run p A t u) : Run p A s u := by
  induction h2 with
  | refl => exact h1
  | step a _ hA ha ih => exact Run.step a ih hA ha

/-- Let Solana run `n` more blocks. -/
def afterSolana (p : Params) (s : State) : Nat → State
  | 0 => s
  | n + 1 => let t := afterSolana p s n
             { t with solTip := t.solTip + 1, solFinal := max t.solFinal (t.solTip + 1 - p.solanaDepth) }

/-- Let Zcash run `n` more blocks. -/
def afterZcash (p : Params) (s : State) : Nat → State
  | 0 => s
  | n + 1 => let t := afterZcash p s n
             { t with zecTip := t.zecTip + 1, zecFinal := max t.zecFinal (t.zecTip + 1 - p.zcashDepth) }

theorem afterSolana_run (p : Params) (s : State) (n : Nat) : Run p (StepSound p) s (afterSolana p s n) := by
  induction n with
  | zero => exact Run.refl
  | succ n ih => exact Run.step .advanceSolana ih ⟨trivial, trivial, trivial⟩ rfl

theorem afterZcash_run (p : Params) (s : State) (n : Nat) : Run p (StepSound p) s (afterZcash p s n) := by
  induction n with
  | zero => exact Run.refl
  | succ n ih => exact Run.step .advanceZcash ih ⟨trivial, trivial, trivial⟩ rfl

theorem afterSolana_keeps (p : Params) (s : State) (n : Nat) :
    (afterSolana p s n).solTip = s.solTip + n ∧ (afterSolana p s n).locks = s.locks ∧
    (afterSolana p s n).releases = s.releases ∧ (afterSolana p s n).refunds = s.refunds ∧
    (afterSolana p s n).mints = s.mints ∧ (afterSolana p s n).burns = s.burns ∧
    (afterSolana p s n).cancels = s.cancels := by
  induction n with
  | zero => simp [afterSolana]
  | succ n ih => obtain ⟨h1, h2, h3, h4, h5, h6, h7⟩ := ih; simp [afterSolana, h1, h2, h3, h4, h5, h6, h7]; omega

theorem afterZcash_keeps (p : Params) (s : State) (n : Nat) :
    (afterZcash p s n).zecTip = s.zecTip + n ∧ (afterZcash p s n).locks = s.locks ∧
    (afterZcash p s n).releases = s.releases ∧ (afterZcash p s n).refunds = s.refunds ∧
    (afterZcash p s n).mints = s.mints ∧ (afterZcash p s n).burns = s.burns ∧
    (afterZcash p s n).cancels = s.cancels := by
  induction n with
  | zero => simp [afterZcash]
  | succ n ih => obtain ⟨h1, h2, h3, h4, h5, h6, h7⟩ := ih; simp [afterZcash, h1, h2, h3, h4, h5, h6, h7]; omega

/-- After one finality depth and one block, everything already on the chain is final. -/
theorem afterSolana_final (p : Params) (s : State) :
    s.solTip ≤ (afterSolana p s (p.solanaDepth + 1)).solFinal := by
  have := (afterSolana_keeps p s p.solanaDepth).1
  simp only [afterSolana]; rw [this]; omega

theorem afterZcash_final (p : Params) (s : State) :
    s.zecTip ≤ (afterZcash p s (p.zcashDepth + 1)).zecFinal := by
  have := (afterZcash_keeps p s p.zcashDepth).1
  simp only [afterZcash]; rw [this]; omega

/-- Refund a lock whose cancellation is on Zcash. -/
theorem refund_after_cancel {p : Params} (hp : Sound p) {s : State} {m : Msg} {q : List Nat}
    (hq : Quorum p q) (hi : Inv s) (hc : m ∈ msgs s.cancels) (hr : m.id ∉ ids s.refunds) :
    ∃ t, Run p (StepSound p) s t ∧ m ∈ msgs t.refunds := by
  let u := afterZcash p s (p.zcashDepth + 1)
  have hu : Run p (StepSound p) s u := afterZcash_run p s _
  have iu : Inv u := inv_run hp hi hu
  obtain ⟨-, hul, hurel, huref, hum, hub, huc⟩ := afterZcash_keeps p s (p.zcashDepth + 1)
  obtain ⟨c, hcm, hcc⟩ := List.mem_map.mp hc
  have hfin : FinalIn u.cancels u.zecFinal m :=
    ⟨c, by rw [huc]; exact hcm, hcc, Nat.le_trans (hi.cancels c hcm).2 (afterZcash_final p s)⟩
  let v : State := { u with cancelAtts := m :: u.cancelAtts }
  have hv : Run p (StepSound p) s v :=
    Run.step (.attestCancel m q) hu ⟨trivial, fun _ _ _ => hfin, trivial⟩ (by simp [apply, hq, v])
  have iv : Inv v := inv_run hp hi hv
  -- the lock is still open, so escrow holds its amount
  have hlock : m ∈ msgs v.locks := by
    have := lock_of_final (iu.lockAtts _ (iu.cancels c (by rw [huc]; exact hcm)).1)
    rw [hcc] at this; exact this
  obtain ⟨r, hrl, hrm⟩ := List.mem_map.mp hlock
  have hnm : m.id ∉ ids v.mints := fun hm => iv.once.apart _ hm (by
    show m.id ∈ ids u.cancels; rw [huc, ← hcc]; exact mem_ids hcm)
  have hnr : m.id ∉ ids v.refunds := by show m.id ∉ ids u.refunds; rw [huref]; exact hr
  have hopen : r ∈ open_ v.locks (ids v.mints ++ ids v.refunds) :=
    List.mem_filter.mpr ⟨hrl, by simp [hrm, hnm, hnr]⟩
  have hle : m.amount ≤ escrow v := by
    have := le_total hopen; rw [hrm] at this; rw [escrow_inv iv]; unfold awaitingMint; omega
  refine ⟨{ v with refunds := ⟨v.solTip, m⟩ :: v.refunds }, ?_, by simp [msgs]⟩
  exact Run.step (.refund m) hv ⟨trivial, trivial, trivial⟩ (by
    have : m ∈ v.cancelAtts := List.mem_cons_self
    simp [apply, this, hnr, hle])

/-- RECOVERY, outbound. From any trusted state, however long the stall: if a quorum answers
    and both chains keep producing blocks, a lock that was not minted can be refunded. -/
theorem unminted_lock_can_be_refunded (p : Params) (hp : Sound p) (s : State) (m : Msg) (q : List Nat)
    (hs : Trusted p s) (hq : Quorum p q) (hl : m ∈ msgs s.locks) (hm : m.id ∉ ids s.mints)
    (hr : m.id ∉ ids s.refunds) : ∃ t, Run p (StepSound p) s t ∧ m ∈ msgs t.refunds := by
  have hi := inv_trusted hp hs
  -- wait for the lock to be final and attest it
  let u := afterSolana p s (p.solanaDepth + 1)
  have hu : Run p (StepSound p) s u := afterSolana_run p s _
  obtain ⟨-, hul, -, huref, hum, -, huc⟩ := afterSolana_keeps p s (p.solanaDepth + 1)
  obtain ⟨r, hrl, hrm⟩ := List.mem_map.mp hl
  have hfin : FinalIn u.locks u.solFinal m :=
    ⟨r, by rw [hul]; exact hrl, hrm, Nat.le_trans (hi.locks r hrl) (afterSolana_final p s)⟩
  let v : State := { u with lockAtts := m :: u.lockAtts }
  have hv : Run p (StepSound p) s v :=
    Run.step (.attestLock m q) hu ⟨trivial, fun _ _ _ => hfin, trivial⟩ (by simp [apply, hq, v])
  have iv : Inv v := inv_run hp hi hv
  have hnm : m.id ∉ ids v.mints := by show m.id ∉ ids u.mints; rw [hum]; exact hm
  have hnr : m.id ∉ ids v.refunds := by show m.id ∉ ids u.refunds; rw [huref]; exact hr
  by_cases hc : m.id ∈ ids v.cancels
  · -- already cancelled: the record with this id is this lock
    obtain ⟨c, hcm, hcid⟩ := of_mem_ids hc
    obtain ⟨x, hx, hxm, _⟩ := iv.lockAtts _ (iv.cancels c hcm).1
    have hrv : r ∈ v.locks := by show r ∈ u.locks; rw [hul]; exact hrl
    have hxr : x = r := rec_unique iv.once.locks hx hrv (by rw [hxm, hcid, hrm])
    have : c.msg = m := by rw [← hxm, hxr, hrm]
    obtain ⟨t, ht, hd⟩ := refund_after_cancel hp hq iv (List.mem_map.mpr ⟨c, hcm, this⟩) hnr
    exact ⟨t, run_trans hv ht, hd⟩
  · let w : State := { v with cancels := ⟨v.zecTip, m⟩ :: v.cancels }
    have hw : Run p (StepSound p) s w :=
      Run.step (.cancel m) hv ⟨trivial, trivial, trivial⟩ (by
        have : m ∈ v.lockAtts := List.mem_cons_self
        simp [apply, this, hnm, hc, w])
    obtain ⟨t, ht, hd⟩ := refund_after_cancel hp hq (inv_run hp hi hw) (by simp [msgs, w]) hnr
    exact ⟨t, run_trans hw ht, hd⟩

/-- RECOVERY, inbound. Likewise, a burn that was not released can be released. -/
theorem burn_can_be_released (p : Params) (hp : Sound p) (s : State) (m : Msg) (q : List Nat)
    (hs : Trusted p s) (hq : Quorum p q) (hb : m ∈ msgs s.burns) (hr : m.id ∉ ids s.releases) :
    ∃ t, Run p (StepSound p) s t ∧ m ∈ msgs t.releases := by
  have hi := inv_trusted hp hs
  let u := afterZcash p s (p.zcashDepth + 1)
  have hu : Run p (StepSound p) s u := afterZcash_run p s _
  obtain ⟨-, -, hurel, -, -, hub, -⟩ := afterZcash_keeps p s (p.zcashDepth + 1)
  obtain ⟨b, hbl, hbm⟩ := List.mem_map.mp hb
  have hfin : FinalIn u.burns u.zecFinal m :=
    ⟨b, by rw [hub]; exact hbl, hbm, Nat.le_trans (hi.burns b hbl).2 (afterZcash_final p s)⟩
  let v : State := { u with burnAtts := m :: u.burnAtts }
  have hv : Run p (StepSound p) s v :=
    Run.step (.attestBurn m q) hu ⟨trivial, fun _ _ _ => hfin, trivial⟩ (by simp [apply, hq, v])
  have iv : Inv v := inv_run hp hi hv
  have hnr : m.id ∉ ids v.releases := by show m.id ∉ ids u.releases; rw [hurel]; exact hr
  have hopen : b ∈ open_ v.burns (ids v.releases) :=
    List.mem_filter.mpr ⟨by show b ∈ u.burns; rw [hub]; exact hbl, by simp [hbm, hnr]⟩
  have hle : m.amount ≤ escrow v := by
    have := le_total hopen; rw [hbm] at this; rw [escrow_inv iv]; unfold awaitingRelease; omega
  refine ⟨{ v with releases := ⟨v.solTip, m⟩ :: v.releases }, ?_, by simp [msgs]⟩
  exact Run.step (.release m) hv ⟨trivial, trivial, trivial⟩ (by
    have : m ∈ v.burnAtts := List.mem_cons_self
    simp [apply, this, hnr, hle])

/-! ### Every assumption is needed

    Each trace keeps all the other assumptions and drops one. All end with notes in the pool
    that nothing in escrow backs. -/

/-- Three attesters, two signatures needed, finality after one block. -/
def demo (faulty : List Nat) (timeoutRefund : Option Nat) : Params := ⟨[1, 2, 3], 2, faulty, 1, 1, timeoutRefund⟩

/-- Follow a list of actions, checking an assumption at each step. -/
def follow (p : Params) (A : State → Action → Prop) [∀ s a, Decidable (A s a)] (s : State) :
    List Action → Option State
  | [] => some s
  | a :: as => if A s a then (apply p s a).bind (fun t => follow p A t as) else none

theorem follow_run {p : Params} {A : State → Action → Prop} [∀ s a, Decidable (A s a)] :
    ∀ (as : List Action) (s t : State), follow p A s as = some t → Run p A s t
  | [], s, t, h => by simp only [follow, Option.some.injEq] at h; subst h; exact Run.refl
  | a :: as, s, t, h => by
      simp only [follow] at h
      split at h
      · next hA =>
        cases hu : apply p s a with
        | none => simp [hu] at h
        | some u =>
          simp only [hu, Option.bind_some] at h
          exact run_trans (Run.step a Run.refl hA hu) (follow_run as u t h)
      · contradiction

instance (s : State) (a : Action) : Decidable (NoDeepReorg s a) := by
  cases a <;> simp only [NoDeepReorg] <;> infer_instance
instance (p : Params) (s : State) (a : Action) : Decidable (HonestSigners p s a) := by
  cases a <;> simp only [HonestSigners] <;> infer_instance
instance (s : State) (a : Action) : Decidable (SaplingSound s a) := by
  cases a <;> simp only [SaplingSound] <;> infer_instance
instance (p : Params) (s : State) (a : Action) : Decidable (StepSound p s a) :=
  inferInstanceAs (Decidable (_ ∧ _ ∧ _))

/-- Lock 5 at height 1, let it become final, attest it and mint it. -/
def mintFive : List Action :=
  [.advanceSolana, .lock ⟨7, 5⟩, .advanceSolana, .attestLock ⟨7, 5⟩ [1, 2], .mint ⟨7, 5⟩]

/-- The normal path exists: lock, mint, burn and release, with nothing left over. -/
theorem round_trip_exists : ∃ p s, Sound p ∧ Trusted p s ∧ ⟨7, 5⟩ ∈ msgs s.releases ∧ escrow s = 0 ∧ supply s = 0 := by
  refine ⟨demo [] none, _, ⟨by decide, rfl⟩,
    follow_run (mintFive ++ [.burn ⟨7, 5⟩ true, .advanceZcash, .attestBurn ⟨7, 5⟩ [2, 3], .release ⟨7, 5⟩]) _ _ rfl,
    by decide, by decide, by decide⟩

/-- The failure path exists, with one faulty attester: a reorg on Zcash erases the mint, the lock is
    cancelled, a reorg on Solana erases the first refund, and the refund is made again. -/
theorem reorged_then_refunded_exists : ∃ p s, Sound p ∧ p.faulty.length = 1 ∧ Trusted p s ∧
    ⟨7, 5⟩ ∈ msgs s.refunds ∧ escrow s = 0 ∧ supply s = 0 := by
  refine ⟨demo [3] none, _, ⟨by decide, rfl⟩, rfl,
    follow_run ([.advanceZcash] ++ mintFive ++ [.reorgZcash 0, .cancel ⟨7, 5⟩, .advanceZcash,
      .attestCancel ⟨7, 5⟩ [1, 3], .advanceSolana, .refund ⟨7, 5⟩, .reorgSolana 2, .refund ⟨7, 5⟩]) _ _ rfl,
    by decide, by decide, by decide⟩

/-- Without FINALITY: one deep reorg on Solana erases the lock after the mint. -/
theorem deep_reorg_breaks_backing : ∃ p s, Sound p ∧
    Run p (fun s a => HonestSigners p s a ∧ SaplingSound s a) State.init s ∧ escrow s < supply s := by
  refine ⟨demo [] none, _, ⟨by decide, rfl⟩, follow_run (mintFive ++ [.reorgSolana 0]) _ _ rfl, by decide⟩

/-- Without a limit on FAULTY attesters: as many as the quorum is already too many. -/
theorem faulty_quorum_breaks_backing : ∃ p s, p.timeoutRefund = none ∧ p.faulty.length = p.quorum ∧
    Trusted p s ∧ escrow s < supply s := by
  refine ⟨demo [1, 2] none, _, rfl, rfl,
    follow_run (mintFive ++ [.attestBurn ⟨9, 5⟩ [1, 2], .release ⟨9, 5⟩]) _ _ rfl, by decide⟩

/-- Without SAPLING soundness: one forged proof turns into someone else's escrow. -/
theorem forged_proof_breaks_backing : ∃ p s, Sound p ∧
    Run p (fun s a => NoDeepReorg s a ∧ HonestSigners p s a) State.init s ∧ escrow s < supply s := by
  refine ⟨demo [] none, _, ⟨by decide, rfl⟩,
    follow_run (mintFive ++ [.burn ⟨9, 5⟩ true, .advanceZcash, .attestBurn ⟨9, 5⟩ [1, 2], .release ⟨9, 5⟩]) _ _ rfl,
    by decide⟩

/-- With a TIMEOUT refund: every assumption holds and nobody lies. The relayers mint and then
    stop, the timer runs out, and the user has both the note and the refund. -/
theorem timeout_refund_breaks_backing : ∃ p s, p.faulty.length < p.quorum ∧ p.timeoutRefund = some 3 ∧
    Trusted p s ∧ escrow s < supply s := by
  refine ⟨demo [] (some 3), _, by decide, rfl,
    follow_run (mintFive ++ [.advanceSolana, .advanceSolana, .refundByTimeout ⟨7, 5⟩]) _ _ rfl, by decide⟩

end Crust.SolanaZcashBridgeV2
"""

SIMP_DEFS = ["apply", "escrow", "supply", "awaitingMint", "awaitingRelease",
             "total", "ids", "msgs", "upTo", "open_", "State.init"]


# ----------------------------------------------------------- Python mirror
# Messages are (id, amount). Records are (height, (id, amount)), newest first.

LOGS = {"solana": ("locks", "releases", "refunds"), "zcash": ("mints", "burns", "cancels")}


def init():
    """Python mirror of ``State.init``."""
    return {"solTip": 0, "solFinal": 0, "zecTip": 0, "zecFinal": 0,
            **{log: [] for logs in LOGS.values() for log in logs},
            "lockAtts": [], "burnAtts": [], "cancelAtts": []}


def ids(log):
    return [m[0] for _, m in log]


def total(log):
    return sum(m[1] for _, m in log)


def _open(log, used):
    return total([r for r in log if r[1][0] not in used])


def _final_in(log, height, m):
    return any(x == m and h <= height for h, x in log)


def escrow(s):
    return max(0, total(s["locks"]) - (total(s["releases"]) + total(s["refunds"])))


def supply(s):
    return _open(s["mints"], ids(s["burns"]))


def awaiting_mint(s):
    return _open(s["locks"], ids(s["mints"]) + ids(s["refunds"]))


def awaiting_release(s):
    return _open(s["burns"], ids(s["releases"]))


def _quorum(p, signers):
    return (len(set(signers)) == len(signers) and set(signers) <= set(p["committee"])
            and len(signers) >= p["quorum"])


def apply(p, s, action):
    """Python mirror of the Lean ``apply``: a new state, or None when rejected."""
    kind, *args = action
    s = {k: list(v) if isinstance(v, list) else v for k, v in s.items()}
    for chain, tip, final in (("Solana", "solTip", "solFinal"), ("Zcash", "zecTip", "zecFinal")):
        if kind == "advance" + chain:
            s[tip] += 1
            s[final] = max(s[final], s[tip] - p[chain.lower() + "Depth"])
            return s
        if kind == "reorg" + chain:
            s[tip] = min(args[0], s[tip])
            for log in LOGS[chain.lower()]:
                s[log] = [r for r in s[log] if r[0] <= args[0]]
            return s
    m = args[0]
    new = lambda log: m[0] not in ids(s[log])  # noqa: E731
    if kind in ("attestLock", "attestBurn", "attestCancel"):
        if not _quorum(p, args[1]):
            return None
        s[kind[len("attest")].lower() + kind[len("attest") + 1:] + "Atts"].insert(0, m)
        return s
    rules = {
        "lock": ("locks", "solTip", lambda: new("locks")),
        "mint": ("mints", "zecTip", lambda: m in s["lockAtts"] and new("mints") and new("cancels")),
        "cancel": ("cancels", "zecTip", lambda: m in s["lockAtts"] and new("mints") and new("cancels")),
        "burn": ("burns", "zecTip", lambda: args[1] is True and new("burns")),
        "release": ("releases", "solTip",
                    lambda: m in s["burnAtts"] and new("releases") and m[1] <= escrow(s)),
        "refund": ("refunds", "solTip",
                   lambda: m in s["cancelAtts"] and new("refunds") and m[1] <= escrow(s)),
        "refundByTimeout": ("refunds", "solTip", lambda: (
            p["timeoutRefund"] is not None and p["timeoutRefund"] <= s["solTip"]
            and _final_in(s["locks"], s["solTip"] - p["timeoutRefund"], m)
            and new("refunds") and m[1] <= escrow(s))),
    }
    if kind not in rules:
        raise ValueError(f"unknown action {kind!r}")
    log, tip, allowed = rules[kind]
    if not allowed():
        return None
    s[log].insert(0, (s[tip], m))
    return s


def broken_assumptions(p, s, action):
    """The trust assumptions this step would break, by their Lean names."""
    kind, *args = action
    if kind == "reorgSolana" and args[0] < s["solFinal"] or kind == "reorgZcash" and args[0] < s["zecFinal"]:
        return ["NoDeepReorg"]
    signed = {"attestLock": ("locks", "solFinal"), "attestBurn": ("burns", "zecFinal"),
              "attestCancel": ("cancels", "zecFinal")}
    if kind in signed:
        log, final = signed[kind]
        honest = any(a not in p["faulty"] for a in args[1])
        return ["HonestSigners"] if honest and not _final_in(s[log], s[final], args[0]) else []
    if kind == "burn" and args[1] is True and args[0] not in [m for _, m in s["mints"]]:
        return ["SaplingSound"]
    return []
