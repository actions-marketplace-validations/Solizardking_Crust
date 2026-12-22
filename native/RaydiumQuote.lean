/-!
# The Crust quote is Raydium's exact-in quote

`raydium` transcribes `CurveCalculator::swap_base_input` and the two output checks of the
`swap_base_input` instruction, from raydium-cp-swap 3d69122, with its u128 checks. `kernel` is
generated from `native/examples/raydium_exact_in.crust`; `test_raydium_quote.py` fails if it drifts.

`kernel_eq_raydium`: on every pool, rate and amount in `Domain` the two agree, including on which
swaps are refused. The transcription is compared with Raydium's own Rust code by
`native/raydium_quote.py`. The link from the source to the compiled bytes is `verify/wide_expr.py`,
and the `fact_*` theorems below are the arithmetic facts that proof uses.
-/

namespace Crust.RaydiumQuote

def U64 : Nat := 18446744073709551616
def U128 : Nat := 340282366920938463463374607431768211456

/-! ## Crust's checked operations: `none` is a trap -/

def ckAdd (a b : Nat) : Option Nat := if a + b < U64 then some (a + b) else none
def ckSub (a b : Nat) : Option Nat := if b ≤ a then some (a - b) else none
def ckMul (a b : Nat) : Option Nat := if a * b < U64 then some (a * b) else none
def ckDiv (a b : Nat) : Option Nat := if 0 < b then some (a / b) else none
def ckMuldiv (a b d : Nat) : Option Nat :=
  if 0 < d ∧ a * b / d < U64 then some (a * b / d) else none
def ckCeildiv (a b d : Nat) : Option Nat :=
  if 0 < d ∧ (a * b + d - 1) / d < U64 then some ((a * b + d - 1) / d) else none

-- BEGIN GENERATED
def kernelOver (million most x y gross trade_rate creator_rate creator_on_input minimum : Nat) : Option Nat := do
  let creator_on_output ← ckSub 1 creator_on_input
  let _rate_room ← ckSub (← ckSub most trade_rate) creator_rate
  let input_rate ← ckAdd trade_rate (← ckMul creator_rate creator_on_input)
  let _input_rate_set ← ckDiv 1 (← ckAdd input_rate creator_on_output)
  let _reserves_set ← ckAdd (← ckDiv 1 x) (← ckDiv 1 y)
  let _input_fits ← ckAdd x gross
  let net ← ckSub gross (← ckCeildiv gross input_rate million)
  let swapped ← ckMuldiv net y (← ckAdd x net)
  let out ← ckSub swapped (← ckCeildiv swapped (← ckMul creator_rate creator_on_output) million)
  let _out_set ← ckDiv 1 out
  let _above_minimum ← ckSub out minimum
  return out

def kernel (x y gross trade_rate creator_rate creator_on_input minimum : Nat) : Option Nat :=
  kernelOver 1000000 999999 x y gross trade_rate creator_rate creator_on_input minimum
-- END GENERATED

/-! ## Raydium's code, over u128. A `None` and a failed `unwrap` are both `none`: the swap fails. -/

def add128 (a b : Nat) : Option Nat := if a + b < U128 then some (a + b) else none
def sub128 (a b : Nat) : Option Nat := if b ≤ a then some (a - b) else none
def mul128 (a b : Nat) : Option Nat := if a * b < U128 then some (a * b) else none
def div128 (a b : Nat) : Option Nat := if 0 < b then some (a / b) else none

/-- `fees.rs`, `ceil_div`. -/
def ceilDiv (amount num den : Nat) : Option Nat :=
  if den = 0 then none else do
    div128 (← sub128 (← add128 (← mul128 amount num) den) 1) den

/-- `fees.rs`, `floor_div`. -/
def floorDiv (amount num den : Nat) : Option Nat :=
  if den = 0 then none else do div128 (← mul128 amount num) den

