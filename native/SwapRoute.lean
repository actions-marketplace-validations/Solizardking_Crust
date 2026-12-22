/-!
# Swap-route checks: Meteora DLMM quotes, a two-pool round trip, and settlement

The definitions between the markers are generated from the Crust programs in `native/examples`.
Each `*_eq` theorem gives the program's exact meaning for every u64 input, refusals included, with
the price as the single number `hi * 2^64 + lo`.

The formulas are Meteora's published ones: the fee rounds up, and the output rounds down. These
theorems are about the Crust sources. They say nothing about Meteora's, Raydium's or Jupiter's
deployed programs.
-/

namespace Crust.SwapRoute

def U64 : Nat := 18446744073709551616

/-! ## Crust's checked operations: `none` is a trap -/

def ckAdd (a b : Nat) : Option Nat := if a + b < U64 then some (a + b) else none
def ckSub (a b : Nat) : Option Nat := if b ≤ a then some (a - b) else none
def ckMul (a b : Nat) : Option Nat := if a * b < U64 then some (a * b) else none
def ckDiv (a b : Nat) : Option Nat := if 0 < b then some (a / b) else none
def ckMod (a b : Nat) : Option Nat := if 0 < b then some (a % b) else none
def ckMuldiv (a b d : Nat) : Option Nat :=
  if 0 < d ∧ a * b / d < U64 then some (a * b / d) else none
def ckCeildiv (a b d : Nat) : Option Nat :=
  if 0 < d ∧ (a * b + d - 1) / d < U64 then some ((a * b + d - 1) / d) else none

-- BEGIN GENERATED
def sellXOver (cap billion half gross rate price_hi price_lo bin_out minimum : Nat) : Option Nat := do
  let _rate_ok ← ckSub cap rate
  let net ← ckSub gross (← ckCeildiv gross rate billion)
  let high ← ckDiv price_lo half
  let low ← ckMuldiv net (← ckMod price_lo half) half
  let left ← ckMod (← ckMul (← ckMod net half) high) half
  let out ← ckAdd (← ckAdd (← ckMul net price_hi) (← ckMuldiv net high half)) (← ckDiv (← ckAdd left low) half)
  let _out_set ← ckDiv 1 out
  let _in_bin ← ckSub bin_out out
  let _above_minimum ← ckSub out minimum
  return out

def sellX (gross rate price_hi price_lo bin_out minimum : Nat) : Option Nat :=
  sellXOver 100000000 1000000000 4294967296 gross rate price_hi price_lo bin_out minimum

def sellYOver (cap billion max gross rate price_lo bin_out minimum : Nat) : Option Nat := do
  let _rate_ok ← ckSub cap rate
  let net ← ckSub gross (← ckCeildiv gross rate billion)
  let times ← ckDiv max price_lo
  let rest ← ckAdd (← ckMod max price_lo) 1
  let out ← ckAdd (← ckMul net times) (← ckMuldiv net rest price_lo)
  let _out_set ← ckDiv 1 out
  let _in_bin ← ckSub bin_out out
  let _above_minimum ← ckSub out minimum
  return out

def sellY (gross rate price_lo bin_out minimum : Nat) : Option Nat :=
  sellYOver 100000000 1000000000 18446744073709551615 gross rate price_lo bin_out minimum

def roundTripOver (cap billion half most million x y spent raydium_rate price_hi price_lo bin_out dlmm_rate cost minimum : Nat) : Option Nat := do
  let _reserves_set ← ckAdd (← ckDiv 1 x) (← ckDiv 1 y)
  let _raydium_ok ← ckSub most raydium_rate
  let _dlmm_ok ← ckSub cap dlmm_rate
  let _input_fits ← ckAdd x spent
  let first ← ckSub spent (← ckCeildiv spent raydium_rate million)
  let middle ← ckMuldiv first y (← ckAdd x first)
  let net ← ckSub middle (← ckCeildiv middle dlmm_rate billion)
  let high ← ckDiv price_lo half
  let low ← ckMuldiv net (← ckMod price_lo half) half
  let left ← ckMod (← ckMul (← ckMod net half) high) half
  let back ← ckAdd (← ckAdd (← ckMul net price_hi) (← ckMuldiv net high half)) (← ckDiv (← ckAdd left low) half)
  let _in_bin ← ckSub bin_out back
  let profit ← ckSub (← ckSub back spent) cost
  let _enough ← ckSub profit minimum
  return profit

