import Std.Tactic

/-!
# Draft-AMM swap model

The constant-product swap behind the `sbpf-draft-amm` target
(`compiler/sbpf_draft_amm.py`, spec `native/draft_amm_reference.py`): a 0.3%
input fee rounded down, then `out = floor(net * reserveOut / (reserveIn + net))`,
admitted only when the pool is live, the input and output are nonzero, the
output stays below the output reserve, and the quote meets the minimum.

These theorems establish the safety invariants the native image relies on:
the fee never exceeds the input, an accepted swap has exactly the expected
shape, the output reserve stays positive (the pool is never drained), the
input reserve strictly grows, and a swap below the minimum or with zero input
is rejected. Everything is over `Nat`, matching the floored u64 arithmetic.
-/

namespace Crust.DraftAmm

/-- The `account:Pool` discriminator a live pool carries in `kind`. -/
def poolHeader : Nat := 13577703138238765809

/-- Input after the 0.3% fee, rounded down. -/
def netIn (amount : Nat) : Nat := amount - amount * 3 / 1000

/-- Exact constant-product quote (floored), matching the native `md` helper. -/
def quote (reserveIn reserveOut amount : Nat) : Nat :=
  netIn amount * reserveOut / (reserveIn + netIn amount)

/-- One swap: `live` is `kind == poolHeader`. Returns the new reserves and the
    output, or `none` on any rejection. Mirrors `draft_amm_reference.process`. -/
def swap (live : Bool) (reserveIn reserveOut amount minOut : Nat) :
    Option (Nat × Nat × Nat) :=
  let out := quote reserveIn reserveOut amount
  if live && decide (0 < amount ∧ 0 < out ∧ out < reserveOut ∧ minOut ≤ out)
  then some (reserveIn + amount, reserveOut - out, out)
  else none

/-- The fee never makes the effective input exceed the real input. -/
theorem fee_le_input (amount : Nat) : netIn amount ≤ amount :=
  Nat.sub_le amount (amount * 3 / 1000)

/-- A dead pool (`kind != poolHeader`) admits no swap. -/
theorem dead_pool_rejected (a b c d : Nat) : swap false a b c d = none := by
  simp [swap]

/-- Exact shape of an accepted swap. -/
theorem accepted (a b c d a' b' out : Nat)
    (h : swap true a b c d = some (a', b', out)) :
    a' = a + c ∧ b' + out = b ∧ d ≤ out ∧
      out = quote a b c ∧ 0 < out ∧ out < b := by
  simp only [swap, Bool.true_and, decide_eq_true_eq] at h
  split at h
  next hguard =>
    cases h
    rcases hguard with ⟨_, hp, hb, hm⟩
    exact ⟨rfl, Nat.sub_add_cancel (Nat.le_of_lt hb), hm, rfl, hp, hb⟩
  next => contradiction

/-- The output reserve stays strictly positive: the pool is never drained. -/
theorem pool_not_drained (a b c d a' b' out : Nat)
    (h : swap true a b c d = some (a', b', out)) : 0 < b' := by
  obtain ⟨_, hsum, _, _, hp, hb⟩ := accepted a b c d a' b' out h
  omega

/-- A swap with nonzero input strictly increases the input reserve. -/
theorem input_strictly_grows (a b c d a' b' out : Nat)
    (hc : 0 < c) (h : swap true a b c d = some (a', b', out)) : a < a' := by
  obtain ⟨ha, _, _, _, _, _⟩ := accepted a b c d a' b' out h
  omega

/-- A quote below the minimum is rejected (slippage guard), live or not. -/
theorem slippage_rejected (live : Bool) (a b c d : Nat)
    (h : quote a b c < d) : swap live a b c d = none := by
  cases live
  · exact dead_pool_rejected a b c d
  · simp [swap, Nat.not_le_of_gt h]

/-- Zero input is rejected (nonzero-input guard), live or not. -/
theorem zero_input_rejected (live : Bool) (a b d : Nat) :
    swap live a b 0 d = none := by
  cases live
  · exact dead_pool_rejected a b 0 d
  · simp [swap]

#print axioms fee_le_input
#print axioms accepted
#print axioms pool_not_drained
#print axioms input_strictly_grows
#print axioms slippage_rejected
#print axioms zero_input_rejected

end Crust.DraftAmm
