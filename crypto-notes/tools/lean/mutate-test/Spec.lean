def double (n : Nat) : Nat := n + n
def fast (n : Nat) : Nat := 2 * n
@[csimp] theorem double_eq : double = fast := by
  have : True := trivial
  funext n; unfold double fast; omega
def small (n : Nat) : Prop := n < 10 ∧ n ≠ 7
def step : Nat := 3
def spare : Nat := 5
def size : Nat := 4
def six : Nat := 6
def top : Nat := 9
def digit : Fin 10 := ⟨top, by decide⟩
structure Below (n : Nat) : Prop where
  lt : n < 20
structure Sized where
  n : Nat := 11
theorem step_eq : step = step := by rfl
@[reducible] noncomputable def again {α : Type} (p : α × Nat) : α × Nat := (p.1, p.2)
