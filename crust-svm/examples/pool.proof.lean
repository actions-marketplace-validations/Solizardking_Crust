import CrustSVM

/-! `crust-svm prove examples/pool.crust` picks this file up by name. Anything not proved here is
left to the automation. -/

crust_file "pool.crust"

/-- Paying out `⌊y·d / (x+d)⌋` for a deposit of `d` never shrinks the product of the reserves. -/
theorem product_grows (x y d : Nat) : x * y ≤ (x + d) * (y - y * d / (x + d)) := by
  have h : (x + d) * (y * d / (x + d)) ≤ y * d := Nat.mul_div_le _ _
  rw [Nat.mul_sub, Nat.add_mul, Nat.mul_comm d y]
  omega

theorem pool.swap_x_for_y.k_grows.proof : pool.swap_x_for_y.k_grows := by
  crust_unfold pool.swap_x_for_y.k_grows
  exact_mod_cast product_grows _ _ _

crust_verify pool
