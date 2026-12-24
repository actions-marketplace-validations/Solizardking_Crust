-- SPDX-License-Identifier: Apache-2.0
/-!
# Launchpad accounting, source model (Lean 4.36.0)

The numeric projection of examples/launchpad/launchpad.crust at 06263af.
All money fields are raw lamports, including the two accounts' rent floors.
`buy` sees an already funded curve. `step` includes the prepayment once.
Each of the two key comparisons is an input; account loading, signatures,
non-aliasing and SPL account validation are outside this projection.
-/
namespace Crust.Launchpad

def top : Nat := 18446744073709551615
def vs : Nat := 30000000000
def vt : Nat := 73000000000000
def supply : Nat := 1000000000000000
def migration : Nat := 6000000000
def reward : Nat := 250000000
def least : Nat := 100000000
def rent : Nat := 2951040
def poolRent : Nat := 1726080

-- Unbounded Nat is the carrier, not the semantics. The inputs to the
-- operations below are words. Only the intermediate product in muldiv is wide.
def check (p : Prop) [Decidable p] : Option Unit := if p then some () else none
def add (x y : Nat) : Option Nat := if x + y ≤ top then some (x + y) else none
def sub (x y : Nat) : Option Nat := if y ≤ x then some (x - y) else none
def muldiv (x y d : Nat) : Option Nat :=
  if 0 < d ∧ x * y / d ≤ top then some (x * y / d) else none

-- Only constant nonzero denominators occur in these two functions.
def fee (a : Nat) := a / 100
def creator (a : Nat) := a / 200
def protocol (a : Nat) := fee a - creator a
abbrev net (a : Nat) := a - fee a

def buyQuote (s c n : Nat) : Option Nat := do
  let y ← add vt c
  let x ← add vs s
  let d ← add x n
  muldiv n y d

def sellQuote (s c a : Nat) : Option Nat := do
  let x ← add vs s
  let y ← add vt c
  let d ← add y a
  muldiv x a d

def poolTokens (s c : Nat) : Option Nat := do
  let n ← sub s migration
  let y ← add vt c
  let x ← add vs s
  muldiv n y x

def canGraduate (s c : Nat) : Option Bool := do
  let threshold ← add migration least
  if s < threshold then return false
  let u ← poolTokens s c
  return decide (0 < u ∧ u ≤ c)

structure State where
  sol : Nat
  coins : Nat
  target : Nat
  cf : Nat
  pf : Nat
  stage : Nat
  held : Nat
  balance : Nat
  seller : Nat
  feeWallet : Nat
  treasury : Nat
  vault : Nat
  poolVault : Nat
  poolBalance : Nat
  crank : Nat
  poolSol : Nat
  poolCoins : Nat
  deriving Repr

def State.Fits (s : State) : Prop :=
  s.sol ≤ top ∧ s.coins ≤ top ∧ s.target ≤ top ∧ s.cf ≤ top ∧ s.pf ≤ top ∧
  s.stage ≤ top ∧ s.held ≤ top ∧ s.balance ≤ top ∧ s.seller ≤ top ∧
  s.feeWallet ≤ top ∧ s.treasury ≤ top ∧ s.vault ≤ top ∧ s.poolVault ≤ top ∧
  s.poolBalance ≤ top ∧ s.crank ≤ top ∧ s.poolSol ≤ top ∧ s.poolCoins ≤ top

def debt (s : State) := s.sol + s.cf + s.pf
def Solvent (s : State) := rent + debt s ≤ s.balance
def bounded (s : State) := s.coins + s.held ≤ supply
def product (s : State) := (vs + s.sol) * (vt + s.coins)

structure Keys where
  first : Bool
  second : Bool
  deriving Repr

-- A send checks the floor even when the amount is zero. A failed second
-- transfer returns none for the entire instruction, never a partial state.
def send (floor src dst amount : Nat) : Option (Nat × Nat) := do
  let available ← sub src floor
  check (amount ≤ available)
  let credited ← add dst amount
  let debited ← sub src amount
  return (debited, credited)

def buy (s : State) (k : Keys) (paid minimum : Nat) : Option State := do
  check (s.stage = 0)
  check k.first
  check k.second
  let n ← sub paid (fee paid)
  let out ← buyQuote s.sol s.coins n
  check (0 < out ∧ minimum ≤ out ∧ out < s.coins)
  let due ← add (← add (← add s.sol s.cf) s.pf) paid
  check (due ≤ s.balance - rent)
  let sol ← add s.sol n
  let coins ← sub s.coins out
  let cf ← add s.cf (creator paid)
  let pf ← add s.pf (← sub (fee paid) (creator paid))
  let held ← add s.held out
  let z := { s with sol, coins, cf, pf, held }
  if s.target ≤ sol then
    check (← canGraduate sol coins)
    return { z with stage := 1 }
  return z

def sell (s : State) (k : Keys) (amount minimum : Nat) : Option State := do
  check (s.stage = 0)
  check k.first
  check k.second
  let gross ← sellQuote s.sol s.coins amount
  check (gross ≤ s.sol)
  check (amount ≤ (← sub supply s.coins))
  let pays ← sub gross (fee gross)
  check (0 < pays ∧ minimum ≤ pays)
  let held ← sub s.held amount
  let sol ← sub s.sol gross
  let coins ← add s.coins amount
  let cf ← add s.cf (creator gross)
  let pf ← add s.pf (← sub (fee gross) (creator gross))
  let sent ← send rent s.balance s.seller pays
  return { s with held, sol, coins, cf, pf, balance := sent.1, seller := sent.2 }

