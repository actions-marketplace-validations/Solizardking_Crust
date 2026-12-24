# Crust-SVM: native Solana compiler and verification roadmap

> **Imported snapshot.** The [`crust-svm/`](../crust-svm/) folder in this repository is an imported
> snapshot of [Solizardking/crust-svm](https://github.com/Solizardking/crust-svm) at commit
> `227bdf9`, added with full history by `git subtree`. It holds the Crust-SVM compiler: a Lean 4
> toolchain that compiles `.crust` programs with their specifications straight to sBPF v3 and
> checks the emitted ELF. That is a separate codebase from the existing Crust compiler in
> [`crustcli/`](../crustcli/) and [`compiler/`](../compiler/), which this roadmap describes.
> [Solizardking/crust-svm](https://github.com/Solizardking/crust-svm) stays the canonical home for
> Crust-SVM: the Round 2 bounty issues and their pull requests
> ([crust-svm#3](https://github.com/Solizardking/crust-svm/issues/3) to
> [crust-svm#7](https://github.com/Solizardking/crust-svm/issues/7)) stay there. Build and check the
> snapshot with `cd crust-svm && scripts/check.sh`. It is licensed under Apache-2.0; see
> [`crust-svm/NOTICE`](../crust-svm/NOTICE). The Crust Research Lab (`crust lab`) leaves
> `crust-svm/` out, because it is a Lake package that the lab does not build.


Status: proposed architecture, not a separate released compiler. Crust already emits sBPF v3 and has a scoped Z3 program/bytecode checking path. Build on that implementation in this repository, rather than rebranding the Lean-SVM fork or maintaining two competing Crust compilers.

## Architecture comparison

Reference: [Lean-SVM](https://github.com/Solizardking/lean-svm), which translates Lean 4 monomorphic LCNF into sBPF v3 and documents SSA optimization, register allocation, translation validation and scoped production-path proofs. Its results are not Crust's results.

| Layer | Existing Crust | Crust-SVM goal |
|---|---|---|
| Source | .crust program language and typed rules | Stable source specification and ABI |
| Frontend | Python parser and type checker | Versioned typed intermediate representation |
| Native backend | Direct sBPF v3, existing program and specific-shape targets | Reusable, explicit lowering passes for supported constructs |
| Optimization | Existing native backends and benchmark loop | Separately measurable, semantics-preserving passes |
| Validation | Scoped Z3 checks of emitted bytes and ABI | Explicit stage-level evidence, deterministic validation, fail closed on unsupported cases |
| Runtime | LiteSVM replay and modeled subset | Independently reproduced conformance for documented supported features |
| Proofs | Z3 program checks; optional Lean model lane | Lean-independent day-to-day program path; independent model/translation proof research remains optional |
| Artifacts | ELF, IDL, receipts | Versioned provenance and reproducible rebuild manifest |

Lean-SVM's compiler proof coverage does not transfer by reuse of ideas. Preserve Apache-2.0 attribution and notices for any reused source; keep proof claims tied to the exact implementation.

## First milestone: counter and pure arithmetic

Use the existing `crust program` and `crust verify-artifact` commands and existing examples. Select a small, harmless counter and pure integer calculations as the first corpus. Compare the same supported semantics under identical local conditions, pinning the actual compiler revisions, inputs, artifacts, and test VM. Report size, compute units, cold/warm compile time and verified scope separately. Refuse unsupported constructs; never treat replay or an unknown solver verdict as a proof. A counter test does not establish protocol or compiler-wide safety.

## Road to a reusable compiler

1. Record existing compiler stages and supported constructs. Write golden serialization and typed-expression tests; use synthetic fixtures only.
2. Document an explicit IR, deterministic pass order, and verifier contract. Preserve semantics with bounded local fixtures plus independently checked obligations small enough to review.
3. Add versioned receipts identifying source, IR, ELF, ABI, checker, assumptions and actual test scope; use distinct model, compiled-artifact and replay labels.
4. Benchmark same inputs against Lean-SVM and a conventional reference with a fixed local environment. Include losses, rejected/unsupported cases and cold start. No comparison from incompatible benchmarks.
5. Expand typed account and instruction support based on concrete developer needs, with independently reviewed test cases. Keep deployment, transaction signing, credentials, custody, and live data outside the research lane.
6. Publish an independently reproducible release checklist and integrate the verified local entry point into Studio. No production-readiness claim before independent review.

## Existing entry points

See [first program](write-a-program.md), [artifact verification](verify-artifact.md), [program proofs](program-proofs.md), and [evidence sets](evidence-set.md). These document existing commands, not new CLI flags.

Acceptance for milestone 1: fresh checkout, pinned compiler and VM, successful local replay of agreed fixtures, deterministic artifact and receipt, documented supported scope, no unexplained mismatches, explicit unproved obligations. No mainnet programs or funds.