def roundTrip (x y spent raydium_rate price_hi price_lo bin_out dlmm_rate cost minimum : Nat) : Option Nat :=
  roundTripOver 100000000 1000000000 4294967296 999999 1000000 x y spent raydium_rate price_hi price_lo bin_out dlmm_rate cost minimum

def settleOver (in_before in_after max_in out_before out_after min_out : Nat) : Option Nat := do
  let spent ← ckSub in_before in_after
  let _within_budget ← ckSub max_in spent
  let received ← ckSub out_after out_before
  let _enough ← ckSub received min_out
  return received

def settle (in_before in_after max_in out_before out_after min_out : Nat) : Option Nat :=
  settleOver in_before in_after max_in out_before out_after min_out
-- END GENERATED

theorem ckAdd_ok {a b : Nat} (h : a + b < U64) : ckAdd a b = some (a + b) := ite_eq_left h
theorem ckSub_ok {a b : Nat} (h : b ≤ a) : ckSub a b = some (a - b) := ite_eq_left h
theorem ckMul_ok {a b : Nat} (h : a * b < U64) : ckMul a b = some (a * b) := ite_eq_left h
theorem ckDiv_ok {a b : Nat} (h : 0 < b) : ckDiv a b = some (a / b) := ite_eq_left h
theorem ckMod_ok {a b : Nat} (h : 0 < b) : ckMod a b = some (a % b) := ite_eq_left h
theorem ckMuldiv_ok {a b d : Nat} (h : 0 < d) (h2 : a * b / d < U64) :
    ckMuldiv a b d = some (a * b / d) := ite_eq_left ⟨h, h2⟩
theorem ckAdd_no {a b : Nat} (h : U64 ≤ a + b) : ckAdd a b = none := ite_eq_right (by omega)
theorem ckSub_no {a b : Nat} (h : a < b) : ckSub a b = none := ite_eq_right (by omega)
theorem ckMul_no {a b : Nat} (h : U64 ≤ a * b) : ckMul a b = none := ite_eq_right (by omega)

/-! ## Fees -/

/-- What is left of `a` after a fee of `r / d`, rounded up. -/
def net (d a r : Nat) : Nat := a - (a * r + d - 1) / d

theorem fee_le {d : Nat} (a r : Nat) (h : r < d) : (a * r + d - 1) / d ≤ a := by
  have hm : a * r ≤ d * a := by rw [Nat.mul_comm d]; exact Nat.mul_le_mul_left a (by omega)
  apply Nat.le_of_lt_succ
  apply Nat.div_lt_of_lt_mul
  rw [Nat.succ_eq_add_one, Nat.mul_add, Nat.mul_one]
  omega

theorem net_step {d a r : Nat} {β : Type} (ha : a < U64) (h : r < d) (k : Nat → Option β) :
    ((ckCeildiv a r d).bind fun f => (ckSub a f).bind k) = k (net d a r) := by
  have := fee_le a r h
  have hc : ckCeildiv a r d = some ((a * r + d - 1) / d) := ite_eq_left ⟨by omega, by omega⟩
  simp only [hc, Option.bind_some, ckSub_ok this, net]

/-! ## `net * price / 2^64` from u64 parts -/

