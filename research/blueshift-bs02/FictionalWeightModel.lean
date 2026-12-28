/-
  BS-02 (#950): Independent Fictional Weight-Model & Threshold Proof Evidence

  Inspired by:
  - Crust M0 educational fixture (`Solizardking/Crust` PR #948, `research/epoch-weights/epoch_weights.crust`)
  - Public Blueshift Epoch Stakes README (commit `a14dd59be23ca8c1610836f0a4c4910ffab7b1e6`)

  Scope & Boundaries:
  - Purely mathematical, fictional, offline educational model in Lean 4.36.0 (Init only, no external dependencies).
  - Models M0 `WeightSummary`, extended canonical weighted lists, exact integer threshold predicates
    (`>= 60%`, `> 2/3`, `>= 80%`), first-crossing index existence/minimality/ordering, quorum intersection,
    and refinement of the native `fictional_weight_thresholds.crust` state machine.
  - NOT a Solana consensus implementation, NOT an on-chain program proof, NOT a live protocol assurance.
  - Zero `sorry`, zero custom `axiom`, zero `native_decide`.
-/

namespace BS02.FictionalWeightModel

-- ============================================================================
-- Part 1: Exact Mathematical Model of Crust M0 (`epoch_weights.crust`)
-- ============================================================================

def U64_MAX : Nat := 18446744073709551615

structure M0State where
  limit   : Nat
  counted : Nat
  entries : Nat
  deriving DecidableEq, Repr

def M0State.inv (s : M0State) : Prop :=
  s.counted ≤ s.limit ∧ s.entries ≤ s.counted

def m0Open (limit : Nat) : M0State :=
  { limit := limit, counted := 0, entries := 0 }

def m0Record (s : M0State) (weight : Nat) : Option M0State :=
  if weight > 0 ∧ weight ≤ s.limit - s.counted then
    some { limit := s.limit, counted := s.counted + weight, entries := s.entries + 1 }
  else
    none

def m0Run (s : M0State) (weights : List Nat) : Option M0State :=
  weights.foldlM m0Record s

theorem m0Open_inv (limit : Nat) : (m0Open limit).inv := by
  unfold M0State.inv m0Open
  exact ⟨Nat.zero_le limit, Nat.le_refl 0⟩

theorem m0Record_refuses_zero (s : M0State) : m0Record s 0 = none := by
  simp [m0Record]

theorem m0Record_refuses_over_limit (s : M0State) (weight : Nat)
    (h : weight > s.limit - s.counted) : m0Record s weight = none := by
  unfold m0Record
  have hnot : ¬ (weight > 0 ∧ weight ≤ s.limit - s.counted) := by
    intro ⟨_, hle⟩
    omega
  simp [hnot]

theorem m0Record_sound (s s' : M0State) (weight : Nat)
    (hinv : s.inv) (hstep : m0Record s weight = some s') :
    s'.inv ∧
    s'.limit = s.limit ∧
    s'.counted = s.counted + weight ∧
    s'.entries = s.entries + 1 ∧
    weight > 0 := by
  unfold m0Record at hstep
  split at hstep
  · rename_i hcond
    injection hstep with hs
    subst hs
    rcases hinv with ⟨hcl, hec⟩
    rcases hcond with ⟨hwpos, hwle⟩
    refine ⟨⟨?_, ?_⟩, rfl, rfl, rfl, hwpos⟩
    · simp only []; omega
    · simp only []; omega
  · cases hstep

private theorem m0Run_aux (weights : List Nat) :
    ∀ (s s' : M0State), s.inv → m0Run s weights = some s' →
      s'.inv ∧
      s'.limit = s.limit ∧
      s'.counted = s.counted + weights.sum ∧
      s'.entries = s.entries + weights.length ∧
      (∀ w ∈ weights, w > 0) := by
  induction weights with
  | nil =>
    intro s s' hinv hrun
    simp [m0Run] at hrun
    subst hrun
    exact ⟨hinv, rfl, by simp, by simp, by intro w hw; cases hw⟩
  | cons w ws ih =>
    intro s s' hinv hrun
    simp [m0Run] at hrun
    cases h1 : m0Record s w with
    | none =>
      simp [h1] at hrun
    | some s1 =>
      simp [h1] at hrun
      have ⟨hinv1, hlim1, hcnt1, hent1, hwpos⟩ := m0Record_sound s s1 w hinv h1
      have ⟨hinv', hlim', hcnt', hent', hall⟩ := ih s1 s' hinv1 hrun
      refine ⟨hinv', ?_, ?_, ?_, ?_⟩
      · omega
      · simp [List.sum_cons]; omega
      · simp [List.length_cons]; omega
      · intro x hx
        simp at hx
        rcases hx with rfl | hx'
        · exact hwpos
        · exact hall x hx'

theorem m0Run_sound (limit : Nat) (weights : List Nat) (s' : M0State)
    (hrun : m0Run (m0Open limit) weights = some s') :
    s'.inv ∧
    s'.limit = limit ∧
    s'.counted = weights.sum ∧
    s'.entries = weights.length ∧
    weights.length ≤ weights.sum ∧
    weights.sum ≤ limit ∧
    (∀ w ∈ weights, w > 0) := by
  have h := m0Run_aux weights (m0Open limit) s' (m0Open_inv limit) hrun
  rcases h with ⟨hinv, hlim, hcnt, hent, hall⟩
  simp [m0Open] at hlim hcnt hent
  rcases hinv with ⟨hcl, hec⟩
  refine ⟨⟨hcl, hec⟩, hlim, hcnt, hent, by omega, by omega, hall⟩

theorem m0Run_u64_no_overflow (limit : Nat) (weights : List Nat) (s' : M0State)
    (hlim : limit ≤ U64_MAX)
    (hrun : m0Run (m0Open limit) weights = some s') :
    s'.counted ≤ U64_MAX ∧ s'.entries ≤ U64_MAX := by
  have ⟨⟨hcl, hec⟩, hlim_eq, _, _, _, _, _⟩ := m0Run_sound limit weights s' hrun
  omega

-- ============================================================================
-- Part 2: Fictional Weighted Entry Lists & Canonical Ordering Uniqueness
-- ============================================================================

structure WeightEntry where
  id     : Nat
  weight : Nat
  deriving DecidableEq, Repr

/-- Canonical strict order: weight descending, then id ascending. -/
def entryLt (a b : WeightEntry) : Prop :=
  a.weight > b.weight ∨ (a.weight = b.weight ∧ a.id < b.id)

theorem entryLt_irrefl (a : WeightEntry) : ¬ entryLt a a := by
  unfold entryLt
  omega

theorem entryLt_trans {a b c : WeightEntry}
    (hab : entryLt a b) (hbc : entryLt b c) : entryLt a c := by
  unfold entryLt at *
  omega

theorem entryLt_asymm {a b : WeightEntry} (hab : entryLt a b) : ¬ entryLt b a := by
  unfold entryLt at *
  omega

theorem entryLt_trichotomy (a b : WeightEntry) :
    entryLt a b ∨ a = b ∨ entryLt b a := by
  rcases a with ⟨ia, wa⟩
  rcases b with ⟨ib, wb⟩
  unfold entryLt
  simp
  by_cases hw : wa = wb
  · subst hw
    by_cases hi : ia = ib
    · subst hi; exact Or.inr (Or.inl ⟨rfl, rfl⟩)
    · have : ia < ib ∨ ib < ia := by omega
      rcases this with h1 | h2
      · exact Or.inl (Or.inr ⟨rfl, h1⟩)
      · exact Or.inr (Or.inr (Or.inr ⟨rfl, h2⟩))
  · have : wa > wb ∨ wb > wa := by omega
    rcases this with h1 | h2
    · exact Or.inl (Or.inl h1)
    · exact Or.inr (Or.inr (Or.inl h2))

theorem entryLt_ne_id {a b : WeightEntry} (h : entryLt a b) :
    a.weight > b.weight ∨ a.id ≠ b.id := by
  unfold entryLt at h
  rcases h with hw | ⟨_, hi⟩
  · exact Or.inl hw
  · exact Or.inr (by omega)

/-- A canonical fictional weight list: strictly ordered by `entryLt` and all weights positive. -/
def CanonicalList (xs : List WeightEntry) : Prop :=
  xs.Pairwise entryLt ∧ ∀ e ∈ xs, e.weight > 0

/-- A canonical list has strictly distinct entries (`Nodup`). -/
theorem canonical_nodup (xs : List WeightEntry) (h : CanonicalList xs) : xs.Nodup := by
  induction xs with
  | nil => exact List.Pairwise.nil
  | cons a rest ih =>
    rcases h with ⟨hpw, hpos⟩
    cases hpw with
    | cons hhead htail =>
      apply List.Pairwise.cons
      · intro b hb hab
        subst hab
        exact entryLt_irrefl a (hhead a hb)
      · exact ih ⟨htail, fun e he => hpos e (List.mem_cons_of_mem a he)⟩

/-- Canonical uniqueness: two strictly ordered lists with the same membership are identical. -/
theorem canonical_unique (xs ys : List WeightEntry)
    (hx : xs.Pairwise entryLt) (hy : ys.Pairwise entryLt)
    (heq : ∀ e, e ∈ xs ↔ e ∈ ys) : xs = ys := by
  induction xs generalizing ys with
  | nil =>
    cases ys with
    | nil => rfl
    | cons b bs =>
      have hb : b ∈ ([] : List WeightEntry) := (heq b).2 (by simp)
      cases hb
  | cons a as ih =>
    cases ys with
    | nil =>
      have ha : a ∈ ([] : List WeightEntry) := (heq a).1 (by simp)
      cases ha
    | cons b bs =>
      cases hx with
      | cons ha_as has =>
        cases hy with
        | cons hb_bs hbs =>
          have hab : a = b := by
            have ha_in_y : a ∈ b :: bs := (heq a).1 (by simp)
            have hb_in_x : b ∈ a :: as := (heq b).2 (by simp)
            simp at ha_in_y hb_in_x
            rcases ha_in_y with rfl | ha_bs
            · rfl
            · rcases hb_in_x with hba | hb_as
              · exact hba.symm
              · exfalso
                have h1 : entryLt a b := ha_as b hb_as
                have h2 : entryLt b a := hb_bs a ha_bs
                exact entryLt_asymm h1 h2
          subst hab
          have hrest : ∀ e, e ∈ as ↔ e ∈ bs := by
            intro e
            constructor
            · intro he
              have hne : e ≠ a := fun h => entryLt_irrefl a (h ▸ ha_as e he)
              have hmem : e ∈ a :: bs := (heq e).1 (List.mem_cons_of_mem a he)
              simp [hne] at hmem
              exact hmem
            · intro he
              have hne : e ≠ a := fun h => entryLt_irrefl a (h ▸ hb_bs e he)
              have hmem : e ∈ a :: as := (heq e).2 (List.mem_cons_of_mem a he)
              simp [hne] at hmem
              exact hmem
          exact congrArg (List.cons a) (ih bs has hbs hrest)

/-- Corollary: two canonical lists with identical elements are identical. -/
theorem canonicalList_unique (xs ys : List WeightEntry)
    (hx : CanonicalList xs) (hy : CanonicalList ys)
    (heq : ∀ e, e ∈ xs ↔ e ∈ ys) : xs = ys :=
  canonical_unique xs ys hx.1 hy.1 heq

/-- If all IDs in a list are unique (`id` maps injectively), `Nodup` of IDs holds.
    (Note: descending weight alone allows equal IDs at different weights unless uniqueness
    of IDs is explicitly enforced — recorded as an explicit scope boundary in BS-02!) -/
def UniqueIds (xs : List WeightEntry) : Prop :=
  (xs.map WeightEntry.id).Nodup

theorem uniqueIds_implies_nodup_entries (xs : List WeightEntry) (h : UniqueIds xs) :
    xs.Nodup := by
  induction xs with
  | nil => exact List.Pairwise.nil
  | cons a as ih =>
    unfold UniqueIds at h
    simp only [List.map_cons] at h
    cases h with
    | cons hhead htail =>
      apply List.Pairwise.cons
      · intro b hb hab
        subst hab
        exact hhead a.id (List.mem_map_of_mem hb) rfl
      · exact ih htail

-- ============================================================================
-- Part 3: Totals, Prefix Sums, and Exact Integer Threshold Definitions
-- ============================================================================

def totalWeight (xs : List WeightEntry) : Nat :=
  (xs.map WeightEntry.weight).sum

/-- Cumulative weight of entries `0 .. k` (inclusive, 0-based index `k`). -/
def prefixWeight (xs : List WeightEntry) (k : Nat) : Nat :=
  ((xs.take (k + 1)).map WeightEntry.weight).sum

/-- Exact integer threshold predicates (avoiding floating-point or floor-division ambiguity):
    - `meetsSlow`          : cum >= 60% of total   <=>  5 * cum >= 3 * total
    - `meetsSupermajority` : cum >  2/3 of total   <=>  3 * cum >  2 * total
    - `meetsFast`          : cum >= 80% of total   <=>  5 * cum >= 4 * total
-/
def meetsSlow (cum total : Nat) : Prop := 5 * cum ≥ 3 * total
def meetsSupermajority (cum total : Nat) : Prop := 3 * cum > 2 * total
def meetsFast (cum total : Nat) : Prop := 5 * cum ≥ 4 * total

def meetsSlowB (cum total : Nat) : Bool := decide (5 * cum ≥ 3 * total)
def meetsSupermajorityB (cum total : Nat) : Bool := decide (3 * cum > 2 * total)
def meetsFastB (cum total : Nat) : Bool := decide (5 * cum ≥ 4 * total)

-- Threshold hierarchy & monotonicity theorems
theorem fast_implies_supermajority {cum total : Nat}
    (ht : total > 0) (hf : meetsFast cum total) :
    meetsSupermajority cum total := by
  unfold meetsFast meetsSupermajority at *
  omega

theorem supermajority_implies_slow {cum total : Nat}
    (hs : meetsSupermajority cum total) :
    meetsSlow cum total := by
  unfold meetsSupermajority meetsSlow at *
  omega

theorem fast_implies_slow {cum total : Nat}
    (hf : meetsFast cum total) :
    meetsSlow cum total := by
  unfold meetsFast meetsSlow at *
  omega

theorem meetsSlow_mono {c1 c2 total : Nat} (hle : c1 ≤ c2)
    (h : meetsSlow c1 total) : meetsSlow c2 total := by
  unfold meetsSlow at *; omega

theorem meetsSupermajority_mono {c1 c2 total : Nat} (hle : c1 ≤ c2)
    (h : meetsSupermajority c1 total) : meetsSupermajority c2 total := by
  unfold meetsSupermajority at *; omega

theorem meetsFast_mono {c1 c2 total : Nat} (hle : c1 ≤ c2)
    (h : meetsFast c1 total) : meetsFast c2 total := by
  unfold meetsFast at *; omega

theorem total_meets_all {total : Nat} (ht : total > 0) :
    meetsSlow total total ∧ meetsSupermajority total total ∧ meetsFast total total := by
  unfold meetsSlow meetsSupermajority meetsFast
  omega

-- Prefix sum lemmas
theorem totalWeight_pos_of_nonempty {xs : List WeightEntry}
    (hne : xs ≠ []) (hpos : ∀ e ∈ xs, e.weight > 0) :
    totalWeight xs > 0 := by
  cases xs with
  | nil => exact absurd rfl hne
  | cons a as =>
    have ha : a.weight > 0 := hpos a (by simp)
    simp [totalWeight]
    omega

theorem prefixWeight_le_total (xs : List WeightEntry) (k : Nat) :
    prefixWeight xs k ≤ totalWeight xs := by
  unfold prefixWeight totalWeight
  have hsplit : xs = xs.take (k + 1) ++ xs.drop (k + 1) := (List.take_append_drop (k + 1) xs).symm
  have hsum : (xs.map WeightEntry.weight).sum =
      ((xs.take (k + 1)).map WeightEntry.weight).sum + ((xs.drop (k + 1)).map WeightEntry.weight).sum := by
    calc (xs.map WeightEntry.weight).sum
        = ((xs.take (k + 1) ++ xs.drop (k + 1)).map WeightEntry.weight).sum := by rw [← hsplit]
      _ = ((xs.take (k + 1)).map WeightEntry.weight ++ (xs.drop (k + 1)).map WeightEntry.weight).sum := by
          rw [List.map_append]
      _ = ((xs.take (k + 1)).map WeightEntry.weight).sum + ((xs.drop (k + 1)).map WeightEntry.weight).sum := by
          rw [List.sum_append]
  omega

theorem prefixWeight_last_eq_total {xs : List WeightEntry} (hne : xs ≠ []) :
    prefixWeight xs (xs.length - 1) = totalWeight xs := by
  unfold prefixWeight totalWeight
  have hlen : xs.length - 1 + 1 = xs.length := by
    cases xs with
    | nil => exact absurd rfl hne
    | cons _ _ => simp
  rw [hlen, List.take_length]

theorem prefixWeight_mono (xs : List WeightEntry) {i j : Nat} (hij : i ≤ j) :
    prefixWeight xs i ≤ prefixWeight xs j := by
  unfold prefixWeight
  induction xs generalizing i j with
  | nil => simp
  | cons a as ih =>
    cases i with
    | zero =>
      cases j with
      | zero => simp
      | succ j' => simp [List.take_succ_cons]
    | succ i' =>
      cases j with
      | zero => omega
      | succ j' =>
        simp only [List.take_succ_cons, List.map_cons, List.sum_cons]
        have := ih (by omega : i' ≤ j')
        omega

theorem prefixWeight_strict_mono (xs : List WeightEntry)
    (hpos : ∀ e ∈ xs, e.weight > 0)
    {i j : Nat} (hij : i < j) (hj : j < xs.length) :
    prefixWeight xs i < prefixWeight xs j := by
  unfold prefixWeight
  induction xs generalizing i j with
  | nil => simp at hj
  | cons a as ih =>
    cases i with
    | zero =>
      cases j with
      | zero => omega
      | succ j' =>
        cases as with
        | nil => simp at hj
        | cons b bs =>
          have hb : b.weight > 0 := hpos b (by simp)
          simp only [List.take_succ_cons, List.take_zero, List.map_cons, List.map_nil, List.sum_cons, List.sum_nil]
          omega
    | succ i' =>
      cases j with
      | zero => omega
      | succ j' =>
        simp only [List.take_succ_cons, List.map_cons, List.sum_cons]
        have hpos' : ∀ e ∈ as, e.weight > 0 := fun e he => hpos e (List.mem_cons_of_mem a he)
        have hj' : j' < as.length := by simp at hj; omega
        have := ih hpos' (by omega : i' < j') hj'
        omega

-- ============================================================================
-- Part 4: First-Crossing Threshold Indices (Existence, Minimality, Ordering)
-- ============================================================================

/-- Scan `xs` from index `idx` with running prefix sum `acc` to find the first 0-based index
    where `pred (acc + e.weight)` becomes `true`. -/
def findCrossingAux (pred : Nat → Bool) : List WeightEntry → Nat → Nat → Option Nat
  | [], _, _ => none
  | e :: rest, idx, acc =>
    let acc' := acc + e.weight
    if pred acc' then some idx
    else findCrossingAux pred rest (idx + 1) acc'

def findCrossing (pred : Nat → Bool) (xs : List WeightEntry) : Option Nat :=
  findCrossingAux pred xs 0 0

def slowIndex (xs : List WeightEntry) : Option Nat :=
  findCrossing (fun c => meetsSlowB c (totalWeight xs)) xs

def supermajorityIndex (xs : List WeightEntry) : Option Nat :=
  findCrossing (fun c => meetsSupermajorityB c (totalWeight xs)) xs

def fastIndex (xs : List WeightEntry) : Option Nat :=
  findCrossing (fun c => meetsFastB c (totalWeight xs)) xs

private theorem findCrossingAux_spec (pred : Nat → Bool) (xs : List WeightEntry) :
    ∀ (idx acc i : Nat),
      findCrossingAux pred xs idx acc = some i →
      idx ≤ i ∧ i < idx + xs.length ∧
      pred (acc + prefixWeight xs (i - idx)) = true ∧
      (∀ j, j < i - idx → pred (acc + prefixWeight xs j) = false) := by
  induction xs with
  | nil =>
    intro idx acc i h
    simp [findCrossingAux] at h
  | cons e rest ih =>
    intro idx acc i h
    simp only [findCrossingAux] at h
    split at h
    · rename_i htrue
      injection h with hi
      subst hi
      refine ⟨Nat.le_refl _, by simp, ?_, ?_⟩
      · simp [prefixWeight, htrue]
      · intro j hj; omega
    · rename_i hfalse
      have hff : pred (acc + e.weight) = false := Bool.eq_false_iff.mpr hfalse
      have ⟨hle, hlt, hat, hmin⟩ := ih (idx + 1) (acc + e.weight) i h
      refine ⟨by omega, by simp; omega, ?_, ?_⟩
      · have hsub : i - idx = (i - (idx + 1)) + 1 := by omega
        rw [hsub]
        simp only [prefixWeight, List.take_succ_cons, List.map_cons, List.sum_cons]
        rw [← Nat.add_assoc]
        exact hat
      · intro j hj
        cases j with
        | zero =>
          simp only [prefixWeight, List.take_succ_cons, List.take_zero, List.map_cons, List.map_nil, List.sum_cons, List.sum_nil, Nat.add_zero]
          exact hff
        | succ j' =>
          simp only [prefixWeight, List.take_succ_cons, List.map_cons, List.sum_cons]
          rw [← Nat.add_assoc]
          exact hmin j' (by omega)

private theorem findCrossingAux_exists (pred : Nat → Bool) (xs : List WeightEntry) :
    ∀ (idx acc : Nat),
      xs ≠ [] →
      pred (acc + totalWeight xs) = true →
      ∃ i, findCrossingAux pred xs idx acc = some i := by
  induction xs with
  | nil =>
    intro _ _ hne _
    exact absurd rfl hne
  | cons e rest ih =>
    intro idx acc _ htot
    simp only [findCrossingAux]
    by_cases h1 : pred (acc + e.weight) = true
    · exact ⟨idx, by simp [h1]⟩
    · simp only [h1]
      cases rest with
      | nil =>
        simp [totalWeight] at htot
        exact absurd htot h1
      | cons e2 rest2 =>
        have htot' : pred (acc + e.weight + totalWeight (e2 :: rest2)) = true := by
          simp only [totalWeight, List.map_cons, List.sum_cons] at htot ⊢
          rw [Nat.add_assoc]
          exact htot
        exact ih (idx + 1) (acc + e.weight) (by simp) htot'

theorem findCrossing_exists_and_minimal (pred : Nat → Bool) (xs : List WeightEntry)
    (hne : xs ≠ []) (htot : pred (totalWeight xs) = true) :
    ∃ i, findCrossing pred xs = some i ∧
         i < xs.length ∧
         pred (prefixWeight xs i) = true ∧
         (∀ j, j < i → pred (prefixWeight xs j) = false) := by
  have htot0 : pred (0 + totalWeight xs) = true := by simpa using htot
  obtain ⟨i, hi⟩ := findCrossingAux_exists pred xs 0 0 hne htot0
  have ⟨_, hlt, hat, hmin⟩ := findCrossingAux_spec pred xs 0 0 i hi
  simp at hlt hat hmin
  exact ⟨i, hi, hlt, hat, hmin⟩

theorem findCrossing_le_of_imp {p q : Nat → Bool} {xs : List WeightEntry} {i j : Nat}
    (himp : ∀ c, q c = true → p c = true)
    (hp : findCrossing p xs = some i)
    (hq : findCrossing q xs = some j) :
    i ≤ j := by
  have ⟨_, _, _, hmin_p⟩ := findCrossingAux_spec p xs 0 0 i hp
  have ⟨_, _, hat_q, _⟩ := findCrossingAux_spec q xs 0 0 j hq
  simp at hmin_p hat_q
  by_cases h : i ≤ j
  · exact h
  · have hlt : j < i := by omega
    have hpf : p (prefixWeight xs j) = false := hmin_p j hlt
    have hpt : p (prefixWeight xs j) = true := himp _ hat_q
    rw [hpf] at hpt
    cases hpt

/-- Master threshold theorem: for every nonempty positive-weight fictional list `xs`,
    all three first-crossing indices (`slow >= 60%`, `supermajority > 2/3`, `fast >= 80%`)
    exist, are minimal, and satisfy `iSlow <= iSup <= iFast < xs.length`. -/
theorem threshold_indices_ordered (xs : List WeightEntry)
    (hne : xs ≠ []) (hpos : ∀ e ∈ xs, e.weight > 0) :
    ∃ iSlow iSup iFast,
      slowIndex xs = some iSlow ∧
      supermajorityIndex xs = some iSup ∧
      fastIndex xs = some iFast ∧
      iSlow ≤ iSup ∧ iSup ≤ iFast ∧ iFast < xs.length ∧
      meetsSlow (prefixWeight xs iSlow) (totalWeight xs) ∧
      meetsSupermajority (prefixWeight xs iSup) (totalWeight xs) ∧
      meetsFast (prefixWeight xs iFast) (totalWeight xs) := by
  have htot : totalWeight xs > 0 := totalWeight_pos_of_nonempty hne hpos
  have ⟨hSlowT, hSupT, hFastT⟩ := total_meets_all htot
  obtain ⟨iSlow, hSlowEq, _, hSlowAt, _⟩ :=
    findCrossing_exists_and_minimal (fun c => meetsSlowB c (totalWeight xs)) xs hne
      (by simp [meetsSlowB]; exact hSlowT)
  obtain ⟨iSup, hSupEq, _, hSupAt, _⟩ :=
    findCrossing_exists_and_minimal (fun c => meetsSupermajorityB c (totalWeight xs)) xs hne
      (by simp [meetsSupermajorityB]; exact hSupT)
  obtain ⟨iFast, hFastEq, hFastLt, hFastAt, _⟩ :=
    findCrossing_exists_and_minimal (fun c => meetsFastB c (totalWeight xs)) xs hne
      (by simp [meetsFastB]; exact hFastT)
  have h1 : iSlow ≤ iSup :=
    findCrossing_le_of_imp (fun c hc => by
      simp [meetsSupermajorityB] at hc
      simp [meetsSlowB]
      exact supermajority_implies_slow hc) hSlowEq hSupEq
  have h2 : iSup ≤ iFast :=
    findCrossing_le_of_imp (fun c hc => by
      simp [meetsFastB] at hc
      simp [meetsSupermajorityB]
      exact fast_implies_supermajority htot hc) hSupEq hFastEq
  refine ⟨iSlow, iSup, iFast, hSlowEq, hSupEq, hFastEq, h1, h2, hFastLt, ?_, ?_, ?_⟩
  · simp [meetsSlowB] at hSlowAt; exact hSlowAt
  · simp [meetsSupermajorityB] at hSupAt; exact hSupAt
  · simp [meetsFastB] at hFastAt; exact hFastAt

-- ============================================================================
-- Part 5: Supermajority Quorum Intersection Theorem (> 2/3 & > 2/3 => > 1/3)
-- ============================================================================

def subsetWeight (p : WeightEntry → Bool) (xs : List WeightEntry) : Nat :=
  ((xs.filter p).map WeightEntry.weight).sum

theorem subsetWeight_inclusion_exclusion (p q : WeightEntry → Bool) (xs : List WeightEntry) :
    subsetWeight p xs + subsetWeight q xs ≤
      totalWeight xs + subsetWeight (fun e => p e && q e) xs := by
  induction xs with
  | nil => simp [subsetWeight, totalWeight]
  | cons a as ih =>
    unfold subsetWeight totalWeight at ih ⊢
    simp only [List.filter_cons, List.map_cons, List.sum_cons]
    cases hp : p a <;> cases hq : q a <;> simp at * <;> omega

theorem exists_of_subsetWeight_pos (p : WeightEntry → Bool) (xs : List WeightEntry)
    (h : subsetWeight p xs > 0) :
    ∃ e ∈ xs, p e = true ∧ e.weight > 0 := by
  induction xs with
  | nil => simp [subsetWeight] at h
  | cons a as ih =>
    simp only [subsetWeight, List.filter_cons] at h
    cases hp : p a
    · simp [hp] at h
      obtain ⟨e, he, hpe, hw⟩ := ih h
      exact ⟨e, List.mem_cons_of_mem a he, hpe, hw⟩
    · simp [hp] at h
      by_cases ha : a.weight > 0
      · exact ⟨a, by simp, hp, ha⟩
      · have hrest : subsetWeight p as > 0 := by
          unfold subsetWeight
          omega
        obtain ⟨e, he, hpe, hw⟩ := ih hrest
        exact ⟨e, List.mem_cons_of_mem a he, hpe, hw⟩

/-- Any two fictional supermajority subsets (`> 2/3` of total weight) overlap by strictly
    more than `1/3` of total weight, and therefore share at least one positive-weight entry. -/
theorem supermajority_quorum_intersection (p q : WeightEntry → Bool) (xs : List WeightEntry)
    (hp : meetsSupermajority (subsetWeight p xs) (totalWeight xs))
    (hq : meetsSupermajority (subsetWeight q xs) (totalWeight xs)) :
    3 * subsetWeight (fun e => p e && q e) xs > totalWeight xs ∧
    ∃ e ∈ xs, p e = true ∧ q e = true ∧ e.weight > 0 := by
  have hie := subsetWeight_inclusion_exclusion p q xs
  unfold meetsSupermajority at hp hq
  have hoverlap : 3 * subsetWeight (fun e => p e && q e) xs > totalWeight xs := by omega
  have hpos : subsetWeight (fun e => p e && q e) xs > 0 := by omega
  obtain ⟨e, he, hpq, hw⟩ := exists_of_subsetWeight_pos (fun e => p e && q e) xs hpos
  have hpair : p e = true ∧ q e = true := by
    cases h1 : p e <;> cases h2 : q e <;> simp [h1, h2] at hpq
    exact ⟨rfl, rfl⟩
  exact ⟨hoverlap, e, he, hpair.1, hpair.2, hw⟩

-- ============================================================================
-- Part 6: Refinement of Native `fictional_weight_thresholds.crust`
-- ============================================================================

def LIMIT_CAP : Nat := 1000000000000000

structure ThresholdState where
  limit           : Nat
  counted         : Nat
  entries         : Nat
  lastWeight      : Nat
  slowReached     : Bool
  supermajReached : Bool
  fastReached     : Bool
  slowIdx         : Nat
  supermajIdx     : Nat
  fastIdx         : Nat
  deriving DecidableEq, Repr

def ThresholdState.inv (s : ThresholdState) : Prop :=
  s.limit > 0 ∧
  s.limit ≤ LIMIT_CAP ∧
  s.counted ≤ s.limit ∧
  s.entries ≤ s.counted ∧
  (s.fastReached = true → s.supermajReached = true) ∧
  (s.supermajReached = true → s.slowReached = true) ∧
  (s.slowReached = true → meetsSlow s.counted s.limit ∧ s.slowIdx < s.entries) ∧
  (s.supermajReached = true → meetsSupermajority s.counted s.limit ∧ s.supermajIdx < s.entries ∧ s.slowIdx ≤ s.supermajIdx) ∧
  (s.fastReached = true → meetsFast s.counted s.limit ∧ s.fastIdx < s.entries ∧ s.supermajIdx ≤ s.fastIdx)

def thresholdOpen (limit : Nat) : Option ThresholdState :=
  if limit > 0 ∧ limit ≤ LIMIT_CAP then
    some {
      limit := limit, counted := 0, entries := 0, lastWeight := 0,
      slowReached := false, supermajReached := false, fastReached := false,
      slowIdx := 0, supermajIdx := 0, fastIdx := 0
    }
  else none

def thresholdRecord (s : ThresholdState) (weight : Nat) : Option ThresholdState :=
  if weight > 0 ∧ weight ≤ s.limit - s.counted ∧ (s.entries = 0 ∨ weight ≤ s.lastWeight) then
    let idx := s.entries
    let nc := s.counted + weight
    let slowNow := s.slowReached || meetsSlowB nc s.limit
    let slowI := if !s.slowReached && meetsSlowB nc s.limit then idx else s.slowIdx
    let supNow := s.supermajReached || meetsSupermajorityB nc s.limit
    let supI := if !s.supermajReached && meetsSupermajorityB nc s.limit then idx else s.supermajIdx
    let fastNow := s.fastReached || meetsFastB nc s.limit
    let fastI := if !s.fastReached && meetsFastB nc s.limit then idx else s.fastIdx
    some {
      limit := s.limit, counted := nc, entries := idx + 1, lastWeight := weight,
      slowReached := slowNow, supermajReached := supNow, fastReached := fastNow,
      slowIdx := slowI, supermajIdx := supI, fastIdx := fastI
    }
  else none

theorem thresholdOpen_inv (limit : Nat) (s : ThresholdState)
    (h : thresholdOpen limit = some s) : s.inv := by
  unfold thresholdOpen at h
  split at h
  · rename_i hc
    injection h with hs; subst hs
    refine ⟨hc.1, hc.2, Nat.zero_le _, Nat.le_refl 0, by simp, by simp, by simp, by simp, by simp⟩
  · cases h

theorem thresholdRecord_inv (s s' : ThresholdState) (weight : Nat)
    (hinv : s.inv) (hstep : thresholdRecord s weight = some s') :
    s'.inv ∧ s'.limit = s.limit ∧ s'.counted = s.counted + weight ∧ s'.entries = s.entries + 1 := by
  unfold thresholdRecord at hstep
  split at hstep
  · rename_i hc
    injection hstep with hs; subst hs
    rcases hinv with ⟨hlim0, hlimCap, hcl, hec, hfs, hss, hSlow, hSup, hFast⟩
    rcases hc with ⟨hwpos, hwle, _⟩
    have hmono_c : s.counted ≤ s.counted + weight := by omega
    refine ⟨⟨hlim0, hlimCap, ?_, ?_, ?_, ?_, ?_, ?_, ?_⟩, rfl, rfl, rfl⟩
    · simp only []; omega
    · simp only []; omega
    · intro hf
      simp only [Bool.or_eq_true, meetsFastB, meetsSupermajorityB, decide_eq_true_eq] at hf ⊢
      rcases hf with h1 | h2
      · exact Or.inl (hfs h1)
      · exact Or.inr (fast_implies_supermajority hlim0 h2)
    · intro hsup
      simp only [Bool.or_eq_true, meetsSupermajorityB, meetsSlowB, decide_eq_true_eq] at hsup ⊢
      rcases hsup with h1 | h2
      · exact Or.inl (hss h1)
      · exact Or.inr (supermajority_implies_slow h2)
    · intro hsl
      simp only [Bool.or_eq_true, meetsSlowB, decide_eq_true_eq] at hsl
      cases hsOld : s.slowReached
      · simp [hsOld] at hsl ⊢
        have htr : meetsSlowB (s.counted + weight) s.limit = true := by
          simp [meetsSlowB]; exact hsl
        simp [htr]
        exact hsl
      · simp
        have ⟨hm, hi⟩ := hSlow hsOld
        exact ⟨meetsSlow_mono hmono_c hm, by omega⟩
    · intro hsup
      simp only [Bool.or_eq_true, meetsSupermajorityB, decide_eq_true_eq] at hsup
      cases hsupOld : s.supermajReached
      · simp [hsupOld] at hsup ⊢
        have htr : meetsSupermajorityB (s.counted + weight) s.limit = true := by
          simp [meetsSupermajorityB]; exact hsup
        have hSlowTr : meetsSlowB (s.counted + weight) s.limit = true := by
          simp [meetsSlowB]; exact supermajority_implies_slow hsup
        cases hsOld : s.slowReached
        · simp [htr, hSlowTr]; exact hsup
        · simp [htr]
          have ⟨_, hi⟩ := hSlow hsOld
          exact ⟨hsup, by omega⟩
      · simp
        have hsOld : s.slowReached = true := hss hsupOld
        simp [hsOld]
        have ⟨hm, hi, hle⟩ := hSup hsupOld
        exact ⟨meetsSupermajority_mono hmono_c hm, by omega, hle⟩
    · intro hf
      simp only [Bool.or_eq_true, meetsFastB, decide_eq_true_eq] at hf
      cases hfOld : s.fastReached
      · simp [hfOld] at hf ⊢
        have htr : meetsFastB (s.counted + weight) s.limit = true := by
          simp [meetsFastB]; exact hf
        have hSupTr : meetsSupermajorityB (s.counted + weight) s.limit = true := by
          simp [meetsSupermajorityB]; exact fast_implies_supermajority hlim0 hf
        cases hsupOld : s.supermajReached
        · simp [htr, hSupTr]; exact hf
        · simp [htr]
          have ⟨_, hi, _⟩ := hSup hsupOld
          exact ⟨hf, by omega⟩
      · simp
        have hsupOld : s.supermajReached = true := hfs hfOld
        simp [hsupOld]
        have ⟨hm, hi, hle⟩ := hFast hfOld
        exact ⟨meetsFast_mono hmono_c hm, by omega, hle⟩
  · cases hstep

-- ============================================================================
-- Part 7: Concrete Fictional Fixtures Checked Directly in the Lean Kernel
-- ============================================================================

def sampleM0Weights : List Nat := [40, 30, 20, 10]

theorem sampleM0_replay :
    m0Run (m0Open 100) sampleM0Weights = some { limit := 100, counted := 100, entries := 4 } := rfl

def sampleEntries : List WeightEntry :=
  [ { id := 1, weight := 40 }
  , { id := 2, weight := 30 }
  , { id := 3, weight := 20 }
  , { id := 4, weight := 10 } ]

theorem sampleEntries_total : totalWeight sampleEntries = 100 := rfl
-- Cumulative weights: idx 0 -> 40 (40%), idx 1 -> 70 (70% >= 60% and > 66.67%), idx 2 -> 90 (90% >= 80%)
theorem sampleEntries_slow_idx : slowIndex sampleEntries = some 1 := rfl
theorem sampleEntries_supermaj_idx : supermajorityIndex sampleEntries = some 1 := rfl
theorem sampleEntries_fast_idx : fastIndex sampleEntries = some 2 := rfl

/-- Boundary fixture where 60% (slow), > 2/3 (supermajority), and 80% (fast) land on
    three strictly distinct indices: 0 (60%), 1 (70% > 2/3), 2 (80% >= 80%). -/
def distinctThresholdEntries : List WeightEntry :=
  [ { id := 1, weight := 60 }
  , { id := 2, weight := 10 }
  , { id := 3, weight := 10 }
  , { id := 4, weight := 10 }
  , { id := 5, weight := 10 } ]

theorem distinct_total : totalWeight distinctThresholdEntries = 100 := rfl
theorem distinct_slow_idx : slowIndex distinctThresholdEntries = some 0 := rfl
theorem distinct_supermaj_idx : supermajorityIndex distinctThresholdEntries = some 1 := rfl
theorem distinct_fast_idx : fastIndex distinctThresholdEntries = some 2 := rfl

/-- Exact 2/3 boundary fixture: 200 out of 300 is >= 60% (slow) but NOT strictly > 2/3! -/
def exactTwoThirdsEntries : List WeightEntry :=
  [ { id := 1, weight := 200 }
  , { id := 2, weight := 50 }
  , { id := 3, weight := 50 } ]

theorem exactTwoThirds_total : totalWeight exactTwoThirdsEntries = 300 := rfl
theorem exactTwoThirds_slow_idx : slowIndex exactTwoThirdsEntries = some 0 := rfl
theorem exactTwoThirds_supermaj_idx : supermajorityIndex exactTwoThirdsEntries = some 1 := rfl
theorem exactTwoThirds_fast_idx : fastIndex exactTwoThirdsEntries = some 1 := rfl

end BS02.FictionalWeightModel
