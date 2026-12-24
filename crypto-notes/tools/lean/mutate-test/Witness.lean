import Proof
theorem eight : small 8 := by unfold small; decide
theorem some_small : ∃ n, small n := ⟨8, eight⟩
theorem sum : (List.range size).sum < 10 ^ 12 := by decide
#guard double 2 == 4
theorem even : double 50 = 100 := by decide +kernel
theorem nine : small 9 := ⟨by decide, (by decide : 9 ≠ 7)⟩
example : six = 6 := by unfold six; with_reducible rfl
instance : Decidable (small n) := by unfold small; infer_instance
theorem eleven : ({} : Sized).n = 11 := rfl
theorem parts (h : small n) : n ≠ 7 := by obtain ⟨_, rest⟩ := h; exact rest