theorem split_price (n hi lo b : Nat) (hb : 0 < b) :
    n * (hi * (b * b) + lo) / (b * b) =
      n * hi + n * (lo / b) / b + (n % b * (lo / b) % b + n * (lo % b) / b) / b := by
  have e1 : n * (hi * (b * b) + lo) = n * lo + b * b * (n * hi) := by
    rw [Nat.mul_add, Nat.add_comm, ← Nat.mul_assoc, Nat.mul_comm (n * hi)]
  have e2 : n * lo = n * (lo % b) + b * (n * (lo / b)) := by
    conv => lhs; rw [← Nat.mod_add_div lo b]
    rw [Nat.mul_add, Nat.mul_left_comm]
  have e3 : n % b * (lo / b) % b = n * (lo / b) % b := by rw [Nat.mul_mod, Nat.mod_mod, ← Nat.mul_mod]
  rw [e1, Nat.add_mul_div_left _ _ (Nat.mul_pos hb hb), ← Nat.div_div_eq_div_mul, e2,
    Nat.add_mul_div_left _ _ hb, e3]
  have e4 : n * (lo % b) / b + n * (lo / b) =
      (n * (lo / b) % b + n * (lo % b) / b) + b * (n * (lo / b) / b) := by
    have := Nat.mod_add_div (n * (lo / b)) b
    omega
  rw [e4, Nat.add_mul_div_left _ _ hb]
  omega

/-- The seven checked steps that price an amount, and the only way they stop: an output past u64. -/
theorem price_steps {n hi lo b : Nat} (hb : b * b = U64) (hn : n < U64) (hl : lo < U64) {β : Type}
    (k : Nat → Option β) :
    ((ckDiv lo b).bind fun high => (ckMod lo b).bind fun m => (ckMuldiv n m b).bind fun low =>
      (ckMod n b).bind fun nm => (ckMul nm high).bind fun p => (ckMod p b).bind fun left =>
      (ckMul n hi).bind fun t1 => (ckMuldiv n high b).bind fun t2 => (ckAdd t1 t2).bind fun t3 =>
      (ckAdd left low).bind fun t4 => (ckDiv t4 b).bind fun t5 => (ckAdd t3 t5).bind k) =
      if n * (hi * U64 + lo) / U64 < U64 then k (n * (hi * U64 + lo) / U64) else none := by
  have hb0 : 0 < b := by
    rcases Nat.eq_zero_or_pos b with h | h
    · subst h; exact absurd hb (by decide)
    · exact h
  have hh : lo / b < b := Nat.div_lt_of_lt_mul (by omega)
  have hm : lo % b < b := Nat.mod_lt _ hb0
  have hnm : n % b < b := Nat.mod_lt _ hb0
  have hlow : n * (lo % b) / b ≤ n := by
    apply Nat.div_le_of_le_mul; rw [Nat.mul_comm b]; exact Nat.mul_le_mul_left n (by omega)
  have hhigh : n * (lo / b) / b ≤ n := by
    apply Nat.div_le_of_le_mul; rw [Nat.mul_comm b]; exact Nat.mul_le_mul_left n (by omega)
  have hp : n % b * (lo / b) < U64 := by rw [← hb]; exact Nat.mul_lt_mul'' hnm hh
  have hleft : n % b * (lo / b) % b < b := Nat.mod_lt _ hb0
  -- low is at least b below 2^64, which leaves room for left.
  have hroom : n % b * (lo / b) % b + n * (lo % b) / b < U64 := by
    have h1 : n * (lo % b) + n ≤ n * b := by
      rw [← Nat.mul_succ]; exact Nat.mul_le_mul_left n hm
    have h2 : n * (lo % b) / b + n / b ≤ n := by
      have h3 := Nat.mul_div_le (n * (lo % b)) b
      have h4 := Nat.mul_div_le n b
      apply Nat.le_of_mul_le_mul_left _ hb0
      rw [Nat.mul_add, Nat.mul_comm b n]
      omega
    have h5 : n % b + b * (n / b) = n := Nat.mod_add_div n b
    have h6 : n / b < b := Nat.div_lt_of_lt_mul (by omega)
    by_cases hq : n / b = b - 1
    · omega
    · have h7 : b * (n / b) + 2 * b ≤ b * b := by
        rw [Nat.mul_comm 2 b, ← Nat.mul_add]; exact Nat.mul_le_mul_left b (by omega)
      omega
  have hs := split_price n hi lo b hb0
  rw [hb] at hs
  simp only [ckDiv_ok hb0, ckMod_ok hb0, ckMuldiv_ok hb0 (Nat.lt_of_le_of_lt hlow hn),
    ckMuldiv_ok hb0 (Nat.lt_of_le_of_lt hhigh hn), ckMul_ok hp, ckAdd_ok hroom, Option.bind]
  rw [hs]
  by_cases h1 : n * hi < U64
  · by_cases h2 : n * hi + n * (lo / b) / b < U64
    · by_cases h3 : n * hi + n * (lo / b) / b + (n % b * (lo / b) % b + n * (lo % b) / b) / b < U64
      · simp only [ckMul_ok h1, ckAdd_ok h2, ckAdd_ok h3, ite_eq_left h3]
      · simp only [ckMul_ok h1, ckAdd_ok h2, ckAdd_no (Nat.le_of_not_lt h3), ite_eq_right h3]
    · rw [ite_eq_right fun h => h2 (Nat.lt_of_le_of_lt (Nat.le_add_right _ _) h)]
      simp only [ckMul_ok h1, ckAdd_no (Nat.le_of_not_lt h2)]
  · rw [ite_eq_right fun h => h1 (Nat.lt_of_le_of_lt (Nat.le_trans (Nat.le_add_right _ _) (Nat.le_add_right _ _)) h)]
    simp only [ckMul_no (Nat.le_of_not_lt h1)]

