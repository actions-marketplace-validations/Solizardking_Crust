/-
Arithmetic behind the fast finance paths in `compiler/sbpf_finance_amm.py`.

These are statements about natural numbers, not about the emitted bytes: they
justify each rewrite and each check the lowering omits.  Register widths and
instruction selection are covered by replay, not by this file.
-/

namespace FinanceFast

/-! ### Scaled ratios (Claim, both swaps, Add and Remove Liquidity) -/

/-- Scaling numerator and divisor by the same `t` keeps the floor. -/
theorem scaled_ratio (a x d t : Nat) (ht : 0 < t) : (a * t) * x / (d * t) = a * x / d := by
  rw [Nat.mul_right_comm]
  exact Nat.mul_div_mul_right _ _ ht

/-- `t = (2^64-1)/d` leaves the scaled divisor in u64 with its top bit set. -/
theorem scale_normalizes (d : Nat) (hd : 0 < d) (hM : d ≤ 2 ^ 64 - 1) :
    0 < (2 ^ 64 - 1) / d ∧ 2 ^ 63 ≤ d * ((2 ^ 64 - 1) / d) ∧ d * ((2 ^ 64 - 1) / d) ≤ 2 ^ 64 - 1 := by
  have ht : 0 < (2 ^ 64 - 1) / d := Nat.div_pos hM hd
  have hle : d * ((2 ^ 64 - 1) / d) ≤ 2 ^ 64 - 1 := Nat.mul_div_le _ _
  have hge : d * 1 ≤ d * ((2 ^ 64 - 1) / d) := Nat.mul_le_mul_left _ ht
  have hm := Nat.div_add_mod (2 ^ 64 - 1) d
  have hr := Nat.mod_lt (2 ^ 64 - 1) hd
  exact ⟨ht, by omega, hle⟩

/-- With `a ≤ d` the high word of the scaled product is below the divisor, so
the quotient always fits u64 and no overflow check is needed. -/
theorem quotient_fits (a x d : Nat) (hd : 0 < d) (h : a ≤ d) : a * x / d ≤ x := by
  have : a * x ≤ d * x := Nat.mul_le_mul_right _ h
  calc a * x / d ≤ d * x / d := Nat.div_le_div_right this
    _ = x := Nat.mul_div_cancel_left _ hd

/-- The test the ELF makes: an estimate is too large exactly when its product
with the low half exceeds the partial remainder. -/
theorem digit_test (hi u v1 v0 B : Nat) :
    hi / v1 * (v1 * B + v0) ≤ hi * B + u ↔ hi / v1 * v0 ≤ hi % v1 * B + u := by
  have h := Nat.div_add_mod hi v1
  have e : hi * B = hi / v1 * (v1 * B) + hi % v1 * B := by
    calc hi * B = (v1 * (hi / v1) + hi % v1) * B := by rw [h]
      _ = hi / v1 * (v1 * B) + hi % v1 * B := by
        rw [Nat.add_mul, Nat.mul_comm v1, Nat.mul_assoc]
  rw [Nat.mul_add, e]; omega

/-- An estimate never undershoots the true digit. -/
theorem digit_lower (hi u v1 v0 B : Nat) (h1 : 0 < v1) (hu : u < B) :
    (hi * B + u) / (v1 * B + v0) ≤ hi / v1 := by
  have hB : 0 < B := by omega
  have hv : 0 < v1 * B := Nat.mul_pos h1 hB
  calc (hi * B + u) / (v1 * B + v0) ≤ (hi * B + u) / (v1 * B) :=
        Nat.div_le_div_left (by omega) hv
    _ = (hi * B + u) / B / v1 := by rw [Nat.mul_comm v1 B, Nat.div_div_eq_div_mul]
    _ = hi / v1 := by
        rw [Nat.mul_comm hi B, Nat.mul_add_div hB, Nat.div_eq_of_lt hu, Nat.add_zero]

