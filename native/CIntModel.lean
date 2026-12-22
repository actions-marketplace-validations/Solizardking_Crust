import Std.Tactic

/-!
# Bit-precise C fixed-width model

This module is the semantic core of Crust's strict C11 fixed-width subset.
Unsigned addition, subtraction, and multiplication are the wrapping
operations of `BitVec` (mathematical values mod `2^width`). Signed
overflow, division by zero, `INT_MIN / -1`, and a shift amount that is
not strictly less than the width are undefined behavior: the model
returns `none` instead of inventing a result.

`BitVec.udiv` by zero is `0` in Lean. That is not C. `u64Div?` returns
`none` in that case. Proofs about C programs use the `Option` operations.

The Nat wrappers (`wrapAdd`, `wrapMul`, `wrapSub`) are proved equal to
the `BitVec` operations via `toNat`. Universal arithmetic goals are
discharged on `Nat` with `omega` and `decide`, because `bv_decide` does
not close goals that mix `BitVec` with `toNat`.

These are theorems about the model. They are not theorems about GCC's
generated machine code.
-/

set_option warningAsError true

namespace Crust.CInt

def pow2 (w : Nat) : Nat := 2 ^ w

def wrapMul (w a b : Nat) : Nat := (a * b) % pow2 w
def wrapAdd (w a b : Nat) : Nat := (a + b) % pow2 w
def wrapSub (w a b : Nat) : Nat := (a + (pow2 w - b % pow2 w)) % pow2 w

/-- Unsigned division. Zero divisor is undefined behavior, not Lean's `0`. -/
def uDiv? (a b : Nat) : Option Nat :=
  if b = 0 then none else some (a / b)

def uMod? (a b : Nat) : Option Nat :=
  if b = 0 then none else some (a % b)

/-- Logical shift. `s ≥ w` is undefined behavior in C. -/
def uShl? (w a s : Nat) : Option Nat :=
  if s < w then some ((a * pow2 s) % pow2 w) else none

def uShr? (w a s : Nat) : Option Nat :=
  if s < w then some (a / pow2 s) else none

theorem u64_add_toNat (a b : BitVec 64) :
    (a + b).toNat = (a.toNat + b.toNat) % 2 ^ 64 := by
  simp [BitVec.toNat_add]

theorem u64_mul_toNat (a b : BitVec 64) :
    (a * b).toNat = a.toNat * b.toNat % 2 ^ 64 := by
  simp [BitVec.toNat_mul]

theorem u64_sub_toNat (a b : BitVec 64) :
    (a - b).toNat = (2 ^ 64 - b.toNat + a.toNat) % 2 ^ 64 := by
  simp [BitVec.toNat_sub]

theorem u128_mul_toNat (a b : BitVec 128) :
    (a * b).toNat = a.toNat * b.toNat % 2 ^ 128 := by
  simp [BitVec.toNat_mul]

theorem wrapAdd_eq_bitvec (a b : BitVec 64) :
    wrapAdd 64 a.toNat b.toNat = (a + b).toNat := by
  simp [wrapAdd, pow2, BitVec.toNat_add]

theorem wrapMul_eq_bitvec (a b : BitVec 64) :
    wrapMul 64 a.toNat b.toNat = (a * b).toNat := by
  simp [wrapMul, pow2, BitVec.toNat_mul]

theorem wrapSub_eq_bitvec (a b : BitVec 64) :
    wrapSub 64 a.toNat b.toNat = (a - b).toNat := by
  unfold wrapSub pow2
  have hb : b.toNat % 2 ^ 64 = b.toNat := Nat.mod_eq_of_lt b.isLt
  rw [hb, BitVec.toNat_sub, Nat.add_comm]