/-- The three checks on an output. -/
theorem output_checks (o most least : Nat) :
    ((ckDiv 1 o).bind fun _ => (ckSub most o).bind fun _ => (ckSub o least).bind fun _ => some o) =
      if 0 < o ∧ o ≤ most ∧ least ≤ o then some o else none := by
  by_cases h : 0 < o <;> by_cases h2 : o ≤ most <;> by_cases h3 : least ≤ o <;>
    simp [ckDiv, ckSub, h, h2, h3]

/-! ## Selling X into a bin -/

theorem sellXOver_eq {cap d b gross rate hi lo most least : Nat} (hb : b * b = U64) (hc : cap < d)
    (hg : gross < U64) (hl : lo < U64) (hm : most < U64) :
    sellXOver cap d b gross rate hi lo most least =
      let out := net d gross rate * (hi * U64 + lo) / U64
      if rate ≤ cap ∧ 0 < out ∧ out ≤ most ∧ least ≤ out then some out else none := by
  by_cases hr : rate ≤ cap
  · have hn : net d gross rate < U64 := Nat.lt_of_le_of_lt (Nat.sub_le _ _) hg
    have key := price_steps (hi := hi) hb hn hl (fun o =>
      (ckDiv 1 o).bind fun _ => (ckSub most o).bind fun _ => (ckSub o least).bind fun _ => some o)
    unfold sellXOver
    simp only [bind, pure, ckSub_ok hr, Option.bind_some]
    rw [net_step hg (show rate < d by omega)]
    rw [key]
    simp only [output_checks, hr, true_and]
    by_cases ho : net d gross rate * (hi * U64 + lo) / U64 < U64
    · rw [ite_eq_left ho]
    · rw [ite_eq_right ho, ite_eq_right (by omega)]
  · unfold sellXOver
    simp [ckSub_no (Nat.lt_of_not_le hr), hr]

/-- **`dlmm_sell_x`**: with price `P = hi + lo / 2^64`, it pays `floor(net * P)`. It refuses exactly
when the rate is above 10%, or that amount is zero, above the bin's balance, or below the minimum. -/
theorem sellX_eq {gross rate hi lo most least : Nat} (hg : gross < U64) (hl : lo < U64) (hm : most < U64) :
    sellX gross rate hi lo most least =
      let out := net 1000000000 gross rate * (hi * U64 + lo) / U64
      if rate ≤ 100000000 ∧ 0 < out ∧ out ≤ most ∧ least ≤ out then some out else none :=
  sellXOver_eq (by decide) (by decide) hg hl hm

/-! ## Selling Y into a bin -/

theorem invert_price (n lo w : Nat) (h : 0 < lo) (hw : 0 < w) :
    n * w / lo = n * ((w - 1) / lo) + n * ((w - 1) % lo + 1) / lo := by
  have e : w = lo * ((w - 1) / lo) + ((w - 1) % lo + 1) := by
    have := Nat.div_add_mod (w - 1) lo
    omega
  conv => lhs; rw [e]
  rw [Nat.mul_add, Nat.mul_left_comm, Nat.add_comm, Nat.add_mul_div_left _ _ h, Nat.add_comm]

