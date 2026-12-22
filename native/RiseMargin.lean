/-!
# Phoenix Rise margin checks in Crust

The definitions between the markers are generated from the Crust programs in `native/examples`.
Each `*_eq` theorem gives the program's exact meaning for every input, refusals included. They are
about the Crust sources. `native/rise_margin.py` tests those sources against Rise's own Rust code.
-/

namespace Crust.RiseMargin

def U64 : Nat := 18446744073709551616

/-! ## Crust's checked operations: `none` is a trap -/

def ckAdd (a b : Nat) : Option Nat := if a + b < U64 then some (a + b) else none
def ckSub (a b : Nat) : Option Nat := if b ≤ a then some (a - b) else none
def ckMul (a b : Nat) : Option Nat := if a * b < U64 then some (a * b) else none
def ckMuldiv (a b d : Nat) : Option Nat :=
  if 0 < d ∧ a * b / d < U64 then some (a * b / d) else none
def ckCeildiv (a b d : Nat) : Option Nat :=
  if 0 < d ∧ (a * b + d - 1) / d < U64 then some ((a * b + d - 1) / d) else none

-- BEGIN GENERATED
def marginOver (m32 full size mark tick_size leverage : Nat) : Option Nat := do
  let _in_range ← ckAdd (← ckAdd (← ckSub m32 size) (← ckSub m32 mark)) (← ckSub full tick_size)
  return (← ckCeildiv (← ckMul size (← ckMul mark tick_size)) 1 leverage)

def margin (size mark tick_size leverage : Nat) : Option Nat :=
  marginOver 4294967295 10000 size mark tick_size leverage

def spareOver (m32 full collateral size mark tick_size leverage buffer : Nat) : Option Nat := do
  let _in_range ← ckAdd (← ckAdd (← ckSub m32 size) (← ckSub m32 mark)) (← ckSub full tick_size)
  let spare ← ckSub collateral (← ckCeildiv (← ckMul size (← ckMul mark tick_size)) 1 leverage)
  let _enough ← ckSub spare buffer
  return spare

def spare (collateral size mark tick_size leverage buffer : Nat) : Option Nat :=
  spareOver 4294967295 10000 collateral size mark tick_size leverage buffer

def healthOver (m32 full collateral size mark tick_size leverage maintenance : Nat) : Option Nat := do
  let _in_range ← ckAdd (← ckAdd (← ckAdd (← ckSub m32 size) (← ckSub m32 mark)) (← ckSub full tick_size)) (← ckSub full maintenance)
  let initial ← ckCeildiv (← ckMul size (← ckMul mark tick_size)) 1 leverage
  return (← ckSub collateral (← ckMuldiv initial maintenance full))

def health (collateral size mark tick_size leverage maintenance : Nat) : Option Nat :=
  healthOver 4294967295 10000 collateral size mark tick_size leverage maintenance

def bidOver (m32 full size limit mark tick_size leverage discount : Nat) : Option Nat := do
  let _in_range ← ckAdd (← ckAdd (← ckAdd (← ckSub m32 size) (← ckSub m32 limit)) (← ckSub full tick_size)) (← ckSub full discount)
  let fill_loss ← ckMul (← ckMul (← ckSub limit mark) tick_size) size
  let margin ← ckCeildiv (← ckMul size (← ckMul mark tick_size)) 1 leverage
  return (← ckAdd (← ckCeildiv margin discount full) fill_loss)

def bid (size limit mark tick_size leverage discount : Nat) : Option Nat :=
  bidOver 4294967295 10000 size limit mark tick_size leverage discount

def leverageOver (size_1 max_1 size_2 max_2 size : Nat) : Option Nat := do
  let _below_top ← ckSub size_2 size
  return (← ckSub max_1 (← ckCeildiv (← ckSub max_1 max_2) (← ckSub size size_1) (← ckSub size_2 size_1)))

def leverage (size_1 max_1 size_2 max_2 size : Nat) : Option Nat :=
  leverageOver size_1 max_1 size_2 max_2 size
-- END GENERATED