def claimFees (s : State) (k : Keys) : Option State := do
  check k.first
  check k.second
  check (0 < (← add s.cf s.pf))
  let first ← send rent s.balance s.feeWallet s.cf
  let second ← send rent first.1 s.treasury s.pf
  return { s with cf := 0, pf := 0, balance := second.1,
                  feeWallet := first.2, treasury := second.2 }

def graduate (s : State) (k : Keys) : Option State := do
  check (s.stage = 1)
  check k.first
  check k.second
  let solIn ← sub s.sol migration
  let tokensIn ← poolTokens s.sol s.coins
  check (0 < solIn ∧ 0 < tokensIn ∧ tokensIn ≤ s.coins)
  let left ← sub s.coins tokensIn
  let tokens ← send 0 s.vault s.poolVault tokensIn
  let pool ← send rent s.balance s.poolBalance solIn
  let cut ← sub migration reward
  let fees ← send rent pool.1 s.treasury cut
  let tip ← send rent fees.1 s.crank reward
  check (solIn ≤ pool.2 - poolRent)
  return { s with sol := 0, coins := left, stage := 2, balance := tip.1,
                  poolSol := solIn, poolCoins := tokensIn, vault := tokens.1,
                  poolVault := tokens.2, poolBalance := pool.2,
                  treasury := fees.2, crank := tip.2 }

-- Closed expressions used in the specifications below. None of these
-- specifications calls the instruction it describes.
def bought (s : State) (p : Nat) :=
  net p * (vt + s.coins) / (vs + s.sol + net p)
def sold (s : State) (a : Nat) :=
  (vs + s.sol) * a / (vt + s.coins + a)
def pooled (r c : Nat) := (r - migration) * (vt + c) / (vs + r)
def Ready (r c : Nat) :=
  migration + least ≤ r ∧ vt + c ≤ top ∧ vs + r ≤ top ∧
  0 < pooled r c ∧ pooled r c ≤ c

theorem check_bind {α : Type} (p : Prop) [Decidable p] (f : Unit → Option α) (z : α) :
    (check p >>= f) = some z ↔ p ∧ f () = some z := by
  by_cases h : p <;> simp [check, h]

theorem add_bind {α : Type} (x y : Nat) (f : Nat → Option α) (z : α) :
    (add x y >>= f) = some z ↔ x + y ≤ top ∧ f (x + y) = some z := by
  by_cases h : x + y ≤ top <;> simp [add, h]

theorem sub_bind {α : Type} (x y : Nat) (f : Nat → Option α) (z : α) :
    (sub x y >>= f) = some z ↔ y ≤ x ∧ f (x - y) = some z := by
  by_cases h : y ≤ x <;> simp [sub, h]

theorem muldiv_iff (x y d q : Nat) :
    muldiv x y d = some q ↔ 0 < d ∧ x * y / d ≤ top ∧ x * y / d = q := by
  unfold muldiv
  split <;> simp only [Option.some.injEq, reduceCtorEq] <;> grind

theorem muldiv_bind {α : Type} (x y d : Nat) (f : Nat → Option α) (z : α) :
    (muldiv x y d >>= f) = some z ↔
    0 < d ∧ x * y / d ≤ top ∧ f (x * y / d) = some z := by
  unfold muldiv
  split <;> simp only [Option.bind_eq_bind, Option.bind_some, Option.bind_none, reduceCtorEq] <;> grind

theorem send_bind {α : Type} (r x y a : Nat) (f : Nat × Nat → Option α) (z : α) :
    (send r x y a >>= f) = some z ↔
    r + a ≤ x ∧ y + a ≤ top ∧ f (x - a, y + a) = some z := by
  simp only [send, bind_assoc, sub_bind, check_bind, add_bind, pure_bind]
  constructor
  · rintro ⟨h₁, h₂, h₃, _, h₄⟩
    exact ⟨by omega, h₃, h₄⟩
  · rintro ⟨h₁, h₂, h₃⟩
    exact ⟨by omega, by omega, h₂, by omega, h₃⟩

theorem fees_exact (a : Nat) :
    creator a ≤ fee a ∧ fee a ≤ a ∧ net a + creator a + protocol a = a ∧
    creator a ≤ protocol a ∧ protocol a ≤ creator a + 1 := by
  unfold protocol net creator fee
  omega

theorem graduate_test (r c : Nat) :
    canGraduate r c = some true ↔ Ready r c := by
  have ht : migration + least ≤ top := by decide
  simp only [canGraduate, add_bind, ht, true_and]
  split
  · rename_i short
    simp [Ready, Nat.not_le.mpr short]
  · simp only [poolTokens, bind_assoc, sub_bind, add_bind, muldiv_bind,
      Option.pure_def, Option.some.injEq, decide_eq_true_eq, Ready, pooled]
    unfold vs at *
    omega

-- Specifications separate an input-only predicate from the unique output.
-- In particular the success direction rules out a model that always traps.
def buyOK (s : State) (k : Keys) (p m : Nat) : Prop :=
  let u := bought s p
  s.stage = 0 ∧ k.first ∧ k.second ∧ vt + s.coins ≤ top ∧
  vs + s.sol + net p ≤ top ∧ 0 < u ∧ m ≤ u ∧ u < s.coins ∧
  rent + debt s + p ≤ s.balance ∧ s.held + u ≤ top ∧
  (s.target ≤ s.sol + net p → Ready (s.sol + net p) (s.coins - u))

def afterBuy (s : State) (p : Nat) : State :=
  { s with sol := s.sol + net p, coins := s.coins - bought s p,
           cf := s.cf + creator p, pf := s.pf + protocol p, held := s.held + bought s p,
           stage := if s.target ≤ s.sol + net p then 1 else s.stage }

