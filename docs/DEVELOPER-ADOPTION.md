# Crust developer adoption

## Product promise

Make it easy to write a rule, build a small Solana program and understand exactly what evidence has been produced. Developer retention is more important than new benchmark claims.

Baseline: [Crust snapshot 56734cc](https://github.com/Solizardking/Crust/tree/56734ccbfc5083abf733a2eb86b3b82eff796ec0). Existing CLI, IDE, ABI and CI capabilities are linked below. Everything listed as a target is proposed, not measured.

| Milestone | Deliverable | Acceptance gate |
| --- | --- | --- |
| First five minutes | [Counter walkthrough](FIRST-PROGRAM.md), first-run feedback | 5 unaffiliated developers each complete a source check without assistance; record environment, time and blockers |
| Existing toolchains | [ABI import/export](anchor-idl.md), [generated clients](client-gen.md), Rootbit conformance | Independent peer receipts on pinned public fixtures; runtime results tracked separately |
| Stable language | Versioned grammar, documented unsupported constructs, compatibility policy | Published supported subset and repeatable migration examples; no silent semantics changes |
| Evidence by default | A readable receipt attached to each supported example and CI run | Exact source/artifact revision, check type, scope, verification outcome and assumptions; unknown never presented as passed |
| Studio | One guided path to open a harmless example, inspect source, build locally and inspect evidence | Browser accessibility checks, clean session, explicit runtime availability, no secrets or arbitrary remote execution |
| Community | [Conformance Hub](../conformance/README.md), contributor guidance | At least three independent participants and documented feedback resolved |
| External review | Independent review and reproducibility record | Review before making stronger claims or considering live deployment; no real-value use in this preview |

## Metrics

Measure first source check and first artifact result separately; measure median time, completion rate, returning developers and most common friction points. Start with volunteer opt-in feedback and aggregate counts; no tracking script, personal information collection or telemetry by default. Targets: five-minute first check when prerequisites are present; 80% completion among the first five independent testers; track week-two return rate before setting a target. Do not count repeated CI runs as individual users.

## Release boundaries

Preserve the authoritative [evaluation license](../EVALUATION-LICENSE.md) and [contribution rules](../CONTRIBUTING.md). Clarify any discrepancy across websites, repositories and release packages with the copyright holder before promoting adoption. A successful check, benchmark or proof on a model is not independent security review or permission for production use.

No live deployment, wallet, key, fund movement, or autonomous execution is needed for the first-program work. Start with harmless arithmetic and bounded local examples. 
