import Std

/-!
# Hardened x402 A2A settlement model

Model-level Lean 4 account of the escrow and exact-payment invariants for
`create_escrow`, `release_escrow`, `refund_escrow`, and `record_payment`.

The model tracks abstract identities as `Nat`, checked `u64` bounds, a
single-use nonce / signature-hash ledger, and fail-closed transitions.
It does not verify signatures, talk to a facilitator, or describe a
deployed program. A kernel check here is evidence about this model only.
-/

namespace Crust.X402Settlement

def U64_BOUND : Nat := 2 ^ 64
def PENDING : Nat := 0
def RELEASED : Nat := 1
def REFUNDED : Nat := 2
def FEE_BPS_MAX : Nat := 10_000

/-- Escrow reduced to the fields the five invariants mention. -/
structure Escrow where
  sender : Nat
  recipient : Nat
  arbiter : Nat
  mint : Nat
  amount : Nat
  feeBps : Nat
  nonce : Nat
  signatureHash : Nat
  status : Nat
  expiresAt : Nat
deriving DecidableEq, Repr

/-- Exact-scheme payment binding used by `record_payment`. -/
structure Payment where
  paid : Nat
  required : Nat
  mint : Nat
  requiredMint : Nat
  payTo : Nat
  requiredPayTo : Nat
  nonce : Nat
  signatureHash : Nat
deriving DecidableEq, Repr

/-- Replay ledger: a nonce or signature hash may be consumed once. -/
structure Ledger where
  usedNonces : List Nat
  usedHashes : List Nat
deriving DecidableEq, Repr

def unused (ledger : Ledger) (nonce signatureHash : Nat) : Bool :=
  decide (nonce ∉ ledger.usedNonces ∧ signatureHash ∉ ledger.usedHashes)

def consume (ledger : Ledger) (nonce signatureHash : Nat) : Ledger :=
  { usedNonces := nonce :: ledger.usedNonces
    usedHashes := signatureHash :: ledger.usedHashes }

/-- Checked fee: `amount * feeBps` must fit in `u64`, then floor-divide by 10_000. -/
def checkedFee (amount feeBps : Nat) : Option Nat :=
  if 0 < amount ∧ amount < U64_BOUND ∧ feeBps ≤ FEE_BPS_MAX ∧
      amount * feeBps < U64_BOUND then
    some ((amount * feeBps) / FEE_BPS_MAX)
  else none

/-- Split escrow into recipient proceeds and fee. Fails closed on overflow. -/
def split (amount feeBps : Nat) : Option (Nat × Nat) :=
  match checkedFee amount feeBps with
  | none => none
  | some fee =>
    if fee ≤ amount ∧ (amount - fee) + fee = amount then
      some (amount - fee, fee)
    else none

def createEscrow (sender recipient arbiter mint amount feeBps nonce signatureHash
    expiresAt now : Nat) (ledger : Ledger) : Option (Escrow × Ledger) :=
  if sender ≠ 0 ∧ recipient ≠ 0 ∧ mint ≠ 0 ∧ 0 < amount ∧ amount < U64_BOUND ∧
      feeBps ≤ FEE_BPS_MAX ∧ now < expiresAt ∧ unused ledger nonce signatureHash = true then
    some ({ sender, recipient, arbiter, mint, amount, feeBps, nonce, signatureHash,
            status := PENDING, expiresAt }, ledger)
  else none

def releaseEscrow (escrow : Escrow) (caller recipientOwner mint now : Nat)
    (ledger : Ledger) : Option (Escrow × Nat × Nat × Ledger) :=
  if escrow.status = PENDING ∧ now < escrow.expiresAt ∧
      (caller = escrow.sender ∨ caller = escrow.arbiter) ∧
      recipientOwner = escrow.recipient ∧ mint = escrow.mint ∧
      unused ledger escrow.nonce escrow.signatureHash = true then
    match split escrow.amount escrow.feeBps with
    | none => none
    | some (recipientAmount, feeAmount) =>
      some ({ escrow with status := RELEASED }, recipientAmount, feeAmount,
            consume ledger escrow.nonce escrow.signatureHash)
  else none