theorem sellYOver_eq {cap d w gross rate lo most least : Nat} (hw : w + 1 = U64) (hc : cap < d)
    (hg : gross < U64) (hl : lo < U64) (hm : most < U64) :
    sellYOver cap d w gross rate lo most least =
      let out := net d gross rate * U64 / lo
      if rate ≤ cap ∧ 0 < lo ∧ 0 < out ∧ out ≤ most ∧ least ≤ out then some out else none := by
  by_cases hr : rate ≤ cap
  · have hn : net d gross rate < U64 := Nat.lt_of_le_of_lt (Nat.sub_le _ _) hg
    unfold sellYOver
    simp only [bind, pure, ckSub_ok hr, Option.bind_some]
    rw [net_step hg (show rate < d by omega)]
    by_cases h0 : 0 < lo
    · have hi := invert_price (net d gross rate) lo U64 h0 (by decide)
      have hw1 : U64 - 1 = w := by omega
      rw [hw1] at hi
      have hrest : w % lo + 1 ≤ lo := Nat.mod_lt w h0
      have hq : net d gross rate * (w % lo + 1) / lo ≤ net d gross rate := by
        apply Nat.div_le_of_le_mul; rw [Nat.mul_comm lo]; exact Nat.mul_le_mul_left _ hrest
      simp only [ckDiv_ok h0, ckMod_ok h0, ckAdd_ok (show w % lo + 1 < U64 by omega),
        ckMuldiv_ok h0 (Nat.lt_of_le_of_lt hq hn), Option.bind_some]
      rw [hi]
      simp only [hr, h0, true_and]
      by_cases h1 : net d gross rate * (w / lo) < U64
      · by_cases h2 : net d gross rate * (w / lo) + net d gross rate * (w % lo + 1) / lo < U64
        · simp only [ckMul_ok h1, ckAdd_ok h2, Option.bind_some, output_checks]
        · rw [ite_eq_right (by omega)]
          simp only [ckMul_ok h1, ckAdd_no (Nat.le_of_not_lt h2), Option.bind_some, Option.bind_none]
      · simp only [ckMul_no (Nat.le_of_not_lt h1), Option.bind_none]
        generalize net d gross rate * (w % lo + 1) / lo = j
        rw [ite_eq_right (by omega)]
    · simp [ckDiv, h0]
  · unfold sellYOver
    simp [ckSub_no (Nat.lt_of_not_le hr), hr]

/-- **`dlmm_sell_y`**: with price `P = lo / 2^64`, it pays `floor(net / P)`, with the same refusals and
no zero price. -/
theorem sellY_eq {gross rate lo most least : Nat} (hg : gross < U64) (hl : lo < U64) (hm : most < U64) :
    sellY gross rate lo most least =
      let out := net 1000000000 gross rate * U64 / lo
      if rate ≤ 100000000 ∧ 0 < lo ∧ 0 < out ∧ out ≤ most ∧ least ≤ out then some out else none :=
  sellYOver_eq (by decide) (by decide) hg hl hm

/-! ## The round trip -/

/-- What comes back: a constant-product swap at `r / m`, then a bin sale at `s / d`. -/
def back (m d x y spent r hi lo s : Nat) : Nat :=
  net d (net m spent r * y / (x + net m spent r)) s * (hi * U64 + lo) / U64

theorem profit_checks (o most spent cost least : Nat) :
    ((ckSub most o).bind fun _ => (ckSub o spent).bind fun a => (ckSub a cost).bind fun p =>
      (ckSub p least).bind fun _ => some p) =
      if o ≤ most ∧ spent + cost + least ≤ o then some (o - spent - cost) else none := by
  by_cases h : o ≤ most
  · by_cases h1 : spent ≤ o
    · by_cases h2 : cost ≤ o - spent
      · by_cases h3 : least ≤ o - spent - cost
        · rw [ite_eq_left ⟨h, by omega⟩]
          simp only [ckSub_ok h, ckSub_ok h1, ckSub_ok h2, ckSub_ok h3, Option.bind_some]
        · rw [ite_eq_right (by omega)]
          simp only [ckSub_ok h, ckSub_ok h1, ckSub_ok h2, ckSub_no (Nat.lt_of_not_le h3), Option.bind_some,
            Option.bind_none]
      · rw [ite_eq_right (by omega)]
        simp only [ckSub_ok h, ckSub_ok h1, ckSub_no (Nat.lt_of_not_le h2), Option.bind_some, Option.bind_none]
    · rw [ite_eq_right (by omega)]
      simp only [ckSub_ok h, ckSub_no (Nat.lt_of_not_le h1), Option.bind_some, Option.bind_none]
  · rw [ite_eq_right (by omega)]
    simp only [ckSub_no (Nat.lt_of_not_le h), Option.bind_none]