/-- When `b ≤ a < 2^64`, wrapping subtraction agrees with `Nat.sub`. -/
theorem wrapSub_eq_sub (a b : Nat) (ha : a < 2 ^ 64) (hb : b ≤ a) :
    wrapSub 64 a b = a - b := by
  unfold wrapSub pow2
  have hb' : b < 2 ^ 64 := Nat.lt_of_le_of_lt hb ha
  rw [Nat.mod_eq_of_lt hb']
  have hsum : a + (2 ^ 64 - b) = (a - b) + 2 ^ 64 := by omega
  rw [hsum]
  have hsmall : a - b < 2 ^ 64 := Nat.lt_of_le_of_lt (Nat.sub_le a b) ha
  have h := Nat.add_mul_mod_self_left (a - b) (2 ^ 64) 1
  rw [Nat.mul_one] at h
  rw [Nat.mod_eq_of_lt hsmall] at h
  exact h

/-- `amount * num / den ≤ amount` when `num ≤ den` (floor division). -/
theorem fee_le_of (num den amount : Nat) (h : num ≤ den) :
    amount * num / den ≤ amount := by
  have hmul : amount * num ≤ den * amount := by
    rw [Nat.mul_comm amount num]
    exact Nat.mul_le_mul_right amount h
  exact Nat.div_le_of_le_mul hmul

theorem mul_u64_lt_u128 (a b : Nat) (ha : a < 2 ^ 64) (hb : b < 2 ^ 64) :
    a * b < 2 ^ 128 := by
  have ha' : a ≤ 2 ^ 64 - 1 := by omega
  have hb' : b ≤ 2 ^ 64 - 1 := by omega
  exact Nat.lt_of_le_of_lt (Nat.mul_le_mul ha' hb')
    (by decide : (2 ^ 64 - 1) * (2 ^ 64 - 1) < 2 ^ 128)

theorem add_u64_lt_u128 (a b : Nat) (ha : a < 2 ^ 64) (hb : b < 2 ^ 64) :
    a + b < 2 ^ 128 := by omega

/-- Constant-product floor division is at most the output reserve. -/
theorem quote_le_rout (net rin rout : Nat) :
    net * rout / (rin + net) ≤ rout := by
  exact Nat.div_le_of_le_mul (Nat.mul_le_mul_right rout (Nat.le_add_left net rin))

/-! Signed 64-bit arithmetic. The representable range is
`[-2^63, 2^63)`. Overflow and the two division edge cases are `none`. -/

def i64Lo : Int := -(2 ^ 63)
def i64Hi : Int := 2 ^ 63 - 1

def iInRange (s : Int) : Bool :=
  decide (i64Lo ≤ s) && decide (s ≤ i64Hi)

def iadd? (a b : Int) : Option Int :=
  let s := a + b
  if iInRange s then some s else none

def isub? (a b : Int) : Option Int :=
  iadd? a (-b)

def imul? (a b : Int) : Option Int :=
  let s := a * b
  if iInRange s then some s else none

def idiv? (a b : Int) : Option Int :=
  if b = 0 then none
  else if a = i64Lo && b = -1 then none
  else some (a / b)

def imod? (a b : Int) : Option Int :=
  if b = 0 then none
  else if a = i64Lo && b = -1 then none
  else some (a % b)

def i64Add? (a b : BitVec 64) : Option (BitVec 64) :=
  match iadd? a.toInt b.toInt with
  | none => none
  | some s => some (BitVec.ofInt 64 s)

def u64Div? (a b : BitVec 64) : Option (BitVec 64) :=
  if b = 0 then none else some (a.udiv b)

theorem ushl_in_range : uShl? 64 1 63 = some (2 ^ 63) := by decide
theorem ushl_width_ub : uShl? 64 1 64 = none := by decide
theorem ushr_width_ub : uShr? 64 1 64 = none := by decide

theorem iadd_safe : iadd? 1 2 = some 3 := by decide
theorem iadd_max_ub : iadd? (2 ^ 63 - 1) 1 = none := by decide
theorem isub_min_ub : isub? (-(2 ^ 63)) 1 = none := by decide
theorem imul_overflow_ub : imul? (2 ^ 62) 4 = none := by decide
theorem idiv_zero_ub : idiv? 1 0 = none := by decide
theorem idiv_min_neg1_ub : idiv? (-(2 ^ 63)) (-1) = none := by decide

theorem bitvec_udiv_zero_yields_zero : ((1 : BitVec 64) / 0) = 0 := by decide
theorem u64Div_zero_is_none : u64Div? 1 0 = none := by decide

theorem i64Add_max_ub :
    i64Add? (BitVec.ofInt 64 (2 ^ 63 - 1)) (BitVec.ofInt 64 1) = none := by
  decide

theorem toInt_roundtrip_neg : (BitVec.ofInt 64 (-1)).toInt = -1 := by decide

#print axioms u64_add_toNat
#print axioms u64_mul_toNat
#print axioms u64_sub_toNat
#print axioms u128_mul_toNat
#print axioms wrapAdd_eq_bitvec
#print axioms wrapMul_eq_bitvec
#print axioms wrapSub_eq_bitvec
#print axioms wrapSub_eq_sub
#print axioms fee_le_of
#print axioms mul_u64_lt_u128
#print axioms add_u64_lt_u128
#print axioms quote_le_rout
#print axioms ushl_width_ub
#print axioms iadd_max_ub
#print axioms idiv_min_neg1_ub
#print axioms bitvec_udiv_zero_yields_zero
#print axioms u64Div_zero_is_none
#print axioms i64Add_max_ub

end Crust.CInt
