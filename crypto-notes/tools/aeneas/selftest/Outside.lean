/-! Stands for Mathlib. The class is arranged differently in the two builds. -/

class Ring (α : Type) where (plus times : α → α → α) -- A
class Ring (α : Type) where (times plus : α → α → α) -- B
@[reducible] def Ring.toAdd {α} [Ring α] : Add α := ⟨Ring.plus⟩
@[reducible] def Ring.toMul {α} [Ring α] : Mul α := ⟨Ring.times⟩
instance : Ring Nat := { plus := Nat.add, times := Nat.mul } -- A
instance : Ring Nat := { plus := Nat.add, times := Nat.pow } -- B

def badOutside (x : Nat) : Nat := x + 1 -- A
def badOutside (x : Nat) : Nat := x + 2 -- B
structure BadOutsideType where private mk :: x : Nat deriving Inhabited -- A
structure BadOutsideType where private mk :: x : Int deriving Inhabited -- B