def sellOK (s : State) (k : Keys) (a m : Nat) : Prop :=
  let g := sold s a
  s.stage = 0 ∧ k.first ∧ k.second ∧ vs + s.sol ≤ top ∧
  vt + s.coins + a ≤ top ∧ g ≤ s.sol ∧ s.coins + a ≤ supply ∧
  0 < net g ∧ m ≤ net g ∧ a ≤ s.held ∧ s.cf + creator g ≤ top ∧
  s.pf + protocol g ≤ top ∧ rent + net g ≤ s.balance ∧ s.seller + net g ≤ top

def afterSell (s : State) (a : Nat) : State :=
  let g := sold s a
  { s with held := s.held - a, sol := s.sol - g, coins := s.coins + a,
           cf := s.cf + creator g, pf := s.pf + protocol g,
           balance := s.balance - net g, seller := s.seller + net g }

def claimOK (s : State) (k : Keys) : Prop :=
  k.first ∧ k.second ∧ 0 < s.cf + s.pf ∧ rent + s.cf + s.pf ≤ s.balance ∧
  s.feeWallet + s.cf ≤ top ∧ s.treasury + s.pf ≤ top

def afterClaim (s : State) : State :=
  { s with cf := 0, pf := 0, balance := s.balance - s.cf - s.pf,
           feeWallet := s.feeWallet + s.cf, treasury := s.treasury + s.pf }

def graduateOK (s : State) (k : Keys) : Prop :=
  let u := pooled s.sol s.coins
  s.stage = 1 ∧ k.first ∧ k.second ∧ migration < s.sol ∧
  vt + s.coins ≤ top ∧ vs + s.sol ≤ top ∧ 0 < u ∧ u ≤ s.coins ∧
  u ≤ s.vault ∧ s.poolVault + u ≤ top ∧ rent + s.sol ≤ s.balance ∧
  poolRent ≤ s.poolBalance ∧ s.poolBalance + (s.sol - migration) ≤ top ∧
  s.treasury + (migration - reward) ≤ top ∧ s.crank + reward ≤ top

def afterGraduate (s : State) : State :=
  let u := pooled s.sol s.coins
  { s with sol := 0, coins := s.coins - u, stage := 2, balance := s.balance - s.sol,
           poolSol := s.sol - migration, poolCoins := u, vault := s.vault - u,
           poolVault := s.poolVault + u, poolBalance := s.poolBalance + (s.sol - migration),
           treasury := s.treasury + (migration - reward), crank := s.crank + reward }

theorem claim_iff (s z : State) (k : Keys) (h : s.balance ≤ top) :
    claimFees s k = some z ↔ claimOK s k ∧ afterClaim s = z := by
  simp only [claimFees, check_bind, add_bind, send_bind, Option.pure_def, Option.some.injEq]
  constructor
  · rintro ⟨a,b,_,p,x,w,y,t,hz⟩
    exact ⟨⟨a,b,p,by omega,w,t⟩,hz⟩
  · rintro ⟨⟨a,b,p,x,w,t⟩,hz⟩
    exact ⟨a,b,by omega,p,by omega,w,by omega,t,hz⟩

theorem sell_iff (s z : State) (k : Keys) (a m : Nat) :
    sell s k a m = some z ↔ sellOK s k a m ∧ afterSell s a = z := by
  simp only [sell, sellQuote, bind_assoc, check_bind, add_bind, sub_bind,
    muldiv_bind, send_bind, Option.pure_def, Option.some.injEq]
  have hf := fees_exact (sold s a)
  have hvt : 0 < vt := by decide
  have hs : supply ≤ top := by decide
  simp only [sellOK, protocol, sold, net] at *
  constructor
  · rintro ⟨h₀,b,c,x,_,y,_,_,g,i,j,_,⟨p,q⟩,ha,_,_,e,_,f,d,r,hz⟩
    exact ⟨⟨h₀,b,c,x,y,g,by omega,p,q,ha,e,f,d,r⟩,hz⟩
  · rintro ⟨⟨h₀,b,c,x,y,g,i,p,q,ha,e,f,d,r⟩,hz⟩
    exact ⟨h₀,b,c,x,by omega,y,by omega,by omega,g,by omega,by omega,
      hf.2.1,⟨p,q⟩,ha,g,by omega,e,hf.1,f,d,r,hz⟩

theorem graduate_iff (s z : State) (k : Keys) :
    graduate s k = some z ↔ graduateOK s k ∧ afterGraduate s = z := by
  simp only [graduate, poolTokens, bind_assoc, check_bind, add_bind, sub_bind,
    muldiv_bind, send_bind, Option.pure_def, Option.some.injEq]
  have hvs : 0 < vs := by decide
  have hr : reward ≤ migration := by decide
  simp only [graduateOK, pooled, Nat.zero_add]
  constructor
  · rintro ⟨h₀,b,c,hs,_,y,x,_,_,⟨i,p,q⟩,_,v,w,d,l,_,e,t,f,r,hp,hz⟩
    have eq : s.balance - (s.sol - migration) - (migration - reward) - reward =
        s.balance - s.sol := by omega
    rw [eq] at hz
    exact ⟨⟨h₀,b,c,by omega,y,x,p,q,v,w,by omega,by omega,l,t,r⟩,hz⟩
  · rintro ⟨⟨h₀,b,c,hs,y,x,p,q,v,w,d,hp,l,t,r⟩,hz⟩
    have eq : s.balance - (s.sol - migration) - (migration - reward) - reward =
        s.balance - s.sol := by omega
    rw [eq]
    exact ⟨h₀,b,c,by omega,by omega,y,x,by omega,by omega,⟨by omega,p,q⟩,q,v,w,
      by omega,l,hr,by omega,t,by omega,r,by omega,hz⟩

