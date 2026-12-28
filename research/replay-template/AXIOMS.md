# Axiom audit — template

A replay does not take a model's axiom profile on trust. For every named
theorem the source claims, the harness extracts the axioms the proof actually
depends on (from `#print axioms` output in the build logs) and compares them
against the expected profile recorded here **before** the run.

## Rules

- The allowed axiom set is a subset of:
  `propext`, `Quot.sound`, `Classical.choice`.
  These are Lean's standard, kernel-accepted axioms; a theorem depending
  only on them (or on none) is as strong as the kernel check behind it.
- **`sorryAx` anywhere is an automatic failure** — it means a `sorry`
  (admitted, unproved goal) is inside the proof, whatever the source claims.
  Any axiom outside the allowed set is likewise a failure and must be
  reported, not silently accepted.
- The expected profile is per-theorem: record exactly which axioms each
  theorem is *claimed* to use. "Matches claim" means observed == expected,
  not merely "observed is small".
- The allowed set is a ceiling, not a requirement: a theorem using no axioms
  at all is the strongest outcome, and using fewer axioms than expected is a
  (favourable) mismatch to report, not to hide.

## Fill-in template

| Theorem | Statement (short) | Axioms expected | Axioms observed | Matches claim |
|---|---|---|---|---|
| `<theorem_name>` | `<one-line statement>` | `<none / propext / …>` | *(filled by the replay)* | *(filled by the replay)* |

The instantiated `results.json` records the same comparison under
`checks.theorem_axioms` (`observed` vs `expected`) and per-theorem under
`theorems.<name>.axioms`.

## Worked example — GOV-01 (from the merged `research/gov-01-lean-replay/`)

All six observed profiles matched the claim; no `Classical.choice` and no
`sorryAx` anywhere in that replay.

| Theorem | Statement (short) | Axioms observed | Matches claim |
|---|---|---|---|
| `yesCount_bounded` | `yesCount b ≤ 3` | none | yes |
| `ready_requires_endorsement` | ready ⇒ endorsed | `propext` | yes |
| `ready_requires_review_window` | ready ⇒ `reviewAfter ≤ now` | `propext` | yes |
| `withdrawn_not_ready` | withdrawn ⇒ not ready | `propext` | yes |
| `single_yes_not_endorsed` | `yesCount ≤ 1` ⇒ not endorsed | `propext`, `Quot.sound` | yes |
| `ready_iff_display` | display status ready ⇔ `reviewReady` | `propext`, `Quot.sound` | yes |

The first five are the `Governance.lean` theorems; the sixth,
`ready_iff_display`, is the universal display-status equivalence in
`Review.lean`.
