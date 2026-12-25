import Clarity

/-!
# The capped counter, for every amount and any number of calls

`step` says in plain arithmetic what one call should do. `save_exact` proves that the Clarity
contract does exactly that, and `never_over_cap` that no sequence of calls passes the cap.
-/
namespace CappedCounter
open Clarity

clarity_contract Counter from "capped-counter.clar" at "SP000000000000000000002Q6VF78.capped-counter" version 4
clarity_world world := [Counter]

abbrev counter := Counter.contract.id
attribute [clar_find] counter

def maxU64 : Nat := 18446744073709551615

/-- What one call should do: the new saved amount, or `none` if the call is refused. -/
def step (cap saved amount : Nat) : Option Nat :=
  if amount ≤ maxU64 ∧ amount ≤ cap - saved then some (saved + amount) else none

/-- `step` is the check in Crust's `piggy_bank.crust`: `require saved + amount <= cap`. Crust's amounts are 64-bit, and its
account always has `saved <= cap`. -/
theorem step_is_crust_rule {cap saved amount : Nat} (h : saved ≤ cap) (hc : cap ≤ maxU64) :
    step cap saved amount = if saved + amount ≤ cap then some (saved + amount) else none := by
  unfold step
  by_cases c : saved + amount ≤ cap
  · have : amount ≤ maxU64 ∧ amount ≤ cap - saved := by omega
    simp only [c, this, and_self, ite_true]
  · have : ¬ (amount ≤ maxU64 ∧ amount ≤ cap - saved) := by omega
    simp only [c, this, ite_false]

def number (s : State) (name : String) : Nat := match s.var counter name with
  | some (.uint x) => x
  | _ => 0
abbrev cap (s : State) := number s "cap"
abbrev saved (s : State) := number s "saved"

theorem read_cap {s : State} (h : world.Typed s) : s.var counter "cap" = some (.uint (cap s)) := by
  obtain ⟨v, hv, ht⟩ := h.var counter "cap" rfl
  simp only [clar_typed] at ht
  obtain ⟨n, rfl⟩ := ht
  simp [cap, number, hv]

theorem read_saved {s : State} (h : world.Typed s) : s.var counter "saved" = some (.uint (saved s)) := by
  obtain ⟨v, hv, ht⟩ := h.var counter "saved" rfl
  simp only [clar_typed] at ht
  obtain ⟨n, rfl⟩ := ht
  simp [saved, number, hv]

/-- Storage has its declared types, and the saved amount is within a cap of at most 64 bits. -/
structure Within (s : State) : Prop where
  typed : world.Typed s
  bounded : saved s ≤ cap s
  small : cap s ≤ maxU64

/-- What a call to `save` returns and leaves. -/
abbrev save (d : Nat) (ctx : Ctx) (a : Nat) (s : State) :=
  (callN world (d + 3) true ctx counter "save" [.uint a] s).result s

/-- **For every amount that a `uint` can hold and every caller, `save` does exactly what `step` says.**
It returns `(ok true)` and stores the sum, or returns `(err u1)` and changes nothing. It never aborts. -/
theorem save_exact (d : Nat) (ctx : Ctx) (s : State) (h : Within s) (a : Nat) (ha : a ≤ maxUint) :
    match step (cap s) (saved s) a with
    | some n => save d ctx a s = (some (.ok (.bool true)), s.setVar counter "saved" (.uint n))
    | none => save d ctx a s = (some (.err (.uint 1)), s) := by
  have h1 := read_cap h.typed
  have h2 := read_saved h.typed
  have h3 := h.bounded
  have h4 := h.small
  have h5 : maxUint = 340282366920938463463374607431768211455 := rfl
  by_cases c1 : a ≤ 18446744073709551615
  · by_cases c2 : a ≤ cap s - saved s
    · have c3 : saved s + a ≤ maxUint := by simp only [maxU64] at h4; omega
      have c4 : ¬ maxUint < a := by omega
      simp only [step, maxU64, c1, c2, and_self, ite_true]
      simp only [save, clar_find] at h1 h2 c2 c3 ⊢
      clar_step [h1, h2, h3, c1, c2, c3, c4]
      rfl
    · have c4 : ¬ maxUint < a := by omega
      simp only [step, c2, and_false, ite_false]
      simp only [save, clar_find] at h1 h2 c2 ⊢
      clar_step [h1, h2, h3, c1, c2, c4]
      rfl
  · have c4 : ¬ maxUint < a := by omega
    simp only [step, maxU64, c1, false_and, ite_false]
    simp only [save, clar_find] at h1 h2 ⊢
    clar_step [h1, h2, h3, c1, c4]
    rfl