theorem ckAdd_ok {a b : Nat} (h : a + b < U64) : ckAdd a b = some (a + b) := ite_eq_left h
theorem ckSub_ok {a b : Nat} (h : b ≤ a) : ckSub a b = some (a - b) := ite_eq_left h
theorem ckMul_ok {a b : Nat} (h : a * b < U64) : ckMul a b = some (a * b) := ite_eq_left h
theorem ckAdd_no {a b : Nat} (h : ¬a + b < U64) : ckAdd a b = none := ite_eq_right h
theorem ckSub_no {a b : Nat} (h : ¬b ≤ a) : ckSub a b = none := ite_eq_right h
theorem ckMul_no {a b : Nat} (h : ¬a * b < U64) : ckMul a b = none := ite_eq_right h

/-- Rounded-up division. -/
def up (n d : Nat) : Nat := (n + d - 1) / d

theorem up_le (n : Nat) {d : Nat} (hd : 0 < d) : up n d ≤ n := by
  unfold up
  apply Nat.le_of_lt_succ
  apply Nat.div_lt_of_lt_mul
  have h : n ≤ d * n := Nat.le_mul_of_pos_left n hd
  rw [Nat.succ_eq_add_one, Nat.mul_add, Nat.mul_one]
  omega

/-- `up` is the least whole number that covers the division. -/
theorem up_spec (n k : Nat) {d : Nat} (hd : 0 < d) : up n d ≤ k ↔ n ≤ k * d := by
  unfold up
  rw [← Nat.lt_succ_iff, Nat.div_lt_iff_lt_mul hd, Nat.succ_mul]
  omega

theorem ceil_step {n d : Nat} (hn : n < U64) : ckCeildiv n 1 d = if 0 < d then some (up n d) else none := by
  by_cases hd : 0 < d
  · have := up_le n hd
    unfold up at this
    rw [ite_eq_left hd, ckCeildiv, Nat.mul_one, ite_eq_left ⟨hd, by omega⟩, up]
  · rw [ite_eq_right hd, ckCeildiv, ite_eq_right (fun h => hd h.1)]

/-- Rise's limits: sizes and prices fit 32 bits, a tick is at most 10,000 quote lots. -/
abbrev InRange (size mark tick : Nat) : Prop := size ≤ 4294967295 ∧ mark ≤ 4294967295 ∧ tick ≤ 10000

/-- Notional in quote lots. -/
def notional (size mark tick : Nat) : Nat := size * (mark * tick)

/-- The steps every program starts with: the limits, then the initial margin. -/
theorem range_step {a b c m t : Nat} {β : Type} (hm : m + m + t < U64) (k : Option β) :
    ((ckSub m a).bind fun x => (ckSub m b).bind fun y => (ckAdd x y).bind fun z =>
      (ckSub t c).bind fun w => (ckAdd z w).bind fun _ => k) =
      if a ≤ m ∧ b ≤ m ∧ c ≤ t then k else none := by
  by_cases h1 : a ≤ m
  · by_cases h2 : b ≤ m
    · by_cases h3 : c ≤ t
      · rw [ite_eq_left ⟨h1, h2, h3⟩, ckSub_ok h1, Option.bind_some, ckSub_ok h2, Option.bind_some,
          ckAdd_ok (by omega), Option.bind_some, ckSub_ok h3, Option.bind_some, ckAdd_ok (by omega),
          Option.bind_some]
      · rw [ite_eq_right (fun h => h3 h.2.2), ckSub_ok h1, Option.bind_some, ckSub_ok h2, Option.bind_some,
          ckAdd_ok (by omega), Option.bind_some, ckSub_no h3, Option.bind_none]
    · rw [ite_eq_right (fun h => h2 h.2.1), ckSub_ok h1, Option.bind_some, ckSub_no h2, Option.bind_none]
  · rw [ite_eq_right (fun h => h1 h.1), ckSub_no h1, Option.bind_none]

