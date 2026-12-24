-- Byte arithmetic for signatures in Solana transactions. Core Lean only.
-- Every number is a byte count. Nothing here models a signature scheme or a runtime.
namespace Crust.Svmn0002

/-- A signature and the other bytes of a transaction are within the limit. -/
def Fits (limit other sig : Nat) : Prop := other + sig ≤ limit

/-- Pieces needed when each transaction has `room` bytes for signature data. -/
def pieces (room sig : Nat) : Nat := (sig + room - 1) / room

/-- A signature over the limit fits in no transaction, whatever else it carries. -/
theorem over_limit_never_fits (limit sig : Nat) (h : limit < sig) :
    ∀ other, ¬ Fits limit other sig := by
  intro other hf
  unfold Fits at hf
  omega

/-- Adding bytes never makes an oversized transaction fit. -/
theorem fits_with_fewer_bytes (limit other other' sig : Nat) (hle : other ≤ other')
    (h : Fits limit other' sig) : Fits limit other sig := by
  unfold Fits at *
  omega

/-- `pieces` is enough to carry the whole signature. -/
theorem pieces_cover (room sig : Nat) (hr : 0 < room) : sig ≤ pieces room sig * room := by
  unfold pieces
  have hd := Nat.div_add_mod (sig + room - 1) room
  have hm := Nat.mod_lt (sig + room - 1) hr
  rw [Nat.mul_comm] at hd
  omega

/-- No smaller number of pieces is enough. -/
theorem pieces_least (room sig n : Nat) (hr : 0 < room) (h : sig ≤ n * room) :
    pieces room sig ≤ n := by
  unfold pieces
  have hlt : (sig + room - 1) / room < n + 1 := by
    rw [Nat.div_lt_iff_lt_mul hr, Nat.succ_mul]
    omega
  omega

end Crust.Svmn0002