theorem accept_true {α : Type} (b : Option Bool) (v z : α) :
    (do check (← b); pure v) = some z ↔ b = some true ∧ v = z := by
  cases b with
  | none => simp
  | some a => cases a <;> simp [check]

theorem buy_iff (s z : State) (k : Keys) (p m : Nat) (h : s.balance ≤ top) :
    buy s k p m = some z ↔ buyOK s k p m ∧ afterBuy s p = z := by
  simp only [buy, buyQuote, bind_assoc, check_bind, sub_bind, add_bind, muldiv_bind]
  have hf := fees_exact p
  have hv : 0 < vs := by decide
  have hp : 0 < bought s p → 0 < p := by
    intro u
    apply Nat.pos_of_ne_zero
    intro e
    subst p
    simp [bought, net, fee] at u
  simp only [buyOK, afterBuy, debt, protocol, bought, net] at *
  constructor
  · rintro ⟨e,b,c,_,y,_,x,_,_,⟨u,v,w⟩,_,_,_,d,_,_,_,_,_,j,hz⟩
    have pos := hp u
    refine ⟨⟨e,b,c,y,x,u,v,w,by omega,j,?_⟩,?_⟩
    · intro pass
      rw [ite_eq_left pass, accept_true, graduate_test] at hz
      exact hz.1
    · split
      · rename_i pass
        rw [ite_eq_left pass, accept_true] at hz
        exact hz.2
      · rename_i wait
        rw [ite_eq_right wait, Option.pure_def, Option.some.injEq] at hz
        exact hz
  · rintro ⟨⟨e,b,c,y,x,u,v,w,d,j,g⟩,hz⟩
    refine ⟨e,b,c,hf.2.1,y,by omega,x,by omega,by omega,⟨u,v,w⟩,
      by omega,by omega,by omega,by omega,by omega,by omega,by omega,hf.1,
      by omega,j,?_⟩
    split
    · rename_i pass
      rw [accept_true, graduate_test]
      rw [ite_eq_left pass] at hz
      exact ⟨g pass,hz⟩
    · rename_i wait
      rw [Option.pure_def, Option.some.injEq]
      rw [ite_eq_right wait] at hz
      exact hz

/-! ## Trade, payout and graduation laws -/

-- Round-down can only leave extra reserves. There is no assumption that
-- these products fit in a word: they are mathematical proof quantities.
theorem floor_product (x y n : Nat) :
    x * y ≤ (x + n) * (y - n * y / (x + n)) := by
  have h := Nat.mul_div_le (n * y) (x + n)
  rw [Nat.mul_sub, Nat.add_mul]
  omega

theorem buy_product (s : State) (p : Nat) (u : bought s p ≤ s.coins) :
    product s ≤ product (afterBuy s p) := by
  simp only [product, afterBuy, ← Nat.add_assoc, ← Nat.add_sub_assoc u]
  exact floor_product (vs + s.sol) (vt + s.coins) (net p)

theorem sell_product (s : State) (a : Nat) (g : sold s a ≤ s.sol) :
    product s ≤ product (afterSell s a) := by
  simp only [product, afterSell, ← Nat.add_assoc, ← Nat.add_sub_assoc g]
  rw [Nat.mul_comm (vs + s.sol), Nat.mul_comm _ (vt + s.coins + a)]
  unfold sold
  rw [Nat.mul_comm (vs + s.sol) a]
  exact floor_product (vt + s.coins) (vs + s.sol) a

theorem buy_conservation {s z : State} {k : Keys} {p m : Nat}
    (word : s.balance ≤ top) (ok : buy s k p m = some z) :
    z.balance = s.balance ∧ debt z = debt s + p ∧ Solvent z ∧
    z.coins + z.held = s.coins + s.held ∧ z.held = s.held + bought s p ∧
    s.held + m ≤ z.held ∧ 0 < z.coins ∧ z.coins < s.coins ∧
    s.sol < z.sol ∧ product s ≤ product z := by
  obtain ⟨h,rfl⟩ := (buy_iff s z k p m word).mp ok
  obtain ⟨_,_,_,_,_,hu,hm,hl,hb,_,_⟩ := h
  have nn : 0 < net p := by
    by_cases zero : net p = 0
    · simp [bought, zero] at hu
    · omega
  have f := fees_exact p
  have d : debt (afterBuy s p) = debt s + p := by
    simp only [debt, afterBuy]
    omega
  refine ⟨rfl,d,?_,?_,rfl,?_,?_,?_,?_,buy_product s p (Nat.le_of_lt hl)⟩
  · unfold Solvent
    rw [d]
    exact Nat.add_assoc rent (debt s) p ▸ hb
  all_goals simp only [afterBuy]; omega