/-- `constant_product.rs`, `swap_base_input_without_fees`. -/
def curve (input x y : Nat) : Option Nat := do
  div128 (← mul128 input y) (← add128 x input)

/-- `calculator.rs`, `swap_base_input`, then the output checks in `instructions/swap_base_input.rs`. -/
def raydiumOver (million x y gross tradeRate creatorRate protocolRate fundRate : Nat)
    (creatorOnInput : Bool) (minimum : Nat) : Option Nat := do
  let (net, tradeFee) ← if creatorOnInput then do
      let total ← ceilDiv gross (tradeRate + creatorRate) million
      let creator ← floorDiv total creatorRate (tradeRate + creatorRate)
      let trade ← sub128 total creator
      pure ((← sub128 gross total), trade)
    else do
      let trade ← ceilDiv gross tradeRate million
      pure ((← sub128 gross trade), trade)
  let _protocol ← floorDiv tradeFee protocolRate million
  let _fund ← floorDiv tradeFee fundRate million
  let swapped ← curve net x y
  let output ← if creatorOnInput then pure swapped else do
      sub128 swapped (← ceilDiv swapped creatorRate million)
  let _newInput ← add128 x net
  let _newOutput ← sub128 y swapped
  if output < U64 ∧ 0 < output ∧ minimum ≤ output then some output else none

/-- `FEE_RATE_DENOMINATOR_VALUE` is one million. -/
def raydium := raydiumOver 1000000

/-- What a Raydium pool and its config can hold, for a token whose supply fits u64. -/
structure DomainOver (million x y gross tradeRate creatorRate protocolRate fundRate minimum : Nat) : Prop where
  x_pos : 0 < x
  y_pos : 0 < y
  y_lt : y < U64
  input : x + gross < U64
  rates : tradeRate + creatorRate < million
  protocol_le : protocolRate ≤ million
  fund_le : fundRate ≤ million
  minimum_lt : minimum < U64

abbrev Domain := DomainOver 1000000

/-! ## Arithmetic. `d` is the rate denominator. -/

/-- The fee on `a` at rate `r / d`, rounded up. -/
def fee (d a r : Nat) : Nat := (a * r + d - 1) / d
def net (d gross rate : Nat) : Nat := gross - fee d gross rate
def swap (d x y gross rate : Nat) : Nat := net d gross rate * y / (x + net d gross rate)

theorem fee_le {d : Nat} (a r : Nat) (h : r < d) : fee d a r ≤ a := by
  unfold fee
  have hm : a * r ≤ d * a := by rw [Nat.mul_comm d]; exact Nat.mul_le_mul_left a (by omega)
  apply Nat.le_of_lt_succ
  apply Nat.div_lt_of_lt_mul
  rw [Nat.succ_eq_add_one, Nat.mul_add, Nat.mul_one]
  omega

theorem swap_le (d x y gross rate : Nat) : swap d x y gross rate ≤ y := by
  unfold swap
  apply Nat.div_le_of_le_mul
  rw [Nat.mul_comm]
  rw [Nat.mul_comm (x + _)]
  exact Nat.mul_le_mul_left y (Nat.le_add_left _ _)

theorem mul_lt_u128 {a b : Nat} (ha : a < U64) (hb : b < U64) : a * b < U128 :=
  Nat.lt_of_lt_of_eq (Nat.mul_lt_mul'' ha hb) (by decide)

theorem ckAdd_ok {a b : Nat} (h : a + b < U64) : ckAdd a b = some (a + b) := ite_eq_left h
theorem ckSub_ok {a b : Nat} (h : b ≤ a) : ckSub a b = some (a - b) := ite_eq_left h
theorem ckMul_ok {a b : Nat} (h : a * b < U64) : ckMul a b = some (a * b) := ite_eq_left h
theorem ckDiv_ok {a b : Nat} (h : 0 < b) : ckDiv a b = some (a / b) := ite_eq_left h
theorem add128_ok {a b : Nat} (h : a + b < U128) : add128 a b = some (a + b) := ite_eq_left h
theorem sub128_ok {a b : Nat} (h : b ≤ a) : sub128 a b = some (a - b) := ite_eq_left h
theorem mul128_ok {a b : Nat} (h : a * b < U128) : mul128 a b = some (a * b) := ite_eq_left h
theorem div128_ok {a b : Nat} (h : 0 < b) : div128 a b = some (a / b) := ite_eq_left h

