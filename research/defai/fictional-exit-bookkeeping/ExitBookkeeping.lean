import Std

-- Fictional natural-number model, not blockchain semantics or liveness.
structure Record where
  initial : Nat
  available : Nat
  returned : Nat
  deriving DecidableEq

def valid (r : Record) : Prop := r.available + r.returned = r.initial

def returnAll (r : Record) : Record := ⟨r.initial, 0, r.initial⟩

theorem returned_conservation (r : Record) : valid (returnAll r) := by
  simp [valid, returnAll]

theorem zero_remaining (r : Record) : (returnAll r).available = 0 := rfl

theorem initial_preserved (r : Record) : (returnAll r).initial = r.initial := rfl

theorem return_delta (r : Record) (h : valid r) :
    (returnAll r).returned - r.returned = r.available := by
  simp only [valid] at h
  simp only [returnAll]
  omega

theorem idempotent (r : Record) : returnAll (returnAll r) = returnAll r := rfl

#print axioms returned_conservation
#print axioms zero_remaining
#print axioms initial_preserved
#print axioms return_delta
#print axioms idempotent