theorem range_step4 {a b c e m t : Nat} {β : Type} (hm : m + m + t + t < U64) (k : Option β) :
    ((ckSub m a).bind fun x => (ckSub m b).bind fun y => (ckAdd x y).bind fun z =>
      (ckSub t c).bind fun w => (ckAdd z w).bind fun v => (ckSub t e).bind fun u =>
      (ckAdd v u).bind fun _ => k) =
      if (a ≤ m ∧ b ≤ m ∧ c ≤ t) ∧ e ≤ t then k else none := by
  by_cases h : a ≤ m ∧ b ≤ m ∧ c ≤ t
  · obtain ⟨h1, h2, h3⟩ := h
    rw [ckSub_ok h1, Option.bind_some, ckSub_ok h2, Option.bind_some, ckAdd_ok (by omega), Option.bind_some,
      ckSub_ok h3, Option.bind_some, ckAdd_ok (by omega), Option.bind_some]
    by_cases h4 : e ≤ t
    · rw [ite_eq_left ⟨⟨h1, h2, h3⟩, h4⟩, ckSub_ok h4, Option.bind_some, ckAdd_ok (by omega), Option.bind_some]
    · rw [ite_eq_right (fun h => h4 h.2), ckSub_no h4, Option.bind_none]
  · rw [ite_eq_right (fun g => h g.1)]
    by_cases h1 : a ≤ m
    · by_cases h2 : b ≤ m
      · have h3 : ¬c ≤ t := fun h3 => h ⟨h1, h2, h3⟩
        rw [ckSub_ok h1, Option.bind_some, ckSub_ok h2, Option.bind_some, ckAdd_ok (by omega), Option.bind_some,
          ckSub_no h3, Option.bind_none]
      · rw [ckSub_ok h1, Option.bind_some, ckSub_no h2, Option.bind_none]
    · rw [ckSub_no h1, Option.bind_none]

theorem margin_step {size mark tick lev : Nat} {β : Type} (hp : mark * tick < U64) (k : Nat → Option β) :
    ((ckMul mark tick).bind fun p => (ckMul size p).bind fun n => (ckCeildiv n 1 lev).bind k) =
      if 0 < lev ∧ notional size mark tick < U64 then k (up (notional size mark tick) lev) else none := by
  rw [ckMul_ok hp, Option.bind_some]
  by_cases hn : size * (mark * tick) < U64
  · rw [ckMul_ok hn, Option.bind_some, ceil_step hn]
    by_cases hl : 0 < lev
    · rw [ite_eq_left hl, Option.bind_some, ite_eq_left ⟨hl, hn⟩, notional]
    · rw [ite_eq_right hl, Option.bind_none, ite_eq_right (fun h => hl h.1)]
  · rw [ckMul_no hn, Option.bind_none, ite_eq_right (fun h => hn h.2)]

theorem price_fits {m t mark tick : Nat} (h : m * t < U64) (h1 : mark ≤ m) (h2 : tick ≤ t) : mark * tick < U64 :=
  Nat.lt_of_le_of_lt (Nat.mul_le_mul h1 h2) h

/-- **`rise_margin`**: notional over leverage, rounded up. -/
theorem margin_eq (size mark tick lev : Nat) :
    margin size mark tick lev =
      if InRange size mark tick then
        if 0 < lev ∧ notional size mark tick < U64 then some (up (notional size mark tick) lev) else none
      else none := by
  unfold margin marginOver
  simp only [bind]
  rw [range_step (by decide)]
  by_cases h : InRange size mark tick
  · rw [ite_eq_left h, ite_eq_left h]
    have := margin_step (size := size) (lev := lev) (price_fits (by decide) h.2.1 h.2.2) some
    simpa only [Option.bind_fun_some] using this
  · rw [ite_eq_right h, ite_eq_right h]

/-- **`rise_open`**: the collateral above initial margin, refused below the caller's buffer. -/
theorem spare_eq (collateral size mark tick lev buffer : Nat) :
    spare collateral size mark tick lev buffer =
      if InRange size mark tick then
        if 0 < lev ∧ notional size mark tick < U64 then
          if up (notional size mark tick) lev + buffer ≤ collateral
          then some (collateral - up (notional size mark tick) lev) else none
        else none
      else none := by
  unfold spare spareOver
  simp only [bind, pure]
  rw [range_step (by decide)]
  by_cases h : InRange size mark tick
  · rw [ite_eq_left h, ite_eq_left h, margin_step (price_fits (by decide) h.2.1 h.2.2)]
    split
    · generalize up (notional size mark tick) lev = m
      by_cases h1 : m ≤ collateral
      · by_cases h2 : buffer ≤ collateral - m
        · rw [ckSub_ok h1, Option.bind_some, ckSub_ok h2, Option.bind_some, ite_eq_left (by omega)]
        · rw [ckSub_ok h1, Option.bind_some, ckSub_no h2, Option.bind_none, ite_eq_right (by omega)]
      · rw [ckSub_no h1, Option.bind_none, ite_eq_right (by omega)]
    · rfl
  · rw [ite_eq_right h, ite_eq_right h]