theorem ceilDiv_eq {d : Nat} (a r : Nat) (ha : a < U64) (hr : r < d) (hd : d < U64) :
    ceilDiv a r d = some (fee d a r) := by
  have hm : a * r ≤ 18446744073709551615 * (d - 1) :=
    Nat.mul_le_mul (by unfold U64 at ha; omega) (by omega)
  have h2 : a * r + d < U128 := by unfold U64 at hd; unfold U128; omega
  unfold ceilDiv
  rw [ite_eq_right (by omega)]
  simp only [mul128_ok (show a * r < U128 by omega), add128_ok h2, sub128_ok (show 1 ≤ a * r + d by omega),
    div128_ok (show 0 < d by omega), bind, Option.bind, fee]

theorem ckCeildiv_eq {d : Nat} (a r : Nat) (ha : a < U64) (hr : r < d) :
    ckCeildiv a r d = some (fee d a r) := by
  have := fee_le a r hr
  unfold fee at this
  unfold ckCeildiv fee
  exact ite_eq_left ⟨by omega, by omega⟩

theorem floorDiv_eq (a r d : Nat) (ha : a < U64) (hr : r < U64) (hd : 0 < d) :
    floorDiv a r d = some (a * r / d) := by
  unfold floorDiv
  rw [ite_eq_right (by omega)]
  simp only [mul128_ok (mul_lt_u128 ha hr), div128_ok hd, bind, Option.bind]

/-! ## Both sides reduce to the same formula -/

/-- The rate charged on the input, and the rate charged on the output. -/
def inRate (t c : Nat) (onInput : Bool) : Nat := if onInput then t + c else t
def outRate (c : Nat) (onInput : Bool) : Nat := if onInput then 0 else c

def output (d x y gross t c : Nat) (onInput : Bool) : Nat :=
  let s := swap d x y gross (inRate t c onInput)
  s - fee d s (outRate c onInput)

/-- A quote is refused when the input rate is zero in creator-on-input mode, the output is zero, or
the output is below the minimum. -/
def quote (d x y gross t c : Nat) (onInput : Bool) (minimum : Nat) : Option Nat :=
  let o := output d x y gross t c onInput
  if (onInput = true → 0 < t + c) ∧ 0 < o ∧ minimum ≤ o then some o else none

theorem fee_zero {d : Nat} (a : Nat) (h : 0 < d) : fee d a 0 = 0 := by
  simp only [fee, Nat.mul_zero, Nat.zero_add]
  exact Nat.div_eq_of_lt (by omega)

/-- The three checks on the output, as the kernel makes them. -/
theorem output_checks (o m : Nat) :
    ((ckDiv 1 o).bind fun _ => (ckSub o m).bind fun _ => some o) =
      if 0 < o ∧ m ≤ o then some o else none := by
  by_cases h : 0 < o <;> by_cases h2 : m ≤ o <;> simp [ckDiv, ckSub, h, h2]

