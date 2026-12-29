# CV-EVID-01 — Independent validator qualification evidence review

**Review date:** 2026-12-29 (UTC)
**Assignment:** [CV-EVID-01 / Issue #1108](https://github.com/Solizardking/Crust/issues/1108)
**Review base:** `main` at `6b67a5e8ffbbbf75a42d8e8f9954c772b0ff8089`
**Disposition:** documentary review completed; the underlying validator/runtime is **not qualified**.

## Executive conclusion

The pinned CV-15 and CV-16 documents contain meaningful, bounded local research evidence. The reported counts and receipt arithmetic reconcile with the checked-in source definitions. They do **not** establish a complete Solana-compatible runtime, independent full-bank-hash parity, durable crash recovery, consensus, or validator voting readiness.

| Question | Review result |
|---|---|
| Do the source pins and cited commit objects resolve? | **Yes** for the listed Git commits and source files. |
| Do CV-15 aggregate counts and CV-16 receipt totals reconcile? | **Yes**; see [RECEIPT-AUDIT.md](RECEIPT-AUDIT.md). |
| Are CV-15 results broad runtime qualification? | **No**; they are bounded fixtures with a reference-supplied initial snapshot. |
| Is the final CV-16 execution receipt independently reproduced? | **No**; the final receipt labels the evidence author-run and not independently reviewed. |
| Is the final CV-16 receipt cross-platform? | **No**; the final aggregate receipt is Linux x86-64. Earlier macOS/Linux ARM64 results cover narrower bitwise/shift slices. |
| Are complete runtime, consensus, voting, or deployment gates passed? | **No**; the pinned receipts explicitly keep these false or unqualified. |

## Scope and pinned inputs

This report addresses only the documentation/evidence-qualification scope granted in #1108. It reviews the following stacked, still-unmerged research PR heads:

- [PR #1095 — CV-15 authenticated bank/state evidence](https://github.com/Solizardking/Crust/pull/1095), head `f5a06ba4368aa49a00d510089b070dbb221f71d5`.
- [PR #1098 — CV-16 runtime coverage inventory](https://github.com/Solizardking/Crust/pull/1098), head `c8373e641a1f8db829e27362876f65a717ab92da`.
- [PR #1100 — CV-16 ordinary SBPF v3 instruction coverage](https://github.com/Solizardking/Crust/pull/1100), head `27bd773fd7e5c0a59acfe9a7e8160765686114cd`.

The chain is stacked: #1098 is based on the #1095 head, and #1100 is based on the #1098 head. These PRs were observed as open drafts, not merged into `main`, at the review snapshot. Exact path pins, Git blob IDs and SHA-256 digests are recorded in [SOURCE-PINS.json](SOURCE-PINS.json).

The pinned references are Agave `4.5.2` and `solana-sbpf 0.27.0` for SBPF v3 verifier comparisons. The full CV-15 baseline and final CV-16 receipt are not interchangeable: the latter is a later Linux x86-64 receipt layered on top of the frozen CV-15 baseline.

## What was independently checked in this review

1. Retrieved the exact public PR heads and inspected the committed Markdown, JSON receipts, source definitions, test source, Cargo manifest and Cargo lockfile.
2. Confirmed the listed CV-15 frozen source commits exist as Git commit objects.
3. Recomputed the CV-15 baseline arithmetic fields from `frozen-baseline.json`.
4. Recomputed the CV-16 instruction-family totals, verifier-program total, ordinary operand-pair count, transaction count and account-comparison count from the pinned JSON and static source-generation definitions. All reconcile with `receipt.json`.
5. Checked the CV-16 reference crate lock: `solana-sbpf 0.27.0` is locked with checksum `71ee1e7f90f6283e90389d0a39e87d86780eba5d95e99d76983a3c0d16a95332`; the Agave diagnostic lock contains `solana-runtime 4.5.2` and `solana-program-runtime 4.5.2`.
6. Checked PR metadata, review submissions, combined status responses and the existing maintainer note. The three research PRs remained drafts; no GitHub review submission or combined status entry was returned for their pinned heads. The maintainer's PR #1100 note is a limited receipt-arithmetic review and explicitly keeps the execution counts author-reported.

## What was not performed

This is an offline documentary review, not a fresh execution of the project. I did **not** build or run Agave, build or run the SBPF verifier, execute the CV-15/CV-16 test suites, replay transactions, run a validator, contact a public network, access credentials, sign or broadcast transactions, deploy software, vote, or move funds. The local checks performed were read-only parsing and arithmetic over pinned source/receipt data.

The diagnostic executable digests in the receipts could not be independently recomputed from the repository because the referenced `target/release` binaries are not tracked in the inspected source tree. The JSON receipts record the digests, but the corresponding executable bytes and raw run logs are not included as reviewable Git objects in these PR heads.

## Decision

The present evidence supports **bounded, synthetic, offline compatibility claims only**. It does not support a claim that Crust is a Solana validator, that it independently computes complete Agave bank state, that it has consensus/fork-choice or gossip, or that devnet/mainnet voting is ready. Keep the validator status **NO-GO** until the gaps in [QUALIFICATION-GAPS.md](QUALIFICATION-GAPS.md) are closed and independently reviewed.

This report does not modify the CV-15/CV-16 implementation, weaken existing checks, change upstream receipts, or authorize any live activity.
## Assistance disclosure

AI assistance: ChatGPT (OpenAI GPT-6) was used to organize the pinned source material, independently recompute static receipt arithmetic from the committed JSON/source definitions, and draft this report. No AI or human runtime/validator execution is claimed for this documentary review. The evidence classifications above keep source inspection and arithmetic checks separate from the owner/author-reported experiments.