def refundEscrow (escrow : Escrow) (caller refundTo now : Nat) : Option Escrow :=
  if escrow.status = PENDING ∧ escrow.expiresAt ≤ now ∧
      refundTo = escrow.sender ∧ caller = escrow.sender then
    some { escrow with status := REFUNDED }
  else none

def recordPayment (payment : Payment) (ledger : Ledger) : Option Ledger :=
  if 0 < payment.required ∧ payment.paid = payment.required ∧
      payment.mint = payment.requiredMint ∧ payment.payTo = payment.requiredPayTo ∧
      unused ledger payment.nonce payment.signatureHash = true then
    some (consume ledger payment.nonce payment.signatureHash)
  else none

/-! ## Conservation -/

theorem fee_le_amount (amount feeBps fee : Nat)
    (h : checkedFee amount feeBps = some fee) : fee ≤ amount := by
  unfold checkedFee at h
  split at h
  · next hg =>
    cases h
    have hbps : feeBps ≤ FEE_BPS_MAX := hg.2.2.1
    have hdiv : (amount * feeBps) / FEE_BPS_MAX ≤ (amount * FEE_BPS_MAX) / FEE_BPS_MAX :=
      Nat.div_le_div_right (Nat.mul_le_mul_left amount hbps)
    have hsimp : (amount * FEE_BPS_MAX) / FEE_BPS_MAX = amount :=
      Nat.mul_div_cancel amount (by decide : 0 < FEE_BPS_MAX)
    exact Nat.le_trans hdiv (Nat.le_of_eq hsimp)
  · contradiction

theorem split_conserves (amount feeBps recipient fee : Nat)
    (h : split amount feeBps = some (recipient, fee)) :
    recipient + fee = amount ∧ fee ≤ amount := by
  unfold split at h
  cases hf : checkedFee amount feeBps with
  | none => simp [hf] at h
  | some fee' =>
    simp [hf] at h
    by_cases hg : fee' ≤ amount ∧ (amount - fee') + fee' = amount
    · simp [hg] at h
      rcases h with ⟨hr, hfee⟩
      subst hr hfee
      exact ⟨hg.2, fee_le_amount amount feeBps fee' hf⟩
    · simp [hg] at h