theorem kernel_eq_quote {d x y gross t c p f m : Nat} (hd : d < U64) (h : DomainOver d x y gross t c p f m) (onInput : Bool) :
    kernelOver d (d - 1) x y gross t c (if onInput then 1 else 0) m = quote d x y gross t c onInput m := by
  obtain ⟨hx, hy, hyl, hin, hr, _, _, _⟩ := h
  have hU : 2 < U64 := by decide
  have hg : gross < U64 := by omega
  have hrate : inRate t c onInput < d := by unfold inRate; split <;> omega
  have hout : outRate c onInput < d := by unfold outRate; split <;> omega
  have hfee := fee_le gross _ hrate
  have hs := swap_le d x y gross (inRate t c onInput)
  have hf2 := fee_le (swap d x y gross (inRate t c onInput)) _ hout
  have h1x : 1 / x ≤ 1 := Nat.div_le_self 1 x
  have h1y : 1 / y ≤ 1 := Nat.div_le_self 1 y
  have hxn : x + (gross - fee d gross (inRate t c onInput)) < U64 := by omega
  have hmd : ckMuldiv (gross - fee d gross (inRate t c onInput)) y
      (x + (gross - fee d gross (inRate t c onInput))) = some (swap d x y gross (inRate t c onInput)) := by
    unfold ckMuldiv
    unfold swap net at hs ⊢
    exact ite_eq_left ⟨by omega, by omega⟩
  have hcI := ckCeildiv_eq gross _ hg hrate
  have hcO := ckCeildiv_eq (swap d x y gross (inRate t c onInput)) _ (by omega) hout
  have e1 := ckSub_ok (show t ≤ (d - 1) by omega)
  have e2 := ckSub_ok (show c ≤ (d - 1) - t by omega)
  have e5 := ckDiv_ok (a := 1) hx
  have e6 := ckDiv_ok (a := 1) hy
  have e7 := ckAdd_ok (show 1 / x + 1 / y < U64 by omega)
  have e8 := ckAdd_ok hin
  have e9 := ckSub_ok hfee
  have e10 := ckAdd_ok hxn
  have e11 := ckSub_ok hf2
  cases onInput with
  | false =>
    simp only [inRate, outRate, Bool.false_eq_true, ite_false] at *
    have a1 : ckMul c 0 = some 0 := ckMul_ok (by simp [U64])
    have a2 : ckAdd t 0 = some t := ckAdd_ok (by omega)
    have a3 : ckAdd t 1 = some (t + 1) := ckAdd_ok (by omega)
    have a4 : ckMul c 1 = some c := by rw [ckMul_ok (by omega), Nat.mul_one]
    have a5 := ckDiv_ok (a := 1) (show 0 < t + 1 by omega)
    have a6 : ckSub 1 0 = some 1 := rfl
    simp only [kernelOver, bind, Option.bind_some, pure, e1, e2, e5, e6, e7, e8, e9, e10, e11, hcI, hcO, hmd,
      a1, a2, a3, a4, a5, a6, output_checks, quote, output, inRate, outRate, Bool.false_eq_true, ite_false,
      false_implies, true_and]
  | true =>
    simp only [inRate, outRate, ite_true] at *
    have a1 : ckMul c 1 = some c := by rw [ckMul_ok (by omega), Nat.mul_one]
    have a2 : ckAdd t c = some (t + c) := ckAdd_ok (by omega)
    have a3 : ckAdd (t + c) 0 = some (t + c) := ckAdd_ok (by omega)
    have a4 : ckMul c 0 = some 0 := ckMul_ok (by simp [U64])
    have a6 : ckSub 1 1 = some 0 := rfl
    by_cases h0 : 0 < t + c
    · have a5 := ckDiv_ok (a := 1) h0
      simp only [kernelOver, bind, Option.bind_some, pure, e1, e2, e5, e6, e7, e8, e9, e10, e11, hcI, hcO, hmd,
        a1, a2, a3, a4, a5, a6, output_checks, quote, output, inRate, outRate, ite_true, h0, true_implies,
        true_and]
    · have a5 : ckDiv 1 (t + c) = none := ite_eq_right h0
      simp only [kernelOver, bind, Option.bind_some, Option.bind_none, e1, e2, a1, a2, a3, a5, a6, quote, h0,
        true_implies, false_and, ite_false]

