/-
CTC1 lifecycle supply accounting (abstract model, core Lean 4 only).

A ledger has mints (ready flag, supply, cap) and a list of balance cells,
each naming its mint.  Operations mirror the lifecycle program:

* initMint k cap: k must not be an initialized mint (its account was all
  zero) and cap > 0; supply starts at 0.
* initCell k: k must be an initialized mint; the new cell has balance 0.
* mint k i a: cell i belongs to k, a > 0 and supply + a <= cap.
* burn k i a: cell i belongs to k, 0 < a <= its balance.
* transfer i j a: both cells belong to the same mint, 0 < a <= balance of i.

Main result `step_preserves`: from a ledger where each mint's supply equals
the sum of its cells' balances, every cell names an initialized mint and
supply stays within the cap, any accepted operation yields a ledger with the
same three properties.  A rejected operation returns `none` and changes
nothing.

Scope: signatures, account ownership, nonces, epochs, the 96-byte layout and
the sBPF code are not modeled here; the LiteSVM replay checks those.  This is
a model theorem, not a proof about the emitted lifecycle ELF.
-/
namespace Crust.LifecycleSupply

structure Cell where
  mint : Nat
  bal : Nat

def total (m : Nat) : List Cell → Nat
  | [] => 0
  | c :: cs => (if c.mint = m then c.bal else 0) + total m cs

def cellAt : List Cell → Nat → Option Cell
  | [], _ => none
  | c :: _, 0 => some c
  | _ :: cs, i+1 => cellAt cs i

def credit : List Cell → Nat → Nat → List Cell
  | [], _, _ => []
  | c :: cs, 0, a => { c with bal := c.bal + a } :: cs
  | c :: cs, i+1, a => c :: credit cs i a

def debit : List Cell → Nat → Nat → List Cell
  | [], _, _ => []
  | c :: cs, 0, a => { c with bal := c.bal - a } :: cs
  | c :: cs, i+1, a => c :: debit cs i a

theorem total_credit (m a : Nat) : ∀ (cs : List Cell) (i : Nat) (c : Cell),
    cellAt cs i = some c → total m (credit cs i a) = total m cs + (if c.mint = m then a else 0)
  | [], _, _, h => by simp [cellAt] at h
  | d :: cs, 0, c, h => by
      simp only [cellAt, Option.some.injEq] at h
      subst h
      simp only [credit, total]
      split <;> omega
  | d :: cs, i+1, c, h => by
      simp only [cellAt] at h
      simp only [credit, total, total_credit m a cs i c h]
      omega

theorem total_debit (m a : Nat) : ∀ (cs : List Cell) (i : Nat) (c : Cell),
    cellAt cs i = some c → a ≤ c.bal →
    total m (debit cs i a) + (if c.mint = m then a else 0) = total m cs
  | [], _, _, h, _ => by simp [cellAt] at h
  | d :: cs, 0, c, h, ha => by
      simp only [cellAt, Option.some.injEq] at h
      subst h
      simp only [debit, total]
      split <;> omega
  | d :: cs, i+1, c, h, ha => by
      simp only [cellAt] at h
      have := total_debit m a cs i c h ha
      simp only [debit, total]
      omega

theorem cellAt_debit_mint (a : Nat) : ∀ (cs : List Cell) (i j : Nat) (c : Cell),
    cellAt cs j = some c → ∃ c', cellAt (debit cs i a) j = some c' ∧ c'.mint = c.mint
  | [], _, _, _, h => by simp [cellAt] at h
  | d :: cs, 0, 0, c, h => by
      simp only [cellAt, Option.some.injEq] at h
      subst h
      exact ⟨_, rfl, rfl⟩
  | d :: cs, 0, j+1, c, h => by
      simp only [cellAt] at h
      exact ⟨c, by simp only [debit, cellAt]; exact h, rfl⟩
  | d :: cs, i+1, 0, c, h => by
      simp only [cellAt, Option.some.injEq] at h
      subst h
      exact ⟨_, rfl, rfl⟩
  | d :: cs, i+1, j+1, c, h => by
      simp only [cellAt] at h
      simpa only [debit, cellAt] using cellAt_debit_mint a cs i j c h

/-- Every cell in the list satisfies `p` on its mint. -/
def AllMints (p : Nat → Prop) : List Cell → Prop
  | [] => True
  | c :: cs => p c.mint ∧ AllMints p cs

