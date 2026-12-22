-- Model of an SVM hybrid authorization policy: Ed25519 (the account key) and
-- ML-DSA-44 must both verify over the same scoped intent, with no escape hatch.
-- Abstract policy model: no cryptographic algorithm, no compiler theorem, and
-- nothing about deployed bytecode. Core Lean only; checked with `lean SvmHybrid.lean`.
-- The ideas follow PqShield.lean at the root of this repository.
namespace Crust.SvmHybrid

inductive Mode where
  | fixture | live
  deriving DecidableEq

/-- Enrollment suites. There is deliberately no PQ-only and no classical-only
    constructor: an account is enrolled hybrid, or it is not supported. -/
inductive Suite where
  | hybrid | unsupported
  deriving DecidableEq

/-- What a signature is bound to on the SVM side: cluster (genesis), program,
    the authority account and the registry epoch. -/
structure Scope where
  cluster : String
  programId : String
  authority : String
  epoch : Nat
  deriving DecidableEq

/-- Results of the two detached verifiers over the exact intent bytes. -/
structure Evidence where
  pqValid : Bool
  edPresent : Bool
  edValid : Bool

def accepts (mode : Mode) (suite : Suite) (enrolled expected : Scope) (e : Evidence) : Prop :=
  mode = .fixture ∧ suite = .hybrid ∧ enrolled = expected ∧
    e.pqValid = true ∧ e.edPresent = true ∧ e.edValid = true

theorem requires_pq {m s a b e} (h : accepts m s a b e) : e.pqValid = true :=
  h.2.2.2.1

theorem requires_ed25519 {m s a b e} (h : accepts m s a b e) :
    e.edPresent = true ∧ e.edValid = true :=
  ⟨h.2.2.2.2.1, h.2.2.2.2.2⟩

theorem requires_scope {m s a b e} (h : accepts m s a b e) : a = b :=
  h.2.2.1

theorem live_rejected {s a b e} : ¬ accepts .live s a b e := by
  intro h
  cases h.1

theorem unsupported_rejected {m a b e} : ¬ accepts m .unsupported a b e := by
  intro h
  cases h.2.1

/-- No escape hatch: a valid ML-DSA-44 signature without an Ed25519 signature is refused. -/
theorem no_pq_only {m s a b} (pq ed : Bool) : ¬ accepts m s a b ⟨pq, false, ed⟩ := by
  intro h
  cases h.2.2.2.2.1

/-- No escape hatch the other way: Ed25519 alone is refused. -/
theorem no_classical_only {m s a b} (present valid : Bool) :
    ¬ accepts m s a b ⟨false, present, valid⟩ := by
  intro h
  cases h.2.2.2.1

/-- The arithmetic of `program.crust` on 0/1 flags, over Nat. That the sBPF bytes
    compute this function is executable evidence, not part of this file. -/
def gate (f s p e v : Nat) : Nat := f * s * (p * e) * v

theorem gate_one_iff (f s p e v : Bool) :
    gate f.toNat s.toNat p.toNat e.toNat v.toNat = 1 ↔
      (f = true ∧ s = true ∧ p = true ∧ e = true ∧ v = true) := by
  cases f <;> cases s <;> cases p <;> cases e <;> cases v <;> decide

end Crust.SvmHybrid
