# Crust independent equality checker (research M0)

This is a deliberately tiny experiment in independently checking natural-number polynomial identities. It is not a general-purpose proof kernel or replacement for Lean. It is not integrated with Crust acceptance, authorization, compiler certification, or deployed systems.

The JSON format declares two expressions using nonnegative integer constants, names, addition, and multiplication. Comparing canonical polynomial normal forms decides equality for the supported fragment. The checker bounds expression size, degree, coefficients and terms and reports unsupported or not-established separately.

Example:

    {"schema":"crust/nat-poly-equality/v1","left":["+","x",0],"right":"x"}

Run from the repository root:

    python -m conformance.nat_equality.check example.json
    python -m unittest conformance.nat_equality.test_check

Local tests passed four groups: standard identities, false identities, unsupported syntax, 256 deterministic constant identities and their 256 false controls. The checker implementation has not been formally verified; Lean was not available for independent parity in this local run.

Next research gates: define the exact expression semantics in Lean; prove normalization soundness for that mathematical model; independently check implementation correspondence; compare accepted/rejected ordinary synthetic goals with Lean; maintain explicit evidence categories. Only after that consider broader proof formats. No claim about code, memory safety, authorization or machine execution follows from this result.

## M1 mathematical expansion candidate

`Expansion.lean` defines an independent mathematical expression evaluator and a list-of-monomials expansion. It states soundness of expansion and equality when the expanded lists match. The dedicated CI job must pass before any kernel-check claim. This is **not** the canonical sorting/combining theorem for the Python implementation. Canonicalization, implementation correspondence, and independent receipt comparison remain separate research tasks.

## M2A: combining like terms

Adds a mathematical model for merging coefficients of terms with exactly identical variable lists, and statements that combination preserves evaluation and equality of combined expansions implies mathematical equality. CI must check the statements. This is not yet variable sorting or complete canonicalization, and it does not establish Python correspondence. Bound this research to polynomials over natural numbers.
