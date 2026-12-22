import X402Settlement

/-!
# The release rules match the settlement model

`chains/demos/x402_release.crust` holds the rules that are compiled to sBPF.
`native/X402Settlement.lean` holds the settlement state machine. This file
proves that they agree on release: the compiled rules admit an escrow exactly
when `releaseEscrow` succeeds, with the same two payouts.

The definitions below are the compiler's translation of the Crust source.
`test_x402_release.py` fails if they drift from it. This is a statement about
two models. The proof about the emitted bytes is `verify/x402_release.py`.
-/

namespace Crust.X402Release
open Crust.X402Settlement

-- BEGIN GENERATED
def feeFits (amount : Nat) (feeBps : Nat) : Bool :=
  (((decide (amount > 0)) && (decide (feeBps <= 10000))) && ((feeBps == 0) || (decide (amount <= (18446744073709551615 / feeBps)))))

def feeOf (amount : Nat) (feeBps : Nat) : Nat :=
  ((amount * feeBps) / 10000)

def recipientOf (amount : Nat) (fee : Nat) : Nat :=
  (amount - fee)

def releaseError (status : Nat) (nonceUsed : Bool) (callerSigned : Bool) (callerIsSender : Bool) (callerIsArbiter : Bool) (recipientOwnerOk : Bool) (mintOk : Bool) (now : Nat) (expiresAt : Nat) (amount : Nat) (feeBps : Nat) : Nat :=
  (if (!(status == 0)) then 6000 else (if nonceUsed then 6003 else (if (!(callerSigned && (callerIsSender || callerIsArbiter))) then 6001 else (if (!recipientOwnerOk) then 6002 else (if (!mintOk) then 6007 else (if (decide (now >= expiresAt)) then 6011 else (if (amount == 0) then 6009 else (if (!(feeFits amount feeBps)) then 6010 else 0))))))))
-- END GENERATED

/-- `feeFits` is the model's checked-fee condition. -/
theorem feeFits_iff (amount feeBps : Nat) (ha : amount < U64_BOUND) :
    feeFits amount feeBps = true ↔ checkedFee amount feeBps = some (feeOf amount feeBps) := by
  have key : (feeBps = 0 ∨ amount ≤ 18446744073709551615 / feeBps) ↔ amount * feeBps < U64_BOUND := by
    rcases Nat.eq_zero_or_pos feeBps with h0 | hpos
    · subst h0; simp [U64_BOUND]
    · have hne : feeBps ≠ 0 := Nat.pos_iff_ne_zero.mp hpos
      rw [Nat.le_div_iff_mul_le hpos]
      simp only [hne, false_or, U64_BOUND]
      omega
  unfold checkedFee
  constructor
  · intro h
    simp [feeFits] at h
    have hp := key.mp h.2
    rw [ite_eq_left ⟨Nat.pos_of_ne_zero (by omega), ha, h.1.2, hp⟩]
    rfl
  · intro h
    split at h
    · next hg =>
      have hk := key.mpr hg.2.2.2
      simp [feeFits]
      exact ⟨⟨by omega, hg.2.2.1⟩, hk⟩
    · contradiction

theorem split_of_feeFits (amount feeBps : Nat) (ha : amount < U64_BOUND)
    (h : feeFits amount feeBps = true) :
    split amount feeBps =
      some (recipientOf amount (feeOf amount feeBps), feeOf amount feeBps) := by
  have hc := (feeFits_iff amount feeBps ha).mp h
  have hle := fee_le_amount amount feeBps _ hc
  unfold split
  rw [hc]
  have hsum : amount - feeOf amount feeBps + feeOf amount feeBps = amount := Nat.sub_add_cancel hle
  simp [hle, hsum, recipientOf]

/-- The rules, applied to the facts the program reads from its accounts. -/
def admits (escrow : Escrow) (caller recipientOwner mint now : Nat) (ledger : Ledger) : Nat :=
  releaseError escrow.status (!(unused ledger escrow.nonce escrow.signatureHash)) true
    (decide (caller = escrow.sender)) (decide (caller = escrow.arbiter))
    (decide (recipientOwner = escrow.recipient)) (decide (mint = escrow.mint))
    now escrow.expiresAt escrow.amount escrow.feeBps

/-- An admitted release is exactly a successful `releaseEscrow`, with these payouts. -/
theorem admitted_iff_model_releases (escrow : Escrow)
    (caller recipientOwner mint now : Nat) (ledger : Ledger) (ha : escrow.amount < U64_BOUND) :
    admits escrow caller recipientOwner mint now ledger = 0 ↔
      releaseEscrow escrow caller recipientOwner mint now ledger =
        some ({ escrow with status := RELEASED },
              recipientOf escrow.amount (feeOf escrow.amount escrow.feeBps),
              feeOf escrow.amount escrow.feeBps,
              consume ledger escrow.nonce escrow.signatureHash) := by
  constructor
  · intro h
    have hall : escrow.status = 0 ∧ unused ledger escrow.nonce escrow.signatureHash = true ∧
        (caller = escrow.sender ∨ caller = escrow.arbiter) ∧ recipientOwner = escrow.recipient ∧
        mint = escrow.mint ∧ now < escrow.expiresAt ∧ feeFits escrow.amount escrow.feeBps = true := by
      unfold admits releaseError at h
      repeat (split at h; · simp at h)
      simp_all
      exact Decidable.or_iff_not_imp_left.mpr (by assumption)
    obtain ⟨h1, h2, h3, h4, h5, h6, h7⟩ := hall
    unfold releaseEscrow
    rw [ite_eq_left ⟨h1, h6, h3, h4, h5, h2⟩, split_of_feeFits _ _ ha h7]
  · intro h
    unfold releaseEscrow at h
    split at h
    · next hg =>
      obtain ⟨h1, h2, h3, h4, h5, h6⟩ := hg
      have hf : feeFits escrow.amount escrow.feeBps = true := by
        rw [feeFits_iff _ _ ha]
        unfold split at h
        cases hc : checkedFee escrow.amount escrow.feeBps with
        | none => simp [hc] at h
        | some fee =>
          unfold checkedFee at hc
          split at hc
          · simp at hc; simp [feeOf, ← hc, FEE_BPS_MAX]
          · contradiction
      have hne : escrow.amount ≠ 0 := by
        intro h0; simp [feeFits, h0] at hf
      have hnow : ¬ escrow.expiresAt ≤ now := Nat.not_le_of_lt h2
      have hs : escrow.status = 0 := h1
      unfold admits releaseError
      rcases h3 with hc | hc <;> simp [hs, h6, hc, h4, h5, hnow, hne, hf]
    · contradiction

#print axioms admitted_iff_model_releases

end Crust.X402Release