/-- For a normalized divisor an estimate is at most two too large, so two
corrections are enough. -/
theorem digit_upper (hi u v1 v0 : Nat) (h1 : 2 ^ 31 ≤ v1) (h0 : v0 < 2 ^ 32)
    (hh : hi < v1 * 2 ^ 32 + v0) :
    hi / v1 ≤ (hi * 2 ^ 32 + u) / (v1 * 2 ^ 32 + v0) + 2 := by
  have hpos : 0 < v1 := by omega
  have hv : 0 < v1 * 2 ^ 32 + v0 := by omega
  by_cases hs : hi / v1 ≤ 2
  · exact Nat.le_trans hs (Nat.le_add_left _ _)
  have key : hi / v1 - 2 ≤ (hi * 2 ^ 32 + u) / (v1 * 2 ^ 32 + v0) := by
    rw [Nat.le_div_iff_mul_le hv]
    generalize hq : hi / v1 = q at *
    have hqv : v1 * q ≤ hi := by rw [← hq]; exact Nat.mul_div_le _ _
    have hq2 : q ≤ 2 ^ 32 + 1 := by
      have a1 : v1 * q < v1 * (2 ^ 32 + 2) := by
        have : v1 * (2 ^ 32 + 2) = v1 * 2 ^ 32 + v1 * 2 := Nat.mul_add _ _ _
        omega
      have := Nat.lt_of_mul_lt_mul_left a1
      omega
    obtain ⟨k, rfl⟩ : ∃ k, q = k + 2 := ⟨q - 2, by omega⟩
    have e1 : (k + 2 - 2) * (v1 * 2 ^ 32 + v0) = v1 * k * 2 ^ 32 + k * v0 := by
      rw [Nat.add_sub_cancel, Nat.mul_add, ← Nat.mul_assoc, Nat.mul_comm k v1]
    have e2 : k * v0 ≤ k * 2 ^ 32 := Nat.mul_le_mul_left _ (by omega)
    have e3 : v1 * (k + 2) = v1 * k + v1 * 2 := Nat.mul_add _ _ _
    rw [e1]; omega
  omega

/-- Two base-`B` digits make the quotient. -/
theorem two_digits (hi u1 u0 v B : Nat) (hv : 0 < v) :
    ((hi * B + u1) * B + u0) / v
      = (hi * B + u1) / v * B + ((hi * B + u1) % v * B + u0) / v := by
  generalize hi * B + u1 = n
  have h := Nat.div_add_mod n v
  have e : n * B + u0 = v * (n / v * B) + (n % v * B + u0) := by
    calc n * B + u0 = (v * (n / v) + n % v) * B + u0 := by rw [h]
      _ = _ := by rw [Nat.add_mul, Nat.mul_assoc, Nat.add_assoc]
  rw [e, Nat.mul_add_div hv]

/-- Add Liquidity: the ceiling is one more unless the product is exact. -/
theorem ceil_from_exact (n d : Nat) (hd : 0 < d) :
    (n + d - 1) / d = n / d + (if n = d * (n / d) then 0 else 1) := by
  have h := Nat.div_add_mod n d
  have hr := Nat.mod_lt n hd
  generalize n / d = q at *
  split
  · have e : n + d - 1 = d * q + (d - 1) := by omega
    rw [e, Nat.mul_add_div hd, Nat.div_eq_of_lt (by omega)]
  · have m : d * (q + 1) = d * q + d := by rw [Nat.mul_add, Nat.mul_one]
    have e : n + d - 1 = d * (q + 1) + (n % d - 1) := by omega
    rw [e, Nat.mul_add_div hd, Nat.div_eq_of_lt (by omega)]

/-- Early overflow rejection when both operands exceed the divisor. -/
theorem early_overflow (a x d M : Nat) (hd : 0 < d) (hx : 0 < x) (h : M / x < a / d) :
    M < a * x / d := by
  have h1 : M < a / d * x := (Nat.div_lt_iff_lt_mul hx).mp h
  have h2 : a / d * x * d ≤ a * x := by
    rw [Nat.mul_right_comm]; exact Nat.mul_le_mul_right _ (Nat.div_mul_le_self _ _)
  exact Nat.lt_of_lt_of_le h1 ((Nat.le_div_iff_mul_le hd).mpr h2)

/-- A narrow operand and divisor: two u64 divisions, no 128-bit product. -/
theorem narrow_quotient (w n d : Nat) (hd : 0 < d) :
    w * n / d = w / d * n + w % d * n / d := by
  have h := Nat.div_add_mod w d
  have e : w * n = d * (w / d * n) + w % d * n := by
    calc w * n = (d * (w / d) + w % d) * n := by rw [h]
      _ = _ := by rw [Nat.add_mul, Nat.mul_assoc]
  rw [e, Nat.mul_add_div hd]

/-- A cost never exceeds its deposit when `delta` is at most that side's share,
so Add Liquidity's last two checks cannot fail. -/
theorem cost_within_deposit (delta dep res liq : Nat) (hr : 0 < res) (hl : 0 < liq)
    (h : delta ≤ dep * liq / res) : (delta * res + liq - 1) / liq ≤ dep := by
  have h1 : delta * res ≤ dep * liq := (Nat.le_div_iff_mul_le hr).mp h
  have h2 : delta * res + liq - 1 < (dep + 1) * liq := by rw [Nat.add_mul, Nat.one_mul]; omega
  exact Nat.le_of_lt_succ ((Nat.div_lt_iff_lt_mul hl).mpr h2)