theorem sell_conservation {s z : State} {k : Keys} {a m : Nat}
    (solvent : Solvent s) (ok : sell s k a m = some z) :
    let payout := net (sold s a)
    z.balance + payout = s.balance ∧ debt z + payout = debt s ∧ Solvent z ∧
    z.coins + z.held = s.coins + s.held ∧ z.held + a = s.held ∧
    z.seller = s.seller + payout ∧ s.seller + m ≤ z.seller ∧
    z.sol < s.sol ∧ s.coins < z.coins ∧ z.coins ≤ supply ∧ product s ≤ product z := by
  obtain ⟨h,rfl⟩ := (sell_iff s z k a m).mp ok
  obtain ⟨_,_,_,_,_,g,bnd,pay,mn,held,_,_,_,_⟩ := h
  have ha : 0 < a := by
    apply Nat.pos_of_ne_zero
    intro zero
    subst a
    simp [net, fee, sold] at pay
  have f := fees_exact (sold s a)
  refine ⟨?_,?_,?_,?_,?_,rfl,?_,?_,?_,?_,sell_product s a g⟩
  all_goals simp only [Solvent, debt, afterSell, net] at *; omega

theorem claim_exact {s z : State} {k : Keys} (word : s.balance ≤ top)
    (solvent : Solvent s) (ok : claimFees s k = some z) :
    z.feeWallet = s.feeWallet + s.cf ∧ z.treasury = s.treasury + s.pf ∧
    z.balance + s.cf + s.pf = s.balance ∧ z.sol = s.sol ∧ z.coins = s.coins ∧
    z.cf = 0 ∧ z.pf = 0 ∧ Solvent z ∧ ∀ other, claimFees z other = none := by
  obtain ⟨_,rfl⟩ := (claim_iff s z k word).mp ok
  refine ⟨rfl,rfl,?_,rfl,rfl,rfl,rfl,?_,?_⟩
  · simp only [afterClaim, Solvent, debt] at *
    omega
  · simp only [afterClaim, Solvent, debt] at *
    omega
  · rintro ⟨a,b⟩
    cases a <;> cases b <;> rfl

def correct : Keys := ⟨true,true⟩

-- Includes stages 1 and 2. A positive liability is collectible as soon
-- as the two intended beneficiaries have space to receive their shares.
theorem claim_enabled (s : State) (word : s.balance ≤ top) (solvent : Solvent s)
    (due : 0 < s.cf + s.pf) (wallet : s.feeWallet + s.cf ≤ top)
    (treasury : s.treasury + s.pf ≤ top) :
    claimFees s correct = some (afterClaim s) := by
  apply (claim_iff _ _ _ word).mpr
  unfold Solvent debt at solvent
  exact ⟨⟨rfl,rfl,due,by omega,wallet,treasury⟩,rfl⟩

theorem buy_gate {s z : State} {k : Keys} {p m : Nat} (word : s.balance ≤ top)
    (ok : buy s k p m = some z) :
    (z.stage = 1 ↔ z.target ≤ z.sol) ∧
    (z.sol < z.target → z.stage = 0) ∧
    (z.stage = 1 → canGraduate z.sol z.coins = some true) := by
  obtain ⟨h,rfl⟩ := (buy_iff s z k p m word).mp ok
  obtain ⟨e,_,_,_,_,_,_,_,_,_,g⟩ := h
  simp only [afterBuy, e, graduate_test]
  split
  · rename_i ht
    exact ⟨iff_of_true rfl ht, fun h => False.elim (by omega), fun _ => g ht⟩
  · omega

-- Conditional progress, not eventual target reachability. For a newly
-- funded pool, check real transfers, destination capacity and the vault.
theorem graduate_enabled (s : State) (full : s.stage = 1)
    (ready : canGraduate s.sol s.coins = some true) (solvent : Solvent s)
    (vault : s.coins ≤ s.vault) (space : s.poolVault + s.coins ≤ top)
    (pool : poolRent ≤ s.poolBalance) (room : s.poolBalance + (s.sol - migration) ≤ top)
    (treasury : s.treasury + (migration - reward) ≤ top) (tip : s.crank + reward ≤ top) :
    graduate s correct = some (afterGraduate s) := by
  obtain ⟨i,y,x,p,q⟩ := (graduate_test _ _).mp ready
  have hl : 0 < least := by decide
  unfold Solvent debt at solvent
  exact (graduate_iff _ _ _).mpr
    ⟨⟨full,rfl,rfl,by omega,y,x,p,q,by omega,by omega,by omega,pool,room,treasury,tip⟩,rfl⟩

theorem graduate_conservation {s z : State} {k : Keys} (solvent : Solvent s)
    (ok : graduate s k = some z) :
    z.stage = 2 ∧ z.sol = 0 ∧ z.balance + s.sol = s.balance ∧
    z.poolSol + migration = s.sol ∧ z.poolBalance = s.poolBalance + z.poolSol ∧
    z.poolSol + poolRent ≤ z.poolBalance ∧ z.crank = s.crank + reward ∧
    z.treasury + reward = s.treasury + migration ∧
    z.coins + z.poolCoins = s.coins ∧ z.vault + z.poolCoins = s.vault ∧
    z.poolVault = s.poolVault + z.poolCoins ∧ 0 < z.poolCoins ∧ 0 < z.poolSol ∧
    z.cf = s.cf ∧ z.pf = s.pf ∧ Solvent z := by
  obtain ⟨h,rfl⟩ := (graduate_iff s z k).mp ok
  obtain ⟨_,_,_,_,_,_,_,_,_,_,_,_,_,_,_⟩ := h
  have hr : reward ≤ migration := by decide
  refine ⟨rfl,rfl,?_,?_,rfl,?_,rfl,?_,?_,?_,rfl,?_,?_,rfl,rfl,?_⟩
  all_goals simp only [afterGraduate, Solvent, debt] at *; omega

/-! ## Successful sequences

A buy in a sequence includes the preceding transfer; other actions use
the instruction directly. Failed actions have no next state. A caller may
retry on the unchanged input. The same position and receivers are tracked.
-/