/-- **`rise_health`**: the collateral above maintenance margin, refused below it. -/
theorem health_eq (collateral size mark tick lev maint : Nat) :
    health collateral size mark tick lev maint =
      if InRange size mark tick ∧ maint ≤ 10000 then
        if 0 < lev ∧ notional size mark tick < U64 then
          let line := up (notional size mark tick) lev * maint / 10000
          if line ≤ collateral then some (collateral - line) else none
        else none
      else none := by
  unfold health healthOver
  simp only [bind]
  rw [range_step4 (by decide)]
  by_cases h : InRange size mark tick ∧ maint ≤ 10000
  · rw [ite_eq_left h, ite_eq_left h, margin_step (price_fits (by decide) h.1.2.1 h.1.2.2)]
    split
    · rename_i hc
      have hu := up_le (notional size mark tick) hc.1
      generalize up (notional size mark tick) lev = m at hu ⊢
      have hq : m * maint / 10000 ≤ m := by
        apply Nat.div_le_of_le_mul; rw [Nat.mul_comm 10000]; exact Nat.mul_le_mul_left m h.2
      have hd : ckMuldiv m maint 10000 = some (m * maint / 10000) :=
        ite_eq_left ⟨by decide, Nat.lt_of_le_of_lt hq (Nat.lt_of_le_of_lt hu hc.2)⟩
      rw [hd, Option.bind_some]
      rfl
    · rfl
  · rw [ite_eq_right h, ite_eq_right h]

/-- An accepted health check means the collateral covers the maintenance margin. -/
theorem health_covers {collateral size mark tick lev maint left : Nat}
    (h : health collateral size mark tick lev maint = some left) :
    up (notional size mark tick) lev * maint / 10000 + left = collateral := by
  rw [health_eq] at h
  split at h
  · split at h
    · simp only at h
      split at h
      · injection h with h; omega
      · cases h
    · cases h
  · cases h

/-- **`rise_bid`**: the discounted margin, rounded up twice, plus the loss if it fills above the mark. -/
theorem bid_eq (size limit mark tick lev discount : Nat) :
    bid size limit mark tick lev discount =
      if InRange size limit tick ∧ discount ≤ 10000 then
        let total := up (up (notional size mark tick) lev * discount) 10000 + (limit - mark) * tick * size
        if mark ≤ limit ∧ 0 < lev ∧ notional size mark tick < U64 ∧ total < U64 then some total else none
      else none := by
  unfold bid bidOver
  simp only [bind]
  rw [range_step4 (by decide)]
  by_cases h : InRange size limit tick ∧ discount ≤ 10000
  case neg => rw [ite_eq_right h, ite_eq_right h]
  rw [ite_eq_left h, ite_eq_left h]
  by_cases h1 : mark ≤ limit
  case neg => rw [ckSub_no h1, Option.bind_none, ite_eq_right (fun g => h1 g.1)]
  have hr := h.1
  have hp : (limit - mark) * tick < U64 :=
    price_fits (m := 4294967295) (t := 10000) (by decide) (Nat.le_trans (Nat.sub_le _ _) hr.2.1) hr.2.2
  rw [ckSub_ok h1, Option.bind_some, ckMul_ok hp, Option.bind_some]
  by_cases h2 : (limit - mark) * tick * size < U64
  case neg =>
    rw [ckMul_no h2, Option.bind_none, ite_eq_right (fun g => h2 (Nat.lt_of_le_of_lt (Nat.le_add_left _ _) g.2.2.2))]
  rw [ckMul_ok h2, Option.bind_some,
    margin_step (price_fits (m := 4294967295) (t := 10000) (by decide) (Nat.le_trans h1 hr.2.1) hr.2.2)]
  by_cases h3 : 0 < lev ∧ notional size mark tick < U64
  case neg => rw [ite_eq_right h3, ite_eq_right (fun g => h3 ⟨g.2.1, g.2.2.1⟩)]
  rw [ite_eq_left h3]
  have hu := up_le (notional size mark tick) h3.1
  have h3n := h3.2
  generalize up (notional size mark tick) lev = m at hu ⊢
  have hq : up (m * discount) 10000 ≤ m := (up_spec _ _ (by decide)).2 (Nat.mul_le_mul_left m h.2)
  have hd : ckCeildiv m discount 10000 = some (up (m * discount) 10000) := by
    unfold up at hq ⊢
    exact ite_eq_left ⟨by decide, Nat.lt_of_le_of_lt hq (Nat.lt_of_le_of_lt hu h3n)⟩
  rw [hd, Option.bind_some]
  by_cases h4 : up (m * discount) 10000 + (limit - mark) * tick * size < U64
  · rw [ckAdd_ok h4, ite_eq_left ⟨h1, h3.1, h3n, h4⟩]
  · rw [ckAdd_no h4, ite_eq_right (fun g => h4 g.2.2.2)]