/-! ### Fee Schedule -/

/-- `floor(x*y / S^2)` from halves split at `S`. -/
theorem split_scale (xh xl yh yl S : Nat) (hS : 0 < S) :
    (xh * S + xl) * (yh * S + yl) / (S * S)
      = xh * yh + (xh * yl + xl * yh + xl * yl / S) / S := by
  have e : (xh * S + xl) * (yh * S + yl)
      = S * (S * (xh * yh) + (xh * yl + xl * yh)) + xl * yl := by
    simp only [Nat.mul_add, Nat.mul_comm, Nat.mul_left_comm]; omega
  rw [e, ← Nat.div_div_eq_div_mul, Nat.mul_add_div hS, Nat.add_assoc, Nat.mul_add_div hS]

/-- The kernel's first multiplication is by one. -/
theorem first_factor (S f : Nat) (hS : 0 < S) : S * f / S = f := Nat.mul_div_cancel_left _ hS

/-- `cliff * acc / S^2` through one split of `acc`. -/
theorem split_cliff (c ah al S : Nat) (hS : 0 < S) :
    c * (ah * S + al) / (S * S) = (c * ah + c * al / S) / S := by
  have e : c * (ah * S + al) = S * (c * ah) + c * al := by
    simp only [Nat.mul_add, Nat.mul_comm, Nat.mul_left_comm]
  rw [e, ← Nat.div_div_eq_div_mul, Nat.mul_add_div hS]

/-- The variable fee: `ceil(n*c / D)` from `n = h*D + l`. -/
theorem split_ceil (h l c D : Nat) (hD : 0 < D) :
    ((h * D + l) * c + (D - 1)) / D = h * c + (l * c + (D - 1)) / D := by
  have e : (h * D + l) * c + (D - 1) = D * (h * c) + (l * c + (D - 1)) := by
    rw [Nat.add_mul, Nat.mul_right_comm, Nat.mul_comm (h * c) D, Nat.add_assoc]
  rw [e, Nat.mul_add_div hD]

/-! ### Pump Curve -/

def VT : Nat := 1073000000000000
def VS : Nat := 30000000000
def CAP : Nat := 793100000000000
def HARD : Nat := 91492610144
def ceilDiv (a b : Nat) : Nat := (a + b - 1) / b
def cost (q : Nat) : Nat := q + ceilDiv (q * 195) 10000 + ceilDiv (q * 30) 10000

theorem cost_mono {a b : Nat} (h : a ≤ b) : cost a ≤ cost b := by
  have h1 : ceilDiv (a * 195) 10000 ≤ ceilDiv (b * 195) 10000 :=
    Nat.div_le_div_right (by omega)
  have h2 : ceilDiv (a * 30) 10000 ≤ ceilDiv (b * 30) 10000 :=
    Nat.div_le_div_right (by omega)
  unfold cost; omega

/-- The constant product is split into two u64 divisions. -/
theorem product_split (D : Nat) (hD : 0 < D) :
    VT * VS / D = (VT * VS / 2 ^ 22) / D * 2 ^ 22 + (VT * VS / 2 ^ 22) % D * 2 ^ 22 / D := by
  have e : VT * VS = VT * VS / 2 ^ 22 * 2 ^ 22 := by decide
  generalize VT * VS / 2 ^ 22 = k at e ⊢
  rw [e]
  have h := Nat.div_add_mod k D
  have e2 : k * 2 ^ 22 = D * (k / D * 2 ^ 22) + k % D * 2 ^ 22 := by
    calc k * 2 ^ 22 = (D * (k / D) + k % D) * 2 ^ 22 := by rw [h]
      _ = _ := by rw [Nat.add_mul, Nat.mul_assoc]
  rw [e2, Nat.mul_add_div hD]

/-- `ceil(q*VT/(VS+q)) - 1 = VT - 1 - floor(VT*VS/(VS+q))`. -/
theorem bought_eq (q : Nat) :
    ceilDiv (q * VT) (VS + q) - 1 = VT - 1 - VT * VS / (VS + q) := by
  have hD : 0 < VS + q := by unfold VS; omega
  have h := Nat.div_add_mod (VT * VS) (VS + q)
  have hr := Nat.mod_lt (VT * VS) hD
  have hle : VT * VS / (VS + q) ≤ VT := by
    calc VT * VS / (VS + q) ≤ VT * VS / VS := Nat.div_le_div_left (by omega) (by decide)
      _ = VT := by decide
  generalize hm : VT * VS / (VS + q) = m at *
  obtain ⟨n, hn⟩ : ∃ n, VT = m + n := ⟨VT - m, by omega⟩
  have e1 : (VS + q) * VT = VT * VS + q * VT := by rw [Nat.add_mul, Nat.mul_comm VS]
  have e2 : (VS + q) * VT = (VS + q) * m + (VS + q) * n := by
    calc (VS + q) * VT = (VS + q) * (m + n) := by rw [← hn]
      _ = _ := Nat.mul_add _ _ _
  have : ceilDiv (q * VT) (VS + q) = n := by
    unfold ceilDiv
    have e5 : q * VT + (VS + q) - 1
        = (VS + q) * n + ((VS + q) - 1 - VT * VS % (VS + q)) := by omega
    rw [e5, Nat.mul_add_div hD, Nat.div_eq_of_lt (by omega), Nat.add_zero]
  rw [this]; omega