/-- The first check: both reserves are above zero. -/
theorem reserves_check {β : Type} (x y : Nat) (k : Option β) :
    ((ckDiv 1 x).bind fun a => (ckDiv 1 y).bind fun b => (ckAdd a b).bind fun _ => k) =
      if 0 < x ∧ 0 < y then k else none := by
  by_cases hx : 0 < x
  · by_cases hy : 0 < y
    · have h1 : 1 / x ≤ 1 := Nat.div_le_self 1 x
      have h2 : 1 / y ≤ 1 := Nat.div_le_self 1 y
      have hU : 2 < U64 := by decide
      rw [ite_eq_left ⟨hx, hy⟩, ckDiv_ok hx, ckDiv_ok hy, Option.bind_some, Option.bind_some,
        ckAdd_ok (Nat.lt_of_le_of_lt (Nat.add_le_add h1 h2) hU), Option.bind_some]
    · simp [ckDiv, hx, hy]
  · simp [ckDiv, hx]

theorem roundTripOver_eq {cap d b m x y spent r hi lo most s cost least o : Nat} (hb : b * b = U64)
    (hc : cap < d) (hm1 : 0 < m) (hy : y < U64) (hl : lo < U64) (hm : most < U64)
    (ho : net d (net m spent r * y / (x + net m spent r)) s * (hi * U64 + lo) / U64 = o) :
    roundTripOver cap d b (m - 1) m x y spent r hi lo most s cost least =
      if 0 < x ∧ 0 < y ∧ r < m ∧ s ≤ cap ∧ x + spent < U64 ∧ o ≤ most ∧ spent + cost + least ≤ o
      then some (o - spent - cost) else none := by
  unfold roundTripOver
  simp only [bind, pure]
  rw [reserves_check]
  by_cases h0 : 0 < x ∧ 0 < y
  case neg => rw [ite_eq_right h0, ite_eq_right fun h => h0 ⟨h.1, h.2.1⟩]
  rw [ite_eq_left h0]
  obtain ⟨hx0, hy0⟩ := h0
  by_cases hr : r < m
  case neg => simp [ckSub_no (show m - 1 < r by omega), hr]
  by_cases hs : s ≤ cap
  case neg => simp [ckSub_ok (show r ≤ m - 1 by omega), ckSub_no (Nat.lt_of_not_le hs), hs]
  by_cases hin : x + spent < U64
  case neg => simp [ckSub_ok (show r ≤ m - 1 by omega), ckSub_ok hs, ckAdd_no (Nat.le_of_not_lt hin), hin]
  rw [ckSub_ok (show r ≤ m - 1 by omega), Option.bind_some, ckSub_ok hs, Option.bind_some, ckAdd_ok hin,
    Option.bind_some]
  have hf : net m spent r ≤ spent := Nat.sub_le _ _
  rw [net_step (show spent < U64 by omega) hr]
  rw [ckAdd_ok (show x + net m spent r < U64 by omega), Option.bind_some]
  have hmid : net m spent r * y / (x + net m spent r) ≤ y := by
    apply Nat.div_le_of_le_mul; exact Nat.mul_le_mul_right y (Nat.le_add_left _ _)
  rw [ckMuldiv_ok (by omega) (Nat.lt_of_le_of_lt hmid hy), Option.bind_some]
  rw [net_step (Nat.lt_of_le_of_lt hmid hy) (show s < d by omega)]
  have hn : net d (net m spent r * y / (x + net m spent r)) s < U64 :=
    Nat.lt_of_le_of_lt (Nat.sub_le _ _) (Nat.lt_of_le_of_lt hmid hy)
  have key := price_steps (hi := hi) hb hn hl (fun o =>
    (ckSub most o).bind fun _ => (ckSub o spent).bind fun a => (ckSub a cost).bind fun p =>
      (ckSub p least).bind fun _ => some p)
  rw [ho] at key
  rw [key]
  simp only [profit_checks, hx0, hy0, hr, hs, hin, true_and]
  by_cases h : o < U64
  · rw [ite_eq_left h]
  · rw [ite_eq_right h, ite_eq_right (by omega)]

