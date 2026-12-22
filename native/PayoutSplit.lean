/-!
# The payout check accepts exactly the right split

`kernel` is generated from `native/examples/payout_check.crust`; `test_payout_split.py` fails if it
drifts. `verify/wide_expr.py` proves that the compiled bytes equal that source.

The fee section models `transfer_fee` and `received` from `native/examples/payout_rules.crust`.
Token-2022 computes the fee itself and refuses a transfer whose expected fee differs.
-/

namespace Crust.PayoutSplit

def U64 : Nat := 18446744073709551616

def ckAdd (a b : Nat) : Option Nat := if a + b < U64 then some (a + b) else none
def ckSub (a b : Nat) : Option Nat := if b ≤ a then some (a - b) else none
def ckDiv (a b : Nat) : Option Nat := if 0 < b then some (a / b) else none
def ckMuldiv (a b d : Nat) : Option Nat :=
  if 0 < d ∧ a * b / d < U64 then some (a * b / d) else none

-- BEGIN GENERATED
def kernelOver (d total rate_a rate_b rate_c pay_a pay_b pay_c : Nat) : Option Nat := do
  let _has_total ← ckDiv 1 total
  let rates ← ckAdd (← ckAdd rate_a rate_b) rate_c
  let _rates_min ← ckSub rates d
  let _rates_max ← ckSub d rates
  let share_a ← ckMuldiv total rate_a d
  let share_b ← ckMuldiv total rate_b d
  let share_c ← ckSub (← ckSub total share_a) share_b
  let _a_min ← ckSub pay_a share_a
  let _a_max ← ckSub share_a pay_a
  let _b_min ← ckSub pay_b share_b
  let _b_max ← ckSub share_b pay_b
  let _c_min ← ckSub pay_c share_c
  let _c_max ← ckSub share_c pay_c
  return total

def kernel (total rate_a rate_b rate_c pay_a pay_b pay_c : Nat) : Option Nat :=
  kernelOver 10000 total rate_a rate_b rate_c pay_a pay_b pay_c
-- END GENERATED

/-- The split the source defines: two shares rounded down, and the rest to the last recipient. -/
structure Exact (d total ra rb rc pa pb pc : Nat) : Prop where
  total_pos : 0 < total
  rates : ra + rb + rc = d
  a : pa = total * ra / d
  b : pb = total * rb / d
  c : pc = total - pa - pb

theorem share_le {d total r : Nat} (h : r ≤ d) : total * r / d ≤ total := by
  apply Nat.div_le_of_le_mul
  rw [Nat.mul_comm d]
  exact Nat.mul_le_mul_left total h

theorem two_shares_le {d total ra rb : Nat} (h : ra + rb ≤ d) :
    total * ra / d + total * rb / d ≤ total := by
  rcases Nat.eq_zero_or_pos d with h0 | hd
  · subst h0; simp
  · have h1 := Nat.div_mul_le_self (total * ra) d
    have h2 := Nat.div_mul_le_self (total * rb) d
    have h3 : total * ra + total * rb ≤ total * d := by
      rw [← Nat.mul_add]; exact Nat.mul_le_mul_left total h
    apply Nat.le_of_mul_le_mul_right _ hd
    rw [Nat.add_mul]
    omega

theorem sub_some {a b x : Nat} : ckSub a b = some x ↔ b ≤ a ∧ a - b = x := by simp [ckSub]
theorem add_some {a b x : Nat} : ckAdd a b = some x ↔ a + b < U64 ∧ a + b = x := by simp [ckAdd]
theorem div_some {a b x : Nat} : ckDiv a b = some x ↔ 0 < b ∧ a / b = x := by simp [ckDiv]
theorem muldiv_some {a b d x : Nat} :
    ckMuldiv a b d = some x ↔ (0 < d ∧ a * b / d < U64) ∧ a * b / d = x := by simp [ckMuldiv]