theorem raydium_eq_quote {d x y gross t c p f m : Nat} (hd : d < U64) (h : DomainOver d x y gross t c p f m) (onInput : Bool) :
    raydiumOver d x y gross t c p f onInput m = quote d x y gross t c onInput m := by
  obtain ⟨hx, _, hyl, hin, hr, hp, hf, _⟩ := h
  have hU : 2 < U64 := by decide
  have h64 : U64 + U64 < U128 := by decide
  have hg : gross < U64 := by omega
  have hrate : inRate t c onInput < d := by unfold inRate; split <;> omega
  have hout : outRate c onInput < d := by unfold outRate; split <;> omega
  have hfee := fee_le gross _ hrate
  have hs := swap_le d x y gross (inRate t c onInput)
  have hf2 := fee_le (swap d x y gross (inRate t c onInput)) _ hout
  have hcI := ceilDiv_eq gross _ hg hrate hd
  have e9 := sub128_ok hfee
  have hcurve : curve (gross - fee d gross (inRate t c onInput)) x y =
      some (swap d x y gross (inRate t c onInput)) := by
    unfold curve
    simp only [mul128_ok (mul_lt_u128 (show gross - fee d gross (inRate t c onInput) < U64 by omega) hyl),
      add128_ok (show x + (gross - fee d gross (inRate t c onInput)) < U128 by omega),
      div128_ok (show 0 < x + (gross - fee d gross (inRate t c onInput)) by omega), bind, Option.bind]
    rfl
  have n1 := add128_ok (show x + (gross - fee d gross (inRate t c onInput)) < U128 by omega)
  have n2 := sub128_ok hs
  cases onInput with
  | false =>
    simp only [inRate, outRate, Bool.false_eq_true, ite_false] at *
    have q1 := floorDiv_eq (fee d gross t) p d (by omega) (by omega) (by omega)
    have q2 := floorDiv_eq (fee d gross t) f d (by omega) (by omega) (by omega)
    have hcO := ceilDiv_eq (swap d x y gross t) _ (by omega) hout hd
    have e11 := sub128_ok hf2
    have hlt : swap d x y gross t - fee d (swap d x y gross t) c < U64 := by omega
    simp only [raydiumOver, bind, Option.bind_some, pure, hcI, e9, q1, q2, hcurve, hcO, e11, n1, n2, quote, output,
      inRate, outRate, Bool.false_eq_true, ite_false, false_implies, true_and, hlt]
  | true =>
    simp only [inRate, outRate, ite_true] at *
    have hlt : swap d x y gross (t + c) < U64 := by omega
    by_cases h0 : 0 < t + c
    · have hsplit := floorDiv_eq (fee d gross (t + c)) c (t + c) (by omega) (by omega) h0
      have hle : fee d gross (t + c) * c / (t + c) ≤ fee d gross (t + c) :=
        Nat.div_le_of_le_mul (by rw [Nat.mul_comm (t + c)]; exact Nat.mul_le_mul_left _ (by omega))
      have e12 := sub128_ok hle
      have htf := Nat.sub_le (fee d gross (t + c)) (fee d gross (t + c) * c / (t + c))
      have q1 := floorDiv_eq (fee d gross (t + c) - fee d gross (t + c) * c / (t + c)) p d (by omega)
        (by omega) (by omega)
      have q2 := floorDiv_eq (fee d gross (t + c) - fee d gross (t + c) * c / (t + c)) f d (by omega)
        (by omega) (by omega)
      simp only [raydiumOver, bind, Option.bind_some, pure, hcI, hsplit, e12, e9, q1, q2, hcurve, n1, n2, quote,
        output, inRate, outRate, ite_true, fee_zero _ (show 0 < d by omega), Nat.sub_zero, h0, true_implies, true_and, hlt]
    · have hz : t + c = 0 := by omega
      have hn : floorDiv (fee d gross (t + c)) c (t + c) = none := by unfold floorDiv; exact ite_eq_left hz
      simp only [raydiumOver, bind, Option.bind_some, Option.bind_none, hcI, hn, quote, h0, ite_true, true_implies,
        false_and, ite_false]