/-- **`round_trip`**: it returns the profit after both pool fees and the cost. It refuses exactly when
an input is out of range, the bin cannot pay, or the trip returns less than the amount spent, the cost
and the minimum profit together. -/
theorem roundTrip_eq {x y spent r hi lo most s cost least : Nat} (hy : y < U64) (hl : lo < U64)
    (hm : most < U64) :
    roundTrip x y spent r hi lo most s cost least =
      let o := back 1000000 1000000000 x y spent r hi lo s
      if 0 < x ∧ 0 < y ∧ r < 1000000 ∧ s ≤ 100000000 ∧ x + spent < U64 ∧ o ≤ most ∧
        spent + cost + least ≤ o then some (o - spent - cost) else none :=
  roundTripOver_eq (cap := 100000000) (d := 1000000000) (b := 4294967296) (m := 1000000)
    (by decide) (by decide) (by decide) hy hl hm rfl

/-- An accepted trip never ends with less than it started with plus the cost and minimum profit. -/
theorem roundTrip_never_short {x y spent r hi lo most s cost least p : Nat} (hy : y < U64) (hl : lo < U64)
    (hm : most < U64) (h : roundTrip x y spent r hi lo most s cost least = some p) :
    least ≤ p ∧ back 1000000 1000000000 x y spent r hi lo s = spent + cost + p := by
  rw [roundTrip_eq hy hl hm] at h
  simp only at h
  split at h
  · rename_i hc
    obtain ⟨_, _, _, _, _, _, hc⟩ := hc
    injection h with h
    omega
  · cases h

/-! ## Settlement -/

/-- **`settle_swap`**: it accepts exactly when the input balance did not rise, at most `max_in` left it,
and at least `min_out` arrived. -/
theorem settle_eq (in_before in_after max_in out_before out_after min_out : Nat) :
    settle in_before in_after max_in out_before out_after min_out =
      if in_after ≤ in_before ∧ in_before ≤ in_after + max_in ∧ out_before + min_out ≤ out_after
      then some (out_after - out_before) else none := by
  unfold settle settleOver
  simp only [bind, pure]
  by_cases h1 : in_after ≤ in_before
  · by_cases h2 : in_before - in_after ≤ max_in
    · by_cases h3 : out_before ≤ out_after
      · by_cases h4 : min_out ≤ out_after - out_before
        · rw [ite_eq_left ⟨h1, by omega, by omega⟩]
          simp only [ckSub_ok h1, ckSub_ok h2, ckSub_ok h3, ckSub_ok h4, Option.bind_some]
        · rw [ite_eq_right (by omega)]
          simp only [ckSub_ok h1, ckSub_ok h2, ckSub_ok h3, ckSub_no (Nat.lt_of_not_le h4), Option.bind_some,
            Option.bind_none]
      · rw [ite_eq_right (by omega)]
        simp only [ckSub_ok h1, ckSub_ok h2, ckSub_no (Nat.lt_of_not_le h3), Option.bind_some, Option.bind_none]
    · rw [ite_eq_right (by omega)]
      simp only [ckSub_ok h1, ckSub_no (Nat.lt_of_not_le h2), Option.bind_some, Option.bind_none]
  · rw [ite_eq_right (by omega)]
    simp only [ckSub_no (Nat.lt_of_not_le h1), Option.bind_none]

/-! ## A fact `verify/wide_expr.py` gives to Z3, beside those in `RaydiumQuote.lean` -/

theorem fact_mul_comm (a b : Nat) : a * b = b * a := Nat.mul_comm a b

end Crust.SwapRoute