/-- The check accepts a payout exactly when it is the right split, and returns the total. -/
theorem kernel_accepts_iff {d total ra rb rc pa pb pc out : Nat} (hd : 0 < d) (hU : d < U64)
    (ht : total < U64) :
    kernelOver d total ra rb rc pa pb pc = some out ↔ Exact d total ra rb rc pa pb pc ∧ out = total := by
  simp only [kernelOver, bind, pure, Option.bind_eq_some_iff, sub_some, add_some, div_some, muldiv_some,
    Option.some.injEq]
  constructor
  · rintro ⟨_, ⟨h1, _⟩, _, ⟨_, rfl⟩, _, ⟨_, rfl⟩, _, ⟨h4, _⟩, _, ⟨h5, _⟩, _, ⟨_, rfl⟩, _, ⟨_, rfl⟩,
      _, ⟨_, rfl⟩, _, ⟨_, rfl⟩, _, ⟨h9, _⟩, _, ⟨h10, _⟩, _, ⟨h11, _⟩, _, ⟨h12, _⟩, _, ⟨h13, _⟩, _,
      ⟨h14, _⟩, rfl⟩
    exact ⟨⟨h1, by omega, by omega, by omega, by omega⟩, rfl⟩
  · rintro ⟨⟨h1, h2, rfl, rfl, rfl⟩, rfl⟩
    have ha := share_le (total := out) (show ra ≤ d by omega)
    have hb := share_le (total := out) (show rb ≤ d by omega)
    have hab := two_shares_le (total := out) (show ra + rb ≤ d by omega)
    exact ⟨_, ⟨h1, rfl⟩, _, ⟨by omega, rfl⟩, _, ⟨by omega, rfl⟩, _, ⟨by omega, rfl⟩, _, ⟨by omega, rfl⟩,
      _, ⟨⟨hd, by omega⟩, rfl⟩, _, ⟨⟨hd, by omega⟩, rfl⟩, _, ⟨by omega, rfl⟩, _, ⟨by omega, rfl⟩,
      _, ⟨Nat.le_refl _, rfl⟩, _, ⟨Nat.le_refl _, rfl⟩, _, ⟨Nat.le_refl _, rfl⟩, _, ⟨Nat.le_refl _, rfl⟩,
      _, ⟨Nat.le_refl _, rfl⟩, _, ⟨Nat.le_refl _, rfl⟩, rfl⟩

/-- Accepted amounts add up to the total: nothing is left over and nothing is invented. -/
theorem units_kept {d total ra rb rc pa pb pc : Nat} (h : Exact d total ra rb rc pa pb pc) :
    pa + pb + pc = total := by
  obtain ⟨_, h2, rfl, rfl, rfl⟩ := h
  have := two_shares_le (total := total) (show ra + rb ≤ d by omega)
  omega

/-- The first two recipients are short by less than one unit. -/
theorem share_is_close {d total r : Nat} (hd : 0 < d) :
    total * r / d * d ≤ total * r ∧ total * r < (total * r / d + 1) * d := by
  have h := Nat.div_add_mod (total * r) d
  have hlt := Nat.mod_lt (total * r) hd
  rw [Nat.mul_comm] at h
  rw [Nat.add_mul, Nat.one_mul]
  omega

/-- The last recipient gets at least its exact share, and less than two units more. -/
theorem last_is_close {d total ra rb rc pa pb pc : Nat} (hd : 0 < d) (h : Exact d total ra rb rc pa pb pc) :
    total * rc ≤ pc * d ∧ pc * d < total * rc + 2 * d := by
  have hk := units_kept h
  obtain ⟨_, h2, h3, h4, _⟩ := h
  have ha := share_is_close (total := total) (r := ra) hd
  have hb := share_is_close (total := total) (r := rb) hd
  rw [← h3, Nat.add_mul, Nat.one_mul] at ha
  rw [← h4, Nat.add_mul, Nat.one_mul] at hb
  have h5 : pa * d + pb * d + pc * d = total * ra + total * rb + total * rc := by
    rw [← Nat.add_mul, ← Nat.add_mul, hk, ← Nat.mul_add, ← Nat.mul_add, h2]
  omega

/-! ## The transfer fee -/

/-- `transfer_fee`: rounded up, then capped. -/
def fee (d amount rate cap : Nat) : Nat := min ((amount * rate + d - 1) / d) cap

theorem fee_le {d amount rate cap : Nat} (h : rate ≤ d) : fee d amount rate cap ≤ amount := by
  unfold fee
  rcases Nat.eq_zero_or_pos d with h0 | hd
  · subst h0; simp
  · apply Nat.le_trans (Nat.min_le_left _ _)
    apply Nat.le_of_lt_succ
    apply Nat.div_lt_of_lt_mul
    have hm : amount * rate ≤ d * amount := by
      rw [Nat.mul_comm d]; exact Nat.mul_le_mul_left amount h
    rw [Nat.succ_eq_add_one, Nat.mul_add, Nat.mul_one]
    omega

/-- What the three recipients receive plus what the mint withholds is what the payer paid. -/
theorem payout_accounts_for_every_unit {d total ra rb rc pa pb pc rate cap : Nat}
    (h : Exact d total ra rb rc pa pb pc) (hr : rate ≤ d) :
    (pa - fee d pa rate cap) + (pb - fee d pb rate cap) + (pc - fee d pc rate cap) +
      (fee d pa rate cap + fee d pb rate cap + fee d pc rate cap) = total := by
  have hk := units_kept h
  have h1 := fee_le (amount := pa) (cap := cap) hr
  have h2 := fee_le (amount := pb) (cap := cap) hr
  have h3 := fee_le (amount := pc) (cap := cap) hr
  omega

/-- The check as compiled, with rates in hundredths of a percent. -/
theorem check_accepts_iff {total ra rb rc pa pb pc out : Nat} (ht : total < U64) :
    kernel total ra rb rc pa pb pc = some out ↔ Exact 10000 total ra rb rc pa pb pc ∧ out = total :=
  kernel_accepts_iff (by decide) (by decide) ht

end Crust.PayoutSplit