/-! ## Any number of calls -/

/-- One call keeps the cap where it was, and the saved amount within it. -/
theorem Within.save {s : State} (h : Within s) (d : Nat) (ctx : Ctx) (a : Nat) (ha : a ≤ maxUint) :
    Within (save d ctx a s).2 ∧ cap (save d ctx a s).2 = cap s ∧ saved s ≤ saved (save d ctx a s).2 := by
  have typed := (h.typed.call world.declared (d + 3) ctx counter "save" [.uint a]).result h.typed
  have e := save_exact d ctx s h a ha
  have hb := h.bounded
  change world.Typed (CappedCounter.save d ctx a s).2 at typed
  generalize hn : step (cap s) (saved s) a = r at e
  cases r with
  | none => simp only at e; rw [e]; exact ⟨h, rfl, Nat.le_refl _⟩
  | some n =>
    simp only at e
    rw [e] at typed ⊢
    have hc : cap (s.setVar counter "saved" (.uint n)) = cap s := by simp [cap, number, State.setVar]
    have hs : saved (s.setVar counter "saved" (.uint n)) = n := by simp [saved, number, State.setVar]
    have : n = saved s + a ∧ a ≤ cap s - saved s := by
      simp only [step] at hn; split at hn <;> simp_all
    exact ⟨⟨typed, by rw [hc, hs]; omega, by rw [hc]; exact h.small⟩, hc, by rw [hs]; omega⟩

/-- The state after a list of calls, each by any caller. -/
def run (d : Nat) (s : State) (calls : List (Ctx × Nat)) : State :=
  calls.foldl (fun s c => (save d c.1 c.2 s).2) s

/-- **After any calls by anyone, in any order, the saved amount is within the original cap and has not gone down.** -/
theorem never_over_cap {s : State} (h : Within s) (d : Nat) (calls : List (Ctx × Nat)) (ha : ∀ c ∈ calls, c.2 ≤ maxUint) :
    saved (run d s calls) ≤ cap s ∧ cap (run d s calls) = cap s ∧ saved s ≤ saved (run d s calls) := by
  induction calls generalizing s with
  | nil => exact ⟨h.bounded, rfl, Nat.le_refl _⟩
  | cons c rest ih =>
    have ⟨hw, hc, hs⟩ := h.save d c.1 c.2 (ha c (by simp))
    have ⟨r1, r2, r3⟩ := ih hw fun c' hc' => ha c' (by simp [hc'])
    rw [hc] at r1 r2
    exact ⟨r1, r2, Nat.le_trans hs r3⟩

/-- A newly deployed counter starts at zero with a cap of 100. -/
theorem starts_within (d : Nat) (s : State) (h : world.Fits s) :
    ∃ s', world.deployAll d world s = .ok () s' ∧ Within s' ∧ cap s' = 100 ∧ saved s' = 0 := by
  refine ⟨_, rfl, ⟨World.typed_deployed world.declared (d := d) h rfl, ?_, ?_⟩, ?_, ?_⟩ <;>
    simp [cap, saved, number, State.setVar, maxU64]

end CappedCounter

check_axioms CappedCounter.save_exact
check_axioms CappedCounter.never_over_cap
check_axioms CappedCounter.starts_within
check_axioms CappedCounter.step_is_crust_rule
