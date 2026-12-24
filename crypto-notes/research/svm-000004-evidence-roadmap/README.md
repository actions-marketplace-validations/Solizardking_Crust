# Candidate svm-000004: From research claims to independent evidence

This is a research roadmap, not yet a submitted SVM note. It does not satisfy the spec/receipt gate until a new mathematical obligation has actually been checked. It makes no new cryptographic or executable correctness claim. No implementation, custody, signing, or deployment changes are included.

## Baseline

The [evidence index](evidence-index.json) is a static snapshot of the existing evidence as of December 22, 2026 (ET). Entries refer to source records, not an independent replay; every entry is pending independent review. A digest identifies bytes, not their correctness. The first three notes remain the source of truth. The Crust M2A mathematical model is a separate experiment and is not a certificate for any SVM program.

| Workstream | Recorded evidence | Gate still open |
| --- | --- | --- |
| SVM 000001 | 4 model obligations; key commitment registry | Independent specification and deployment provenance review |
| SVM 000002 | 20 model obligations; cost models | Independent replay; runtime and standards review |
| SVM 000003 | 6 model obligations; 15 local program and 1 client test | Independent review, build reproducibility, executable correspondence |
| Crust #188 | Local registry-linked authorization experiment | Scope and independent review; no production claim |
| Readiness challenges | 10/10 historical board result | Independent receipt reconciliation |
| Crust proof engine | Separate bounded natural-polynomial model | Implementation correspondence |

## Milestone gates

1. **Evidence catalog**: pin source revision and artifact digests; separate model, implementation, execution and review. Link only public evidence; redact credentials and keep sensitive material private.
2. **Independent reproduction**: a reviewer with no author-side access records toolchain versions, source revisions and exact output digests. Review only in a controlled test environment. A missing or differing result stays unresolved.
3. **Specification review**: document assumptions, unsupported behavior and exact statement scope. Require reviewed evidence before any stronger claim. Distinguish source model and emitted binary; a model proof never implies executable correctness.
4. **Standards and governance**: review scheme/version compatibility, implementation provenance, operational key lifecycle, software upgrade governance and dependency review. Track standards status from authoritative references; no claim of certification.
5. **Public learning demonstration**: read-only evidence viewer first. Synthetic examples only, no real assets, external signing, private keys or live authority changes. Publication needs separate review; a security assessment is not an invitation to test live targets.
6. **Funding and independent review**: fund external replication, formal-methods review and documentation. No partner, audit, grant or release claim until verified.

## Review record

Record reviewer identity (with consent), date, exact revision, artifact digest, claim scope, result, and unresolved assumptions. Distinct decisions: reproduced, not reproduced, not assessed. A passing test or matching hash must not mark a proof or an audit as passed. Preserve disagreements. No release decision is derived automatically from this index.

The SVM lab remains independent research, not an official Anthropic, Solana or Anza program. Do not move real funds or claim quantum readiness on the strength of this roadmap.
