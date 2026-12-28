# Replay template — reusable GOV/evidence Lean replay harness

**TEMPLATE — not a replay.** This directory is a skeleton to copy when a
GOV/evidence slot needs an independent replay of a pinned Lean model. It
contains no results: no slot has been replayed with this template yet, and
nothing here is evidence for any claim. An instantiated copy becomes evidence
only after it is filled in, run, and committed with its own observed
`results.json` and `logs/`.

## Origin

This template is factored out of the GOV-01 replay that landed in
[PR #852](https://github.com/Solizardking/Crust/pull/852) at
`research/gov-01-lean-replay/` (issue
[#822](https://github.com/Solizardking/Crust/issues/822), contributor
@GalleylaCryptoCurrancy): an independent, offline, two-clean-runs replay of
the fictional Percolator governance advisory model pinned in
`Solizardking/percolator-crust` PR #41. That directory is the worked example
for everything in this template — read it alongside this README. Future
GOV/evidence slots should not each reinvent its pin / hash / axiom / receipt
machinery.

## When to use it

Use this template when a slot's deliverable is an **independent replay**: a
second party re-running a pinned claim — Lean model, fixture set, theorem /
axiom profile — from the exact pinned sources, and recording machine-readable
verdicts. Typical triggers:

- a GOV slot asking for independent confirmation of a governance model's
  theorems and fixtures;
- an evidence slot whose source claims rest on one author's own run;
- any research delivery where "trust me, it passed" needs to become
  "here is the pin, the hashes, two clean runs, and the kernel check".

Do not use it for work that is not a replay of pinned sources (new models,
benchmarks, deployments) — those have their own evidence shapes.

## Canonical evidence path — one layout, no forks

Every replay evidence package lives at exactly one path:

```
research/<slot>-<topic>/
```

i.e. top level of `research/`, named by the lowercase slot id plus a short
topic slug — `research/gov-01-lean-replay/` is the canonical example.

This convention exists because it was violated once already: the duplicate
GOV-01 submission in
[PR #854](https://github.com/Solizardking/Crust/pull/854) placed the same
replay under `research/governance/gov-01-lean-replay/` and was **closed
unmerged**. Two layouts for one evidence package invite drift between the
copies and double-counting in reviews. One slot delivery, one directory, one
canonical path; if a path needs to move, move it in a dedicated PR that
updates every reference in the same commit.

## Claim ceiling — model-level only

A replay built from this template verifies the **abstract Lean model at the
pin**, and nothing else:

- It is **not** evidence about any deployed program, compiled bytecode,
  on-chain state, wallet, escrow, multisig account, or live system.
- `leanchecker` passing gives kernel-level assurance for the theorem
  statements **as written**; it does not show the statements capture any real
  policy.
- Fixture counts are exhaustive only over the model's own (usually fictional)
  input domain.
- CU figures, performance numbers, and runtime behaviour are out of scope
  unless separately measured on a compiled program — never infer them from a
  replay.

Every instantiated README must carry a Limitations section stating this
ceiling for its specific subject, as the GOV-01 README does.

## The two-clean-runs protocol

The harness (`replay.py`) performs, in order, and fails closed on any
mismatch:

1. **Pin check** — the source checkout's `HEAD` equals the pinned commit
   (when `.git` is present).
2. **Hash check** — SHA-256 of every pinned source file equals the value
   recorded in `PINS.md` / the harness `CONFIG`.
3. **Toolchain check** — the Lean version string matches the pinned release
   (version and commit).
4. **Forbidden-token scan** — no `sorry`, `admit`, `native_decide`, or
   `unsafe` in any pinned source.
5. **Run 1** — sources copied to a fresh clean directory; each build step
   executed; logs written to `logs/`.
6. **Run 2** — the same, in a second fresh clean directory.
7. **Kernel check** — `leanchecker` over the compiled modules, both runs,
   exit 0 with no output.
8. **Byte-identity** — the two runs' logs must be byte-identical.
9. **Axiom audit** — `#print axioms` output for every named theorem compared
   against the expected profile in `AXIOMS.md`; `sorryAx` anywhere is a
   failure.
10. **Oracle cross-check** (when the model has computable fixtures) — an
    independent re-implementation (in GOV-01, a Python truth table) agrees
    with the Lean `#eval` results on every case.
11. **Negative controls** — deliberate tampering must make the run fail;
    see `TAMPER.md`.
12. **Receipt** — `results.json` written next to the harness (fields in
    `RECEIPT.md`); exit code 0 **iff** every check passes.

## Files in this template

| File | Purpose |
|---|---|
| `README.md` | This file: purpose, path convention, claim ceiling, protocol. |
| `PINS.md` | Pin manifest template (repo, commit, per-file SHA-256, toolchain) with the GOV-01 worked example. |
| `replay.py` | Stdlib-only harness skeleton: fill in the `CONFIG` block, adapt build steps / oracle / negative controls, run. Refuses to run (exit 2) while placeholders or the template marker remain. |
| `AXIOMS.md` | Axiom-audit table template with the GOV-01 worked example. |
| `TAMPER.md` | Negative-control protocol and table template with the GOV-01 worked example. |
| `RECEIPT.md` | Field-by-field documentation of the `results.json` receipt, following the GOV-01 receipt. |
| `results.template.json` | Fill-in receipt skeleton mirroring the GOV-01 `results.json` shape. Marked `"template": true`; it is not a result. |

## How to instantiate for a new slot

1. Copy this directory to the canonical path:
   `research/<slot>-<topic>/` (e.g. `research/gov-07-lean-replay/`).
2. Leave `results.template.json` separate. Let the harness write `results.json` only after a real run; an existing template-marked or incomplete receipt is refused.
3. Fill in `PINS.md` from the actual source you are replaying: repo URL, PR
   if any, the exact commit SHA, SHA-256 of each pinned file (computed by
   you, from the pinned checkout), and the toolchain version + commit.
4. Fill in the `CONFIG` block at the top of `replay.py` with the same values,
   include the exact Lean toolchain tag and separate version and exact toolchain commit markers, adapt the build steps to the pinned sources, adapt or disable the oracle,
   set `CONFIG.template` explicitly to `False`, and supply at least one meaningful semantic control per `TAMPER.md`.
5. Fill in the expected axiom profile in `AXIOMS.md` from the source's own
   claims (the replay then *verifies* it; it does not take it on trust).
6. Run the harness offline. Inspect every log yourself before committing
   anything.
7. Replace the copied README with the slot's own report, following the
   GOV-01 README's shape: problem, solution, pins, observed results (two
   clean runs), axiom table, fixture confirmation, boundary review where
   relevant, **limitations**, licensing and disclosure. Report only values
   you observed in your run.
8. Commit with a DCO `Signed-off-by` line, including an AI-assistance
   disclosure in the README if AI assistance was used, as GOV-01 does.

## Licensing and disclosure

The GOV-01 package this template is factored from is contributed under the
Crust repository's existing terms with a DCO `Signed-off-by` on the commit,
and quotes only hashes and short statement summaries from its pinned
(Apache-2.0) source. Instantiations should do the same: pin and hash source,
do not copy it in.

## Independent review improvements

Thanks to [@GalleylaCryptoCurrancy](https://github.com/GalleylaCryptoCurrancy) for the GOV-01 foundation and the [template review](https://github.com/Solizardking/Crust/pull/857#issuecomment-8124141140): explicit template rejection, separate nondeterministic run metadata, and a required ordinary mathematical model control. The reviewer checklist now refuses absent checks.

Thanks again to @GalleylaCryptoCurrancy for the [exact-head independent review](https://github.com/Solizardking/Crust/pull/857#issuecomment-8124382672), including the embedded placeholder and receipt skeleton corrections.
