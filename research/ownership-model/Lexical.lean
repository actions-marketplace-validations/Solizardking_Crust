import Std

namespace CrustOwnership

structure State where
  live : Bool
  readers : Nat
  writer : Bool
  deriving DecidableEq, Repr

def Valid (s : State) : Prop :=
  (s.writer = true → s.readers = 0) ∧
  (s.live = false → s.readers = 0 ∧ s.writer = false)

def initial : State := ⟨true, 0, false⟩

theorem initial_valid : Valid initial := by simp [Valid, initial]

theorem shared_preserves (s : State) (_h : Valid s)
    (hl : s.live = true) (hw : s.writer = false) :
    Valid {s with readers := s.readers + 1} := by
  unfold Valid
  constructor <;> simp [hl, hw]

theorem exclusive_preserves (s : State) (hl : s.live = true)
    (hr : s.readers = 0) : Valid {s with writer := true} := by
  simp [Valid, hl, hr]

theorem end_shared_preserves (s : State) (h : Valid s) :
    Valid {s with readers := s.readers - 1} := by
  obtain ⟨hw, hl⟩ := h
  unfold Valid
  constructor
  · intro he
    simp [hw he]
  · intro he
    obtain ⟨hr, hw'⟩ := hl he
    simp [hr, hw']

theorem end_exclusive_preserves (s : State) (h : Valid s) :
    Valid {s with writer := false} := by
  obtain ⟨_, hl⟩ := h
  unfold Valid
  constructor
  · simp
  · intro he
    exact ⟨(hl he).1, rfl⟩

theorem consume_preserves (s : State) (hr : s.readers = 0)
    (hw : s.writer = false) : Valid {s with live := false} := by
  simp [Valid, hr, hw]

#print axioms initial_valid
#print axioms shared_preserves
#print axioms exclusive_preserves
#print axioms end_shared_preserves
#print axioms end_exclusive_preserves
#print axioms consume_preserves
end CrustOwnership