/-! ## The results -/

/-- The kernel is Raydium's quote on the whole domain, refusals included. -/
theorem kernel_eq_raydium {x y gross t c p f m : Nat} (d : Domain x y gross t c p f m) (onInput : Bool) :
    kernel x y gross t c (if onInput then 1 else 0) m = raydium x y gross t c p f onInput m :=
  (kernel_eq_quote (d := 1000000) (by decide) d onInput).trans
    (raydium_eq_quote (by decide) d onInput).symm

/-- The minimum is an exact boundary: a swap that pays `out` is accepted for every minimum up to
`out`, and refused for every one above it. -/
theorem minimum_boundary {d x y gross t c m out : Nat} (onInput : Bool)
    (h : quote d x y gross t c onInput 0 = some out) :
    quote d x y gross t c onInput m = if m ≤ out then some out else none := by
  unfold quote at h ⊢
  simp only [Nat.zero_le, and_true] at h
  split at h
  · next hc =>
    cases h
    by_cases hm : m ≤ output d x y gross t c onInput
    · rw [ite_eq_left ⟨hc.1, hc.2, hm⟩, ite_eq_left hm]
    · rw [ite_eq_right fun h => hm h.2.2, ite_eq_right hm]
  · contradiction

/-- An accepted swap never lowers the product of the reserves. -/
theorem product_kept (d x y gross rate : Nat) :
    x * y ≤ (x + net d gross rate) * (y - swap d x y gross rate) := by
  have hq : (x + net d gross rate) * swap d x y gross rate ≤ net d gross rate * y := Nat.mul_div_le _ _
  rw [Nat.mul_sub, Nat.add_mul]
  omega

/-! ## The arithmetic facts `verify/wide_expr.py` gives to Z3 -/

theorem fact_product_fits (a b max : Nat) (hb : 0 < b) : a ≤ max / b ↔ a * b ≤ max :=
  Nat.le_div_iff_mul_le hb

theorem fact_quotient_le (n d : Nat) (hd : 0 < d) : n / d ≤ n ∧ n % d < d :=
  ⟨Nat.div_le_self n d, Nat.mod_lt n hd⟩

theorem fact_quotient_lt (n d : Nat) (hd : 0 < d) (hr : 0 < n % d) : n / d < n := by
  have h1 : d ≠ 1 := by intro h; subst h; omega
  have hn : 0 < n := by
    rcases Nat.eq_zero_or_pos n with h | h
    · subst h; simp at hr
    · exact h
  exact Nat.div_lt_self hn (by omega)

theorem fact_low_exact (n d : Nat) (hd : 0 < d) (hle : d < U64) :
    n / d * d % U64 = n % U64 ↔ n % d = 0 := by
  have h := Nat.div_add_mod n d
  have hlt := Nat.mod_lt n hd
  rw [Nat.mul_comm] at h
  generalize n / d * d = k at h ⊢
  generalize n % d = r at h hlt ⊢
  subst h
  unfold U64 at *
  omega

theorem fact_ceil (n d : Nat) (hd : 0 < d) :
    n / d + (if n % d = 0 then 0 else 1) = (n + d - 1) / d := by
  have h := Nat.div_add_mod n d
  have hlt := Nat.mod_lt n hd
  symm
  split
  · next h0 =>
    rw [Nat.add_zero]
    apply Nat.div_eq_of_lt_le
    · rw [Nat.mul_comm]; omega
    · rw [Nat.add_mul, Nat.one_mul, Nat.mul_comm]; omega
  · next h0 =>
    apply Nat.div_eq_of_lt_le
    · rw [Nat.add_mul, Nat.one_mul, Nat.mul_comm]; omega
    · rw [Nat.add_mul, Nat.add_mul, Nat.one_mul, Nat.mul_comm]; omega

end Crust.RaydiumQuote