/-- **`rise_leverage`**: the straight line between two tiers, rounded down. -/
theorem leverage_eq {s1 l1 s2 l2 s : Nat} (hl : l1 < U64) :
    leverage s1 l1 s2 l2 s =
      if s ≤ s2 ∧ l2 ≤ l1 ∧ s1 ≤ s ∧ s1 < s2 then
        some ((l1 * (s2 - s1) - (l1 - l2) * (s - s1)) / (s2 - s1)) else none := by
  unfold leverage leverageOver
  simp only [bind]
  by_cases h1 : s ≤ s2
  case neg => rw [ckSub_no h1, Option.bind_none, ite_eq_right (fun g => h1 g.1)]
  by_cases h2 : l2 ≤ l1
  case neg => rw [ckSub_ok h1, Option.bind_some, ckSub_no h2, Option.bind_none, ite_eq_right (fun g => h2 g.2.1)]
  by_cases h3 : s1 ≤ s
  case neg =>
    rw [ckSub_ok h1, Option.bind_some, ckSub_ok h2, Option.bind_some, ckSub_no h3, Option.bind_none,
      ite_eq_right (fun g => h3 g.2.2.1)]
  rw [ckSub_ok h1, Option.bind_some, ckSub_ok h2, Option.bind_some, ckSub_ok h3, Option.bind_some,
    ckSub_ok (Nat.le_trans h3 h1), Option.bind_some]
  by_cases h4 : s1 < s2
  case neg =>
    rw [ite_eq_right (fun g => h4 g.2.2.2), ckCeildiv, ite_eq_right (by omega), Option.bind_none]
  rw [ite_eq_left ⟨h1, h2, h3, h4⟩]
  have hd : 0 < s2 - s1 := by omega
  have ho : s - s1 ≤ s2 - s1 := by omega
  generalize hD : s2 - s1 = d at *
  generalize s - s1 = o at *
  have hdrop : (l1 - l2) * o ≤ l1 * d := Nat.mul_le_mul (Nat.sub_le _ _) ho
  have hu : up ((l1 - l2) * o) d ≤ l1 := (up_spec _ _ hd).2 hdrop
  have hc : ckCeildiv (l1 - l2) o d = some (up ((l1 - l2) * o) d) := by
    unfold up at hu ⊢
    exact ite_eq_left ⟨hd, by omega⟩
  rw [hc, Option.bind_some, ckSub_ok hu]
  congr 1
  symm
  have low := (up_spec ((l1 - l2) * o) (up ((l1 - l2) * o) d) hd).1 (Nat.le_refl _)
  have high : up ((l1 - l2) * o) d = 0 ∨ (up ((l1 - l2) * o) d - 1) * d < (l1 - l2) * o := by
    rcases Nat.eq_zero_or_pos (up ((l1 - l2) * o) d) with h | h
    · exact Or.inl h
    · refine Or.inr (Nat.lt_of_not_le fun g => ?_)
      have := (up_spec _ _ hd).2 g
      omega
  generalize (l1 - l2) * o = n at *
  generalize up n d = u at *
  have hsub : (l1 - u) * d = l1 * d - u * d := Nat.sub_mul _ _ _
  have hud : u * d ≤ l1 * d := Nat.mul_le_mul_right d hu
  apply Nat.div_eq_of_lt_le
  · rw [hsub]; omega
  · rw [Nat.succ_mul, hsub]
    rcases high with h | h
    · subst h; omega
    · rw [Nat.sub_mul, Nat.one_mul] at h; omega

end Crust.RiseMargin
