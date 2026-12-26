/-
  PL-03 (Crust issue #471): Market liveness and keeper assumptions —
  a small abstract model with machine-checked statements.

  Context: aeyakovenko/percolator-lean issue #476 asks for an explicit
  `PracticalMarket` predicate so liveness / keeper-fee promises can be
  stated without restricting permissionless market creation.

  Scope: fully abstract and synthetic. No live markets, no production
  parameters, no wallet/keys/transactions, no production economics advice.
  All quantities are plain natural numbers in fictitious units:
    - slots          : oracle age / staleness measured in slots
    - bps            : basis points, denominator BPS_DEN = 10_000
    - price / piece  : fictitious integer units (atoms)

  This file uses only Lean 4 core (no Mathlib), so it can be checked with
  a bare `lean PracticalMarket.lean` on the repo-pinned Lean 4.36.0.
-/

namespace Pl03

/-- Basis-point denominator. -/
def BPS_DEN : Nat := 10000

/-- Oracle step budget: how far the mark may move in one crank, in price
    units, when the allowed step is `stepBps` basis points of `mark`.
    Floor division is the whole point: a small mark can round to 0. -/
def budget (mark stepBps : Nat) : Nat :=
  mark * stepBps / BPS_DEN

/-- Keeper (takeover) fee for a piece of size `piece`, as a bps share.
    Floor division again: tiny pieces can pay exactly 0. -/
def keeperFee (piece liqFeeBps mmBps : Nat) : Nat :=
  piece * liqFeeBps / mmBps

/-- Wind-down becomes callable once the oracle age exceeds staleness. -/
def windDownEnabled (age maxStaleness : Nat) : Prop :=
  maxStaleness < age

/-- Abstract market parameters (fictitious units). -/
structure Params where
  maxStaleness : Nat  -- slots
  markPrice    : Nat  -- fictitious price units
  maxMoveBps   : Nat  -- bps per crank
  minMm        : Nat  -- smallest full-lock piece, fictitious atoms
  liqFeeBps    : Nat  -- liquidation/keeper fee share, bps
  mmBps        : Nat  -- denominator share for the keeper fee, bps
  minKeeperFee : Nat  -- promised positive fee floor, fictitious atoms

/-- The `PracticalMarket` predicate proposed in percolator-lean#476,
    transcribed into this abstract model. Permissionless creation is
    untouched: this predicate only *labels* parameter sets for which the
    liveness / keeper promises below are provable. -/
def PracticalMarket (p : Params) : Prop :=
  32 ≤ p.maxStaleness ∧
  2 ≤ p.maxMoveBps ∧
  20000 ≤ p.markPrice * p.maxMoveBps ∧
  0 < p.minKeeperFee ∧
  p.minKeeperFee ≤ keeperFee p.minMm p.liqFeeBps p.mmBps ∧
  0 < p.mmBps

/-! ## 1. No forced wind-down while the oracle is fresh -/

/-- If the oracle age never exceeds `maxStaleness` (an honest keeper
    cranks at least once every `maxStaleness` slots), wind-down is
    never enabled. -/
theorem no_winddown_of_fresh {age maxStaleness : Nat}
    (h : age ≤ maxStaleness) : ¬ windDownEnabled age maxStaleness :=
  Nat.not_lt.mpr h

/-- Censorship-window form: starting from a fresh crank (age 0), even
    `K` consecutive censored slots cannot enable wind-down when
    `K ≤ maxStaleness`. With the proposed `32 ≤ maxStaleness`, any
    `K = 4` leader window is absorbed with room to spare. -/
theorem no_winddown_after_censorship {K maxStaleness : Nat}
    (h : K ≤ maxStaleness) : ¬ windDownEnabled K maxStaleness :=
  Nat.not_lt.mpr h

theorem practical_absorbs_K4 {p : Params} (hp : PracticalMarket p) :
    ¬ windDownEnabled 4 p.maxStaleness :=
  no_winddown_after_censorship (Nat.le_trans (by decide) hp.1)

/-! ## 2. Non-stalling oracle step (positive budget) -/

/-- Sufficient condition, stated at the level of the actual step used:
    if `mark * stepBps` reaches one full bps denominator, the floored
    budget is at least 1 price unit, so a differing oracle update moves
    the mark instead of stalling on rounding. -/
theorem budget_pos {mark stepBps : Nat}
    (h : BPS_DEN ≤ mark * stepBps) : 0 < budget mark stepBps :=
  Nat.div_pos h (by decide)

/-- Full-step form: under `PracticalMarket`, a full `maxMoveBps` step
    always has budget ≥ 2 (since `20000 ≤ mark * maxMoveBps`). -/
theorem budget_full_step_ge_two {p : Params} (hp : PracticalMarket p) :
    2 ≤ budget p.markPrice p.maxMoveBps := by
  unfold budget BPS_DEN
  exact (Nat.le_div_iff_mul_le (by decide)).mpr (by
    calc 2 * 10000 = 20000 := by decide
    _ ≤ p.markPrice * p.maxMoveBps := hp.2.2.1)

/-- Half-step caveat (see report): the bound `20000 ≤ mark * maxMoveBps`
    alone does NOT guarantee a positive budget for a floored half-step
    `maxMoveBps / 2` when `maxMoveBps` is odd. Synthetic witness:
    mark = 6667, maxMoveBps = 3 satisfies 20000 ≤ 6667 * 3 = 20001,
    yet budget 6667 (3 / 2) = budget 6667 1 = 0.
    Whether this matters depends on how the real protocol defines a
    consecutive-slot half-step; in this abstract model the safe
    sufficient condition is `budget_pos` applied to the actual step. -/
example : 20000 ≤ 6667 * 3 ∧ budget 6667 (3 / 2) = 0 := by decide

/-- Even-step form: if `maxMoveBps = 2 * stepBps`, the proposed bound
    does imply the half-step budget is positive. -/
theorem budget_half_step_pos_of_even {mark stepBps : Nat}
    (h : 20000 ≤ mark * (2 * stepBps)) : 0 < budget mark stepBps := by
  apply budget_pos
  unfold BPS_DEN
  have h' : mark * (2 * stepBps) = 2 * (mark * stepBps) := by
    rw [← Nat.mul_assoc, Nat.mul_comm mark 2, Nat.mul_assoc]
  omega

/-! ## 3. Positive keeper-fee floor -/

/-- The keeper fee is monotone in piece size. -/
theorem keeperFee_mono {a b liqFeeBps mmBps : Nat} (h : a ≤ b) :
    keeperFee a liqFeeBps mmBps ≤ keeperFee b liqFeeBps mmBps :=
  Nat.div_le_div_right (Nat.mul_le_mul_right liqFeeBps h)

/-- Fee floor: under `PracticalMarket`, every piece at or above
    `minMm` pays at least `minKeeperFee > 0`. -/
theorem keeper_fee_floor {p : Params} (hp : PracticalMarket p)
    {piece : Nat} (h : p.minMm ≤ piece) :
    p.minKeeperFee ≤ keeperFee piece p.liqFeeBps p.mmBps :=
  Nat.le_trans hp.2.2.2.2.1 (keeperFee_mono h)

theorem keeper_fee_positive {p : Params} (hp : PracticalMarket p)
    {piece : Nat} (h : p.minMm ≤ piece) :
    0 < keeperFee piece p.liqFeeBps p.mmBps :=
  Nat.lt_of_lt_of_le hp.2.2.2.1 (keeper_fee_floor hp h)

/-! ## Degenerate parameters the predicate excludes (synthetic witnesses) -/

/-- maxStaleness = 1: a 2-slot oracle gap already enables wind-down. -/
example : windDownEnabled 2 1 := Nat.one_lt_two

/-- Cheap mark: budget rounds to 0, price movement stalls. -/
example : budget 100 1 = 0 := by decide

/-- Tiny piece: keeper fee rounds to 0. -/
example : keeperFee 1 1 10000 = 0 := by decide

/-- A concrete synthetic parameter set satisfying the predicate,
    so the predicate is inhabited (not vacuous). -/
def exampleParams : Params where
  maxStaleness := 32
  markPrice := 10000
  maxMoveBps := 2
  minMm := 1000000
  liqFeeBps := 50
  mmBps := 1000
  minKeeperFee := 1000

example : PracticalMarket exampleParams := by
  unfold PracticalMarket exampleParams keeperFee
  decide

end Pl03
