import Spec
theorem claim (n : Nat) (h : small n) : double n + step < 30 + spare + digit.1 + six := by
  unfold small at h; unfold double step; omega
