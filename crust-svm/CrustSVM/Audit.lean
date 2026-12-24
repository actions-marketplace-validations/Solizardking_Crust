import CrustSVM.Command

/-! # Axiom audit

The build fails if a trusted theorem starts depending on anything beyond Lean's three standard
axioms; in particular on `sorryAx` or on `Lean.ofReduceBool` (`native_decide`). -/

/-- info: 'CrustSVM.check_sound' depends on axioms: [propext, Classical.choice, Quot.sound] -/
#guard_msgs in #print axioms CrustSVM.check_sound

/-- info: 'CrustSVM.verified_on_chain' depends on axioms: [propext, Classical.choice, Quot.sound] -/
#guard_msgs in #print axioms CrustSVM.verified_on_chain

/-- info: 'CrustSVM.obligation_of_wp' depends on axioms: [propext, Classical.choice, Quot.sound] -/
#guard_msgs in #print axioms CrustSVM.obligation_of_wp
