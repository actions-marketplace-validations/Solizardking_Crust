# Tamper controls — negative controls every replay must ship

A harness that cannot fail is not evidence. Every instantiated replay must
include **negative controls**: deliberate mutations of the pinned material
that a correct harness must reject. Each control is run by `replay.py`
itself, its log is kept under `logs/negative-<name>.log`, and the receipt
records it as `checks.negative_control_<name>` with `"pass": true` meaning
**the tampered input was rejected** (nonzero exit). A control that passes
the build is a failed control — and therefore a failed replay, however green
everything else looks.

## Control classes

Every instantiated fictional mathematical model must include at least one substantive semantic check with its class explicitly recorded; the harness rejects configurations without one. Add an expectation check where applicable. Hash or receipt integrity checks alone are insufficient. Thanks to @GalleylaCryptoCurrancy for this review recommendation.

1. **Semantic mutation** — change a load-bearing constant or condition in a
   pinned source (a threshold, a bound, a comparison). The build must fail:
   downstream theorems/examples that depended on the original value no
   longer check.
2. **Expectation mutation** — flip an expected result (an example's stated
   outcome, a fixture's expected value). The build must fail: the model's
   own stated expectations are part of what is being verified, and a
   harness that accepts a flipped expectation is not checking them.
3. **Pin/hash mutation** — alter a pinned file without updating `PINS.md`
   (or alter the recorded hash). The harness must stop at the hash check,
   before any build step runs.
4. **Receipt mutation** (where a separate receipt checker exists) — alter a
   recorded value in `results.json`; the checker must flag the mismatch
   against the logs.

## Rules

- Mutations are applied to a **temporary copy** of the pinned sources, never
  to the checkout and never to the committed evidence.
- Each control names the exact `old` → `new` text it rewrites (see
  `CONFIG["negative_controls"]` in `replay.py`) and asserts the anchor text
  exists before replacing it — a control that silently rewrites nothing is
  itself a failure.
- Report controls with their observed exit codes. "Tamper must fail, and
  does" is a claim that requires the log, like any other.

## Fill-in template

| Control | Class | Mutation (`old` → `new`) | Expected | Observed exit |
|---|---|---|---|---|
| `<control_name>` | semantic / expectation / pin / receipt | `<exact text>` → `<exact text>` | build/check rejects | *(filled by the replay)* |

## Worked example — GOV-01 (from the merged `research/gov-01-lean-replay/`)

Both controls are semantic/expectation mutations of `Governance.lean`,
replayed on a temp copy; logs in that package's `logs/negative-*.log`.

| Control | Class | Mutation | Observed |
|---|---|---|---|
| `threshold_2_to_3` | semantic | endorsement threshold `2 ≤ yesCount b` → `3 ≤ yesCount b` | Lean exit 1 — rejected |
| `example_flipped` | expectation | `example : reviewReady sample 10 = true` → `= false` | Lean exit 1 — rejected |