inductive Action where
  | buy (k : Keys) (paid minimum : Nat)
  | sell (k : Keys) (amount minimum : Nat)
  | claim (k : Keys)
  | graduate (k : Keys)

abbrev funded (s : State) (p : Nat) := { s with balance := s.balance + p }

def step (s : State) : Action → Option State
  | .buy k p m => do
    let balance ← add s.balance p
    buy { s with balance } k p m
  | .sell k a m => sell s k a m
  | .claim k => claimFees s k
  | .graduate k => graduate s k

theorem step_buy (s z : State) (k : Keys) (p m : Nat) :
    step s (.buy k p m) = some z ↔
      s.balance + p ≤ top ∧ buy (funded s p) k p m = some z := by
  simp only [step, add_bind, funded]

theorem step_words {s z : State} {a : Action} (w : s.Fits) (ok : step s a = some z) :
    z.Fits := by
  have bal : s.balance ≤ top := w.2.2.2.2.2.2.2.1
  have cap : supply ≤ top := by decide
  have two : 2 ≤ top := by decide
  cases a with
  | buy k p m =>
    obtain ⟨room,h⟩ := (step_buy s z k p m).mp ok
    obtain ⟨g,rfl⟩ := (buy_iff _ _ _ _ _ room).mp h
    obtain ⟨_,_,_,_,_,_,_,_,d,j,_⟩ := g
    have f := fees_exact p
    simp only [funded, debt] at d j
    simp only [State.Fits, afterBuy, funded] at w ⊢
    repeat' apply And.intro
    all_goals first | omega | split <;> omega
  | sell k a m =>
    obtain ⟨g,rfl⟩ := (sell_iff s z k a m).mp ok
    obtain ⟨_,_,_,_,_,_,_,_,_,_,_,_,_,_⟩ := g
    simp only [State.Fits, afterSell] at w ⊢
    repeat' apply And.intro
    all_goals omega
  | claim k =>
    obtain ⟨g,rfl⟩ := (claim_iff s z k bal).mp ok
    obtain ⟨_,_,_,_,_,_⟩ := g
    simp only [State.Fits, afterClaim] at w ⊢
    repeat' apply And.intro
    all_goals omega
  | graduate k =>
    obtain ⟨g,rfl⟩ := (graduate_iff s z k).mp ok
    obtain ⟨_,_,_,_,_,_,_,_,_,_,_,_,_,_,_⟩ := g
    simp only [State.Fits, afterGraduate] at w ⊢
    repeat' apply And.intro
    all_goals omega

-- The source's product invariant applies until graduation. Untracked
-- positions may hold the difference between total supply and this sum.
structure Healthy (s : State) : Prop where
  words : s.Fits
  solvent : Solvent s
  position : bounded s
  phase : s.stage ≤ 2
  fresh : s.stage < 2 → s.poolCoins = 0
  gate : s.stage = 1 → Ready s.sol s.coins
  floor : s.stage < 2 → vs * (vt + supply) ≤ product s

theorem Healthy.balance {s : State} (h : Healthy s) : s.balance ≤ top :=
  h.words.2.2.2.2.2.2.2.1

theorem step_health {s z : State} {a : Action} (h : Healthy s) (ok : step s a = some z) :
    Healthy z ∧ s.stage ≤ z.stage ∧ (z.stage < 2 → product s ≤ product z) := by
  have words := step_words h.words ok
  have pos := h.position
  unfold bounded at pos
  cases a with
  | buy k p m =>
    obtain ⟨room,hb⟩ := (step_buy s z k p m).mp ok
    obtain ⟨_,_,solv,tok,_,_,_,_,_,prod⟩ := buy_conservation room hb
    have gate := (buy_gate room hb).2.2
    obtain ⟨g,rfl⟩ := (buy_iff _ _ _ _ _ room).mp hb
    have old : s.stage = 0 := g.1
    have lt : (afterBuy (funded s p) p).stage < 2 := by
      simp only [afterBuy, funded, old]
      split <;> decide
    have init := h.floor (by omega)
    refine ⟨⟨words,solv,?_,by omega,fun _ => h.fresh (by omega),
      fun e => (graduate_test _ _).mp (gate e),fun _ => Nat.le_trans init prod⟩,
      by omega,fun _ => prod⟩
    unfold bounded
    rw [tok]
    exact pos
  | sell k a m =>
    obtain ⟨_,_,solv,tok,_,_,_,_,_,_,prod⟩ := sell_conservation h.solvent ok
    obtain ⟨g,rfl⟩ := (sell_iff s z k a m).mp ok
    have old : s.stage = 0 := g.1
    refine ⟨⟨words,solv,?_,h.phase,h.fresh,?_,fun e => Nat.le_trans (h.floor e) prod⟩,
      Nat.le_refl _,fun _ => prod⟩
    · unfold bounded
      rw [tok]
      exact pos
    · simp [afterSell, old]
  | claim k =>
    have solv := (claim_exact h.balance h.solvent ok).2.2.2.2.2.2.2.1
    obtain ⟨_,rfl⟩ := (claim_iff s z k h.balance).mp ok
    exact ⟨⟨words,solv,h.position,h.phase,h.fresh,h.gate,h.floor⟩,
      Nat.le_refl _,fun _ => Nat.le_refl _⟩
  | graduate k =>
    obtain ⟨_,_,_,_,_,_,_,_,tok,_,_,_,_,_,_,solv⟩ := graduate_conservation h.solvent ok
    obtain ⟨g,rfl⟩ := (graduate_iff s z k).mp ok
    refine ⟨⟨words,solv,?_,Nat.le_refl _,?_,?_,?_⟩,h.phase,?_⟩
    · simp only [bounded, afterGraduate] at *
      omega
    all_goals simp [afterGraduate]