theorem release_conserves (escrow : Escrow) (caller recipientOwner mint now : Nat)
    (ledger : Ledger) (released : Escrow) (recipientAmount feeAmount : Nat)
    (ledger' : Ledger)
    (h : releaseEscrow escrow caller recipientOwner mint now ledger =
      some (released, recipientAmount, feeAmount, ledger')) :
    recipientAmount + feeAmount = escrow.amount := by
  unfold releaseEscrow at h
  split at h
  · cases hs : split escrow.amount escrow.feeBps with
    | none => simp [hs] at h
    | some pair =>
      simp [hs] at h
      rcases h with ⟨_, hr, hf, _⟩
      rw [← hr, ← hf]
      exact (split_conserves escrow.amount escrow.feeBps pair.1 pair.2 hs).1
  · contradiction

theorem split_overflow_rejected (amount feeBps : Nat)
    (h : U64_BOUND ≤ amount * feeBps) : split amount feeBps = none := by
  have hf : checkedFee amount feeBps = none := by
    unfold checkedFee
    split
    · next hg => exact absurd hg.2.2.2 (Nat.not_lt.mpr h)
    · rfl
  simp [split, hf]

/-! ## Authorization -/

theorem unauthorized_release_rejected (escrow : Escrow) (caller recipientOwner mint now : Nat)
    (ledger : Ledger) (hs : caller ≠ escrow.sender) (ha : caller ≠ escrow.arbiter) :
    releaseEscrow escrow caller recipientOwner mint now ledger = none := by
  unfold releaseEscrow
  split
  · next hg => exact absurd (hg.2.2.1) (by simp [hs, ha])
  · rfl

theorem wrong_recipient_owner_rejected (escrow : Escrow) (caller recipientOwner mint now : Nat)
    (ledger : Ledger) (h : recipientOwner ≠ escrow.recipient) :
    releaseEscrow escrow caller recipientOwner mint now ledger = none := by
  unfold releaseEscrow
  split
  · next hg => exact absurd hg.2.2.2.1 h
  · rfl

theorem wrong_mint_release_rejected (escrow : Escrow) (caller recipientOwner mint now : Nat)
    (ledger : Ledger) (h : mint ≠ escrow.mint) :
    releaseEscrow escrow caller recipientOwner mint now ledger = none := by
  unfold releaseEscrow
  split
  · next hg => exact absurd hg.2.2.2.2.1 h
  · rfl

/-! ## Single-use replay protection -/

theorem consume_marks_nonce (ledger : Ledger) (nonce signatureHash : Nat) :
    nonce ∈ (consume ledger nonce signatureHash).usedNonces := by
  simp [consume]

theorem consume_marks_hash (ledger : Ledger) (nonce signatureHash : Nat) :
    signatureHash ∈ (consume ledger nonce signatureHash).usedHashes := by
  simp [consume]

theorem used_nonce_not_fresh (ledger : Ledger) (nonce signatureHash : Nat)
    (h : nonce ∈ ledger.usedNonces) : unused ledger nonce signatureHash = false := by
  simp [unused, h]

theorem used_hash_not_fresh (ledger : Ledger) (nonce signatureHash : Nat)
    (h : signatureHash ∈ ledger.usedHashes) : unused ledger nonce signatureHash = false := by
  simp [unused, h]

theorem replayed_release_rejected (escrow : Escrow) (caller recipientOwner mint now : Nat)
    (ledger : Ledger) (h : unused ledger escrow.nonce escrow.signatureHash = false) :
    releaseEscrow escrow caller recipientOwner mint now ledger = none := by
  unfold releaseEscrow
  split
  · next hg => simp [h] at hg
  · rfl

theorem released_cannot_release_again (escrow : Escrow) (caller recipientOwner mint now : Nat)
    (ledger : Ledger) (h : escrow.status ≠ PENDING) :
    releaseEscrow escrow caller recipientOwner mint now ledger = none := by
  unfold releaseEscrow
  split
  · next hg => exact absurd hg.1 h
  · rfl

theorem refunded_cannot_refund_again (escrow : Escrow) (caller refundTo now : Nat)
    (h : escrow.status ≠ PENDING) : refundEscrow escrow caller refundTo now = none := by
  unfold refundEscrow
  split
  · next hg => exact absurd hg.1 h
  · rfl

theorem replayed_payment_rejected (payment : Payment) (ledger : Ledger)
    (h : unused ledger payment.nonce payment.signatureHash = false) :
    recordPayment payment ledger = none := by
  unfold recordPayment
  split
  · next hg => simp [h] at hg
  · rfl

theorem recorded_payment_consumes_nonce (payment : Payment) (ledger ledger' : Ledger)
    (h : recordPayment payment ledger = some ledger') :
    unused ledger' payment.nonce payment.signatureHash = false := by
  unfold recordPayment at h
  split at h
  · cases h
    simp [unused, consume]
  · contradiction

/-! ## Timeout refund -/

theorem refund_before_expiry_rejected (escrow : Escrow) (caller refundTo now : Nat)
    (h : now < escrow.expiresAt) : refundEscrow escrow caller refundTo now = none := by
  unfold refundEscrow
  split
  · next hg => exact absurd hg.2.1 (Nat.not_le.mpr h)
  · rfl

theorem refund_not_to_sender_rejected (escrow : Escrow) (caller refundTo now : Nat)
    (h : refundTo ≠ escrow.sender) : refundEscrow escrow caller refundTo now = none := by
  unfold refundEscrow
  split
  · next hg => exact absurd hg.2.2.1 h
  · rfl

theorem refund_requires_sender (escrow : Escrow) (caller refundTo now : Nat)
    (h : caller ≠ escrow.sender) : refundEscrow escrow caller refundTo now = none := by
  unfold refundEscrow
  split
  · next hg => exact absurd hg.2.2.2 h
  · rfl

theorem timeout_refund_succeeds (escrow : Escrow) (now : Nat)
    (hp : escrow.status = PENDING) (ht : escrow.expiresAt ≤ now) :
    refundEscrow escrow escrow.sender escrow.sender now =
      some { escrow with status := REFUNDED } := by
  unfold refundEscrow
  split
  · rfl
  · next hg => exact absurd ⟨hp, ht, rfl, rfl⟩ hg

theorem release_after_expiry_rejected (escrow : Escrow) (caller recipientOwner mint now : Nat)
    (ledger : Ledger) (h : escrow.expiresAt ≤ now) :
    releaseEscrow escrow caller recipientOwner mint now ledger = none := by
  unfold releaseEscrow
  split
  · next hg => exact absurd hg.2.1 (Nat.not_lt.mpr h)
  · rfl

/-! ## Exact payment binding -/

theorem amount_mismatch_rejected (payment : Payment) (ledger : Ledger)
    (h : payment.paid ≠ payment.required) : recordPayment payment ledger = none := by
  unfold recordPayment
  split
  · next hg => exact absurd hg.2.1 h
  · rfl

theorem mint_mismatch_rejected (payment : Payment) (ledger : Ledger)
    (h : payment.mint ≠ payment.requiredMint) : recordPayment payment ledger = none := by
  unfold recordPayment
  split
  · next hg => exact absurd hg.2.2.1 h
  · rfl

theorem pay_to_mismatch_rejected (payment : Payment) (ledger : Ledger)
    (h : payment.payTo ≠ payment.requiredPayTo) : recordPayment payment ledger = none := by
  unfold recordPayment
  split
  · next hg => exact absurd hg.2.2.2.1 h
  · rfl

theorem zero_required_rejected (payment : Payment) (ledger : Ledger)
    (h : payment.required = 0) : recordPayment payment ledger = none := by
  unfold recordPayment
  split
  · next hg => simp [h] at hg
  · rfl

theorem matching_payment_records (payment : Payment) (ledger : Ledger)
    (ha : 0 < payment.required) (hp : payment.paid = payment.required)
    (hm : payment.mint = payment.requiredMint) (hto : payment.payTo = payment.requiredPayTo)
    (hf : unused ledger payment.nonce payment.signatureHash = true) :
    recordPayment payment ledger =
      some (consume ledger payment.nonce payment.signatureHash) := by
  unfold recordPayment
  split
  · rfl
  · next hg => exact absurd ⟨ha, hp, hm, hto, hf⟩ hg

#print axioms fee_le_amount
#print axioms split_conserves
#print axioms release_conserves
#print axioms split_overflow_rejected
#print axioms unauthorized_release_rejected
#print axioms wrong_recipient_owner_rejected
#print axioms wrong_mint_release_rejected
#print axioms consume_marks_nonce
#print axioms consume_marks_hash
#print axioms used_nonce_not_fresh
#print axioms used_hash_not_fresh
#print axioms replayed_release_rejected
#print axioms released_cannot_release_again
#print axioms refunded_cannot_refund_again
#print axioms replayed_payment_rejected
#print axioms recorded_payment_consumes_nonce
#print axioms refund_before_expiry_rejected
#print axioms refund_not_to_sender_rejected
#print axioms refund_requires_sender
#print axioms timeout_refund_succeeds
#print axioms release_after_expiry_rejected
#print axioms amount_mismatch_rejected
#print axioms mint_mismatch_rejected
#print axioms pay_to_mismatch_rejected
#print axioms zero_required_rejected
#print axioms matching_payment_records

end Crust.X402Settlement