/-- Buying the uncapped amount back costs exactly `q` again. -/
theorem buyback (q : Nat) (hq : 0 < q) (hh : q ≤ HARD) :
    VS * (VT - 1 - VT * VS / (VS + q)) / (VT - (VT - 1 - VT * VS / (VS + q))) + 1 = q := by
  have hVS : VS = 30000000000 := rfl
  have hH : HARD = 91492610144 := rfl
  have hK : VT * VS = 32190000000000000000000000 := by decide
  have hD : 0 < VS + q := by omega
  have h := Nat.div_add_mod (VT * VS) (VS + q)
  have hr := Nat.mod_lt (VT * VS) hD
  have hlt : VT * VS / (VS + q) < VT := by
    rw [Nat.div_lt_iff_lt_mul hD, Nat.mul_add]
    have : 0 < VT * q := Nat.mul_pos (by decide) hq
    omega
  generalize hm : VT * VS / (VS + q) = m at *
  have e0 : VT - (VT - 1 - m) = m + 1 := by omega
  rw [e0]
  obtain ⟨b, hb⟩ : ∃ b, VT = m + 1 + b := ⟨VT - 1 - m, by omega⟩
  have e1 : VT - 1 - m = b := by omega
  rw [e1]
  -- D*m ≤ K < D*(m+1)  and  (D-1)*(m+1) ≤ K
  have k1 : VS * VT = VS * (m + 1) + VS * b := by
    calc VS * VT = VS * (m + 1 + b) := by rw [← hb]
      _ = _ := Nat.mul_add _ _ _
  have k2 : VS * VT = VT * VS := Nat.mul_comm _ _
  have d1 : (VS + q) * (m + 1) = (VS + q) * m + (VS + q) := by rw [Nat.mul_add, Nat.mul_one]
  have d2 : (VS + q) * (m + 1) = VS * (m + 1) + q * (m + 1) := Nat.add_mul _ _ _
  have big : VS + q ≤ m := by
    rw [← hm, Nat.le_div_iff_mul_le hD, hK]
    calc (VS + q) * (VS + q) ≤ (VS + HARD) * (VS + HARD) := Nat.mul_le_mul (by omega) (by omega)
      _ ≤ _ := by decide
  obtain ⟨p, rfl⟩ : ∃ p, q = p + 1 := ⟨q - 1, by omega⟩
  have d3 : (p + 1) * (m + 1) = p * (m + 1) + (m + 1) := by rw [Nat.add_mul, Nat.one_mul]
  have lo : p * (m + 1) ≤ VS * b := by omega
  have hi : VS * b < (p + 1) * (m + 1) := by omega
  have : VS * b / (m + 1) = p := by
    apply Nat.div_eq_of_lt_le
    · exact lo
    · exact hi
  omega

/-- First candidate: accepted means within two of the budget. -/
theorem first_candidate (net : Nat) (_ : cost (net * 10000 / 10225) ≤ net) :
    net - cost (net * 10000 / 10225) ≤ 2 := by
  unfold cost ceilDiv; omega

/-- Second candidate: likewise. -/
theorem second_candidate (net : Nat) (_ : 10225 ≤ net) :
    net - cost (net * 10000 / 10225 - 1) ≤ 2 := by
  unfold cost ceilDiv; omega

/-- The third candidate always fits, so the search runs at most twice. -/
theorem third_candidate_fits (net : Nat) (h : 10225 ≤ net) :
    cost (net * 10000 / 10225 - 2) ≤ net := by
  unfold cost ceilDiv; omega

/-- `used = min(budget, spent + spent/19)` always returns `spent` after the
5% fee, so the kernel's equality check cannot fail. -/
theorem used_check (budget spent : Nat) (h : spent ≤ budget - budget / 20) :
    min budget (spent + spent / 19) - min budget (spent + spent / 19) / 20 = spent := by
  omega

/-- The capped branch's constant cost. -/
theorem capped_buyback : VS * CAP / (VT - CAP) + 1 = 85005359057 := by decide

end FinanceFast