-- Ghost totals in Nat, accumulated from the instructions and the *pre*
-- state, independently of any observed balance changes. A migration
-- payment to the treasury is not a protocol fee claim.
structure Flow where
  deposits : Nat := 0
  earnedC : Nat := 0
  earnedP : Nat := 0
  paidC : Nat := 0
  paidP : Nat := 0
  migrationCut : Nat := 0
  deriving Repr

def flows (s : State) : Action → Flow
  | .buy _ p _ => { deposits := p, earnedC := creator p, earnedP := protocol p }
  | .sell _ a _ => { earnedC := creator (sold s a), earnedP := protocol (sold s a) }
  | .claim _ => { paidC := s.cf, paidP := s.pf }
  | .graduate _ => { migrationCut := migration - reward }

def plus (f g : Flow) : Flow :=
  ⟨f.deposits + g.deposits, f.earnedC + g.earnedC, f.earnedP + g.earnedP,
   f.paidC + g.paidC, f.paidP + g.paidP, f.migrationCut + g.migrationCut⟩

def money (s : State) :=
  s.balance + s.seller + s.feeWallet + s.treasury + s.poolBalance + s.crank

structure Accounts (s z : State) (f : Flow) : Prop where
  creatorDue : f.paidC + z.cf = s.cf + f.earnedC
  protocolDue : f.paidP + z.pf = s.pf + f.earnedP
  creatorCredit : z.feeWallet = s.feeWallet + f.paidC
  protocolCredit : z.treasury = s.treasury + f.paidP + f.migrationCut
  lamports : money z = money s + f.deposits
  slack : z.balance + debt s = s.balance + debt z
  tokens : z.coins + z.held + z.poolCoins = s.coins + s.held + s.poolCoins
  custody : z.vault + z.poolVault = s.vault + s.poolVault

theorem step_accounts {s z : State} {a : Action} (h : Healthy s)
    (ok : step s a = some z) : Accounts s z (flows s a) := by
  cases a with
  | buy k p m =>
    obtain ⟨room,hb⟩ := (step_buy s z k p m).mp ok
    obtain ⟨_,_,_,tok,_,_,_,_,_,_⟩ := buy_conservation room hb
    obtain ⟨_,rfl⟩ := (buy_iff _ _ _ _ _ room).mp hb
    have f := fees_exact p
    constructor <;> simp only [flows, money, debt, afterBuy, funded] at * <;> omega
  | sell k a m =>
    obtain ⟨bal,d,_,tok,_,_,_,_,_,_,_⟩ := sell_conservation h.solvent ok
    obtain ⟨_,rfl⟩ := (sell_iff s z k a m).mp ok
    constructor <;> simp only [flows, money, debt, afterSell] at * <;> omega
  | claim k =>
    have bal := (claim_exact h.balance h.solvent ok).2.2.1
    obtain ⟨_,rfl⟩ := (claim_iff s z k h.balance).mp ok
    constructor <;> simp only [flows, money, debt, afterClaim] at * <;> omega
  | graduate k =>
    obtain ⟨_,_,bal,d,_,_,_,_,tok,v,_,_,_,_,_,_⟩ := graduate_conservation h.solvent ok
    obtain ⟨g,rfl⟩ := (graduate_iff s z k).mp ok
    have fresh := h.fresh (show s.stage < 2 by rw [g.1]; decide)
    have hr : reward ≤ migration := by decide
    constructor <;> simp only [flows, money, debt, afterGraduate] at * <;> omega

theorem Accounts.trans {s t z : State} {a b : Flow} (h : Accounts s t a)
    (i : Accounts t z b) : Accounts s z (plus a b) := by
  cases h
  cases i
  constructor <;> (try simp only [plus]) <;> omega

def run (s : State) : List Action → Option (State × Flow)
  | [] => some (s, {})
  | a :: rest => do
    let t ← step s a
    let (z,f) ← run t rest
    return (z, plus (flows s a) f)

theorem run_invariants {s z : State} {f : Flow} {actions : List Action}
    (h : Healthy s) (ok : run s actions = some (z,f)) :
    Healthy z ∧ Accounts s z f ∧ s.stage ≤ z.stage ∧
    (z.stage < 2 → product s ≤ product z) := by
  induction actions generalizing s f with
  | nil =>
    simp only [run, Option.some.injEq, Prod.mk.injEq] at ok
    obtain ⟨rfl,rfl⟩ := ok
    exact ⟨h,by constructor <;> simp,Nat.le_refl _,fun _ => Nat.le_refl _⟩
  | cons a rest ih =>
    simp only [run, Option.bind_eq_bind, Option.bind_eq_some_iff, Option.pure_def,
      Option.some.injEq] at ok
    obtain ⟨t,ht,⟨z',g⟩,hz,e⟩ := ok
    simp only [Prod.mk.injEq] at e
    obtain ⟨rfl,rfl⟩ := e
    obtain ⟨mid,st,pst⟩ := step_health h ht
    obtain ⟨last,tail,tz,ptz⟩ := ih mid hz
    exact ⟨last,(step_accounts h ht).trans tail,Nat.le_trans st tz,
      fun lt => Nat.le_trans (pst (Nat.lt_of_le_of_lt tz lt)) (ptz lt)⟩