theorem allMints_credit (p : Nat → Prop) (a : Nat) : ∀ (cs : List Cell) (i : Nat),
    AllMints p cs → AllMints p (credit cs i a)
  | [], _, h => by simp [credit, AllMints]
  | c :: cs, 0, h => by simpa [credit, AllMints] using h
  | c :: cs, i+1, h => by
      simp only [credit, AllMints] at h ⊢
      exact ⟨h.1, allMints_credit p a cs i h.2⟩

theorem allMints_debit (p : Nat → Prop) (a : Nat) : ∀ (cs : List Cell) (i : Nat),
    AllMints p cs → AllMints p (debit cs i a)
  | [], _, h => by simp [debit, AllMints]
  | c :: cs, 0, h => by simpa [debit, AllMints] using h
  | c :: cs, i+1, h => by
      simp only [debit, AllMints] at h ⊢
      exact ⟨h.1, allMints_debit p a cs i h.2⟩

theorem total_of_absent (m : Nat) : ∀ (cs : List Cell), AllMints (· ≠ m) cs → total m cs = 0
  | [], _ => rfl
  | c :: cs, h => by
      simp only [AllMints] at h
      simp [total, h.1, total_of_absent m cs h.2]

theorem allMints_mono (p q : Nat → Prop) (hpq : ∀ x, p x → q x) : ∀ (cs : List Cell),
    AllMints p cs → AllMints q cs
  | [], _ => trivial
  | _ :: cs, h => ⟨hpq _ h.1, allMints_mono p q hpq cs h.2⟩

structure Ledger where
  ready : Nat → Bool
  supply : Nat → Nat
  cap : Nat → Nat
  cells : List Cell

def Inv (L : Ledger) : Prop :=
  (∀ m, L.supply m = total m L.cells) ∧
  AllMints (fun m => L.ready m = true) L.cells ∧
  (∀ m, L.supply m ≤ L.cap m)

inductive Op where
  | initMint (k cap : Nat)
  | initCell (k : Nat)
  | mint (k i a : Nat)
  | burn (k i a : Nat)
  | transfer (i j a : Nat)

def set {α : Type} (f : Nat → α) (k : Nat) (v : α) : Nat → α :=
  fun m => if m = k then v else f m

def step (L : Ledger) : Op → Option Ledger
  | .initMint k c =>
      if L.ready k = false ∧ 0 < c then
        some { L with ready := set L.ready k true, supply := set L.supply k 0, cap := set L.cap k c }
      else none
  | .initCell k =>
      if L.ready k = true then some { L with cells := ⟨k, 0⟩ :: L.cells } else none
  | .mint k i a =>
      match cellAt L.cells i with
      | some c =>
          if c.mint = k ∧ 0 < a ∧ L.supply k + a ≤ L.cap k then
            some { L with supply := set L.supply k (L.supply k + a), cells := credit L.cells i a }
          else none
      | none => none
  | .burn k i a =>
      match cellAt L.cells i with
      | some c =>
          if c.mint = k ∧ 0 < a ∧ a ≤ c.bal then
            some { L with supply := set L.supply k (L.supply k - a), cells := debit L.cells i a }
          else none
      | none => none
  | .transfer i j a =>
      match cellAt L.cells i, cellAt L.cells j with
      | some s, some d =>
          if s.mint = d.mint ∧ 0 < a ∧ a ≤ s.bal then
            some { L with cells := credit (debit L.cells i a) j a }
          else none
      | _, _ => none

