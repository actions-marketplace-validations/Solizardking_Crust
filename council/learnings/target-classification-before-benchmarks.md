---
id: target-classification-before-benchmarks
category: targets
scope: native-sbpf-v3
verified_at: 2026-12-21
evidence: `python3 -m crustcli build --list-targets` at crust-onboarding-pin@41ac10e lists 14 targets: 8 fixed-lowering, 4 source-literal, 2 source-driven, headed "Native sBPF v3 targets (experimental; not a general Solana compiler)"; docs/language.md "There is native sBPF v3 code generation for fourteen named targets."
saves: avoids misquoted benchmarks and capability claims that need retraction
---

# Classify the target before quoting benchmarks or capabilities

At `41ac10e` there are fourteen named native sBPF v3 targets, each admitting one source shape and refusing everything else:

- **fixed-lowering (8)**: `sbpf-canary`, `sbpf-counter`, `sbpf-anton`, `sbpf-token`, `sbpf-token-supply`, `sbpf-lifecycle`, `sbpf-finance`, `sbpf-finance-full`.
- **source-literal (4)**: `sbpf-hello`, `sbpf-pda-cpi`, `sbpf-payment`, `sbpf-ctc1-vault` (a source literal on a fixed ABI).
- **source-driven (2)**: `sbpf-wide-expr`, `sbpf-draft-amm` (bounded source-driven).

Rules:

- Before quoting any benchmark or capability, state which kind the target is and at which revision.
- Never describe Crust as a general-purpose SVM/Solana compiler, a Rootbit replacement, or an SPL Token drop-in.
