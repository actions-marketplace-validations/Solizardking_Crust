/-! Why `once value per account` holds, for every Crust program and any number of calls.

The prover (`prove_once` in `verify/program.py`) finds a field of the account that counts,
and proves two facts about the compiled program with Z3. They are `counts` and `keeps`
below. This file shows that they are enough. Nothing here depends on a particular program. -/
namespace Crust.Once

variable {State : Type} {counter : State → Nat}
  -- `call s (some v) t`: the instruction with the `once` rule accepted `v` and took the account from `s` to `t`.
  -- `call s none t`: any other successful call did.
  {call : State → Option Nat → State → Prop}

/-- Everything that ever happens to one account, with the accepted values in order. -/
inductive History (call : State → Option Nat → State → Prop) : State → List Nat → State → Prop
  | start (s : State) : History call s [] s
  | accepted {s t u : State} {v : Nat} {rest : List Nat} :
      call s (some v) t → History call t rest u → History call s (v :: rest) u
  | other {s t u : State} {rest : List Nat} :
      call s none t → History call t rest u → History call s rest u

theorem at_least (counts : ∀ s v t, call s (some v) t → counter s ≤ v ∧ v < counter t)
    (keeps : ∀ s t, call s none t → counter s ≤ counter t)
    {s u : State} {values : List Nat} (h : History call s values u) :
    ∀ v ∈ values, counter s ≤ v := by
  induction h with
  | start => intro v hv; cases hv
  | accepted first _ ih =>
    have := counts _ _ _ first
    intro w hw
    cases hw with
    | head => omega
    | tail _ hw => have := ih w hw; omega
  | other first _ ih =>
    have := keeps _ _ first
    intro w hw
    have := ih w hw
    omega

/-- Accepted values only ever go up. -/
theorem always_increasing (counts : ∀ s v t, call s (some v) t → counter s ≤ v ∧ v < counter t)
    (keeps : ∀ s t, call s none t → counter s ≤ counter t)
    {s u : State} {values : List Nat} (h : History call s values u) :
    values.Pairwise (· < ·) := by
  induction h with
  | start => exact List.Pairwise.nil
  | accepted first rest ih =>
    have := counts _ _ _ first
    refine List.Pairwise.cons (fun w hw => ?_) ih
    have := at_least counts keeps rest w hw
    omega
  | other _ _ ih => exact ih

/-- No value is ever accepted twice. -/
theorem never_twice (counts : ∀ s v t, call s (some v) t → counter s ≤ v ∧ v < counter t)
    (keeps : ∀ s t, call s none t → counter s ≤ counter t)
    {s u : State} {values : List Nat} (h : History call s values u) : values.Nodup :=
  (always_increasing counts keeps h).imp fun h => Nat.ne_of_lt h

/-- The first fact is needed: a call that does not move the counter accepts a value twice. -/
theorem counting_is_needed : ∃ call : Nat → Option Nat → Nat → Prop,
    (∀ s t, call s none t → s ≤ t) ∧ History call 0 [5, 5] 0 :=
  ⟨fun s v t => v.isSome ∧ s = t, fun _ _ h => by simp at h,
    .accepted ⟨rfl, rfl⟩ (.accepted ⟨rfl, rfl⟩ (.start 0))⟩

/-- So is the second: if another call can lower the counter, an old value works again. -/
theorem keeping_is_needed : ∃ call : Nat → Option Nat → Nat → Prop,
    (∀ s v t, call s (some v) t → s ≤ v ∧ v < t) ∧ History call 0 [0, 0] 1 :=
  ⟨fun s v t => (v = some s ∧ t = s + 1) ∨ (v = none ∧ t = 0),
    fun s v t h => by rcases h with ⟨h, rfl⟩ | ⟨h, _⟩ <;> simp at h; subst h; omega,
    .accepted (Or.inl ⟨rfl, rfl⟩) (.other (Or.inr ⟨rfl, rfl⟩) (.accepted (Or.inl ⟨rfl, rfl⟩) (.start 1)))⟩

end Crust.Once