theorem step_preserves (L L' : Ledger) (op : Op) (hI : Inv L) (hs : step L op = some L') : Inv L' := by
  obtain ⟨hsum, hready, hcap⟩ := hI
  cases op with
  | initMint k c =>
      simp only [step] at hs
      split at hs
      case isFalse => contradiction
      case isTrue h =>
        simp only [Option.some.injEq] at hs
        subst hs
        have absent : total k L.cells = 0 :=
          total_of_absent k L.cells (allMints_mono _ _ (fun x hx hxk => by subst hxk; simp_all) L.cells hready)
        refine ⟨fun m => ?_, allMints_mono _ _ (fun x hx => ?_) L.cells hready, fun m => ?_⟩
        · simp only [set]; split
          · subst_vars; omega
          · exact hsum m
        · simp only [set]; split <;> simp_all
        · simp only [set]; split
          · omega
          · exact hcap m
  | initCell k =>
      simp only [step] at hs
      split at hs
      case isFalse => contradiction
      case isTrue h =>
        simp only [Option.some.injEq] at hs
        subst hs
        refine ⟨fun m => ?_, ⟨h, hready⟩, hcap⟩
        simp only [total, hsum m]
        split <;> omega
  | mint k i a =>
      simp only [step] at hs
      split at hs
      case h_2 => contradiction
      case h_1 c hc =>
        split at hs
        case isFalse => contradiction
        case isTrue h =>
          simp only [Option.some.injEq] at hs
          subst hs
          obtain ⟨hk, -, hle⟩ := h
          refine ⟨fun m => ?_, allMints_credit _ a _ i hready, fun m => ?_⟩
          · simp only [set, total_credit m a L.cells i c hc, hsum m]
            split <;> split <;> subst_vars <;> simp_all
          · simp only [set]; split
            · subst_vars; exact hle
            · exact hcap m
  | burn k i a =>
      simp only [step] at hs
      split at hs
      case h_2 => contradiction
      case h_1 c hc =>
        split at hs
        case isFalse => contradiction
        case isTrue h =>
          simp only [Option.some.injEq] at hs
          subst hs
          obtain ⟨hk, -, hle⟩ := h
          subst hk
          refine ⟨fun m => ?_, allMints_debit _ a _ i hready, fun m => ?_⟩
          · have hd := total_debit m a L.cells i c hc hle
            simp only [set]
            by_cases hm : m = c.mint
            · subst hm
              simp at hd
              simp only [ite_true]
              rw [hsum]; omega
            · have hm' : ¬ c.mint = m := fun e => hm e.symm
              simp [hm'] at hd
              simp only [hm, ite_false]
              rw [hsum]; omega
          · simp only [set]; split
            · subst_vars; have := hcap c.mint; omega
            · exact hcap m
  | transfer i j a =>
      simp only [step] at hs
      split at hs
      case h_2 => contradiction
      case h_1 s d hsi hdj =>
        split at hs
        case isFalse => contradiction
        case isTrue h =>
          simp only [Option.some.injEq] at hs
          subst hs
          obtain ⟨hmint, -, hle⟩ := h
          obtain ⟨d', hd', hdm⟩ := cellAt_debit_mint a L.cells i j d hdj
          refine ⟨fun m => ?_, allMints_credit _ a _ j (allMints_debit _ a _ i hready), hcap⟩
          have h1 := total_debit m a L.cells i s hsi hle
          have h2 := total_credit m a (debit L.cells i a) j d' hd'
          simp only [h2, hsum m, hdm, ← hmint]
          split <;> simp_all <;> omega

/-- A rejected operation leaves nothing to commit. -/
theorem reject_no_change (L : Ledger) (op : Op) (h : step L op = none) :
    ¬ ∃ L', step L op = some L' := by
  rintro ⟨L', h'⟩; rw [h] at h'; contradiction

/-- Supply never exceeds the cap in any reachable ledger. -/
theorem supply_within_cap (L : Ledger) (hI : Inv L) (m : Nat) : L.supply m ≤ L.cap m := hI.2.2 m

/-- The empty ledger satisfies the invariant, so it holds on every run. -/
theorem empty_inv : Inv ⟨fun _ => false, fun _ => 0, fun _ => 0, []⟩ :=
  ⟨fun _ => rfl, trivial, fun _ => Nat.le_refl 0⟩

def run (L : Ledger) : List Op → Option Ledger
  | [] => some L
  | op :: ops => match step L op with
    | some L' => run L' ops
    | none => run L ops

theorem run_preserves : ∀ (ops : List Op) (L L' : Ledger), Inv L → run L ops = some L' → Inv L'
  | [], L, L', hI, h => by simp only [run, Option.some.injEq] at h; subst h; exact hI
  | op :: ops, L, L', hI, h => by
      simp only [run] at h
      split at h
      case h_1 L₁ h₁ => exact run_preserves ops L₁ L' (step_preserves L L₁ op hI h₁) h
      case h_2 => exact run_preserves ops L L' hI h

end Crust.LifecycleSupply

#print axioms Crust.LifecycleSupply.step_preserves
#print axioms Crust.LifecycleSupply.run_preserves