theorem no_overclaim {s z : State} {f : Flow} {actions : List Action}
    (h : Healthy s) (ok : run s actions = some (z,f)) :
    f.paidC ≤ s.cf + f.earnedC ∧ f.paidP ≤ s.pf + f.earnedP ∧
    z.feeWallet = s.feeWallet + f.paidC ∧
    z.treasury = s.treasury + f.paidP + f.migrationCut := by
  have book := (run_invariants h ok).2.1
  have hc := book.creatorDue
  have hp := book.protocolDue
  exact ⟨by omega,by omega,book.creatorCredit,book.protocolCredit⟩

-- Model the state after launch and opening a position, with funded rent
-- floors and empty recipients. The target is an input, not a constant.
def initial (target : Nat) : State :=
  ⟨0,supply,target,0,0,0,0,rent,0,0,0,supply,0,poolRent,0,0,0⟩

theorem initial_healthy (target : Nat) (word : target ≤ top) :
    Healthy (initial target) := by
  constructor
  · simp only [initial, State.Fits, word, true_and]
    decide
  · simp [initial, Solvent, debt]
  · simp [initial, bounded]
  · simp [initial]
  · simp [initial]
  · simp [initial]
  · simp [initial, product]

theorem full_can_graduate {s : State} (h : Healthy s) (full : s.stage = 1)
    (vault : s.coins ≤ s.vault) (space : s.poolVault + s.coins ≤ top)
    (pool : poolRent ≤ s.poolBalance) (room : s.poolBalance + (s.sol - migration) ≤ top)
    (treasury : s.treasury + (migration - reward) ≤ top) (tip : s.crank + reward ≤ top) :
    graduate s correct = some (afterGraduate s) := by
  exact graduate_enabled s full ((graduate_test _ _).mpr (h.gate full))
    h.solvent vault space pool room treasury tip

-- The two operations share the treasury. Check *combined* capacity:
-- separate tests against the opening balance alone would be insufficient.
theorem claim_graduate_commute (s : State) (h : Healthy s)
    (ready : graduateOK s correct) (due : 0 < s.cf + s.pf)
    (wallet : s.feeWallet + s.cf ≤ top)
    (space : s.treasury + s.pf + (migration - reward) ≤ top) :
    (claimFees s correct >>= fun t => graduate t correct) =
      some (afterClaim (afterGraduate s)) ∧
    (graduate s correct >>= fun t => claimFees t correct) =
      some (afterClaim (afterGraduate s)) := by
  have pay := claim_enabled s h.balance h.solvent due wallet (by omega)
  have move := (graduate_iff s _ correct).mpr ⟨ready, rfl⟩
  rw [pay, move]
  simp only [Option.bind_eq_bind, Option.bind_some]
  constructor
  · apply (graduate_iff _ _ _).mpr
    have funds := h.solvent
    unfold Solvent debt at funds
    obtain ⟨phase,k,l,raised,y,x,pos,cap,v,w,_,floor,room,_,tip⟩ := ready
    refine ⟨⟨phase,k,l,raised,y,x,pos,cap,v,w,?_,floor,room,space,tip⟩,?_⟩
    · simp only [afterClaim]
      omega
    · have balance : s.balance - s.cf - s.pf - s.sol = s.balance - s.sol - s.cf - s.pf :=
        by omega
      have treasury : s.treasury + s.pf + (migration - reward) =
          s.treasury + (migration - reward) + s.pf := by omega
      simp only [afterGraduate, afterClaim, balance, treasury]
  · have next := (step_health (a := .graduate correct) h move).1
    apply claim_enabled _ next.balance next.solvent due wallet
    simp only [afterGraduate]
    omega

theorem closed_to_trades (s : State) (closed : s.stage ≠ 0) (k : Keys) (a m : Nat) :
    buy s k a m = none ∧ sell s k a m = none := by
  simp [buy, sell, check, closed]

-- Kernel-computed witnesses. At 199 the sole unit goes to the protocol;
-- at 200 one goes to each beneficiary. A separate trace reaches stage 2
-- and can still pay out the accrued fees after graduation.
theorem split_boundary :
    let s := initial 85000000000
    let trade := fun n => step s (.buy correct n 0)
    (trade 199).map (fun z => (z.cf,z.pf)) = some (0,1) ∧
    (trade 200).map (fun z => (z.cf,z.pf)) = some (1,1) := by decide

theorem closing_trace :
    let actions := [Action.buy correct 86000000000 1, .graduate correct, .claim correct]
    (run (initial 85000000000) actions).map
      (fun (z,f) => (z.stage,z.balance,z.cf,z.pf,f.paidC,f.paidP)) =
      some (2,rent,0,0,430000000,430000000) := by decide

#print axioms check_bind
#print axioms add_bind
#print axioms sub_bind
#print axioms muldiv_iff
#print axioms muldiv_bind
#print axioms send_bind
#print axioms fees_exact
#print axioms graduate_test
#print axioms claim_iff
#print axioms sell_iff
#print axioms graduate_iff
#print axioms accept_true
#print axioms buy_iff
#print axioms floor_product
#print axioms buy_product
#print axioms sell_product
#print axioms buy_conservation
#print axioms sell_conservation
#print axioms claim_exact
#print axioms claim_enabled
#print axioms buy_gate
#print axioms graduate_enabled
#print axioms graduate_conservation
#print axioms step_buy
#print axioms step_words
#print axioms Healthy.balance
#print axioms step_health
#print axioms step_accounts
#print axioms Accounts.trans
#print axioms run_invariants
#print axioms no_overclaim
#print axioms initial_healthy
#print axioms full_can_graduate
#print axioms claim_graduate_commute
#print axioms closed_to_trades
#print axioms split_boundary
#print axioms closing_trace
end Crust.Launchpad
