# Crust Conformance Hub

Different compilers. Shared standards. Reproducible evidence.

This catalog invites compiler authors, runtime developers and protocol teams to independently compare ordinary local synthetic fixtures. It is not an audit, a ranking, an affiliation claim or a production-readiness certificate.

## Collaboration spotlight

- [Independent replay of Raydium PR #234](raydium-234-replay.md) by [kevkaseeker-source](https://github.com/kevkaseeker-source) matched all 44,636 cases and all four ELF hashes.
- [Rootbit ABI v2 peer receipt (PR #193)](https://github.com/Solizardking/Crust/pull/193): the generated TypeScript client matched 32 input-only cases, including 41 instruction bytes per case, four ordered account metas and the custom error map. A second local run emitted identical JSON. Rust and external confirmation remain pending; no runtime outcome is claimed from this receipt.
- [Rootbit upstream ABI discussion](https://github.com/SrMessiSOL/rootbit/issues/27#issuecomment-7972156207): compare the independently generated JSON before moving to runtime parity.
- [Sub-100 CU challenge](https://benchmarks.crust.trade/#sub-100): frozen accepted-case means on two different synthetic workloads, not a full transaction fee or VM-speed claim.

## Reference catalog v1

Every row links a pinned source file. The machine-readable [catalog](catalog.json) records its Git blob SHA (not the hash of an executable). Source retrieval was checked; these experiments were not rerun as part of catalog creation.

| Track | Source | Scope |
|---|---|---|
| ABI / client encoding | [rootbit-peer-ts](https://github.com/Solizardking/Crust/blob/b75537d90fdb9685446754b6b3af63c11d75eb12/fixtures/rootbit-abi-1/v2/peer-receipt-ts.json) | PR #193 proposed receipt: 32/32 local generated TS encoding cases matched; maintainer comparison and Rust replay pending. No runtime execution. |
| ABI / client encoding | [rootbit-abi-v2](https://github.com/Solizardking/Crust/blob/1f26cd82cbea90116e5e2e5085d366efa83c770b/fixtures/rootbit-abi-1/v2/README.md) | Compiler-exported manifest; encoding and runtime evidence are distinct. |
| Finance performance | [rootbit-finance](https://github.com/Solizardking/Crust/blob/1f26cd82cbea90116e5e2e5085d366efa83c770b/docs/rootbit-joint-finance-replay.md) | Proposed joint measurement agreement; historical public comparison, isolated changes pending. |
| Arithmetic comparison | [draft-amm](https://github.com/Solizardking/Crust/blob/1f26cd82cbea90116e5e2e5085d366efa83c770b/native/receipts/draft-amm-same-vm.json) | Recorded same-VM comparison of the draft AMM; not complete swap or language benchmark. |
| Performance | [sub100](https://github.com/Solizardking/Crust/blob/1f26cd82cbea90116e5e2e5085d366efa83c770b/benchmarks/SUB-100-CHALLENGE.md) | Frozen synthetic workload and separate accepted/rejected counts. |
| Scoped model and runtime | [canary](https://github.com/Solizardking/Crust/blob/1f26cd82cbea90116e5e2e5085d366efa83c770b/native/PERFORMANCE.md) | Existing reference replay and scoped Lean canary model; not general VM proof. |
| Runtime comparison | [local-agave](https://github.com/Solizardking/Crust/blob/1f26cd82cbea90116e5e2e5085d366efa83c770b/native/AGAVE.md) | Local validator replay methodology; not general validator proof. |
| Protocol arithmetic | [raydium-quote](https://github.com/Solizardking/Crust/blob/1f26cd82cbea90116e5e2e5085d366efa83c770b/docs/raydium-quote.md) | Quote calculation model and replay; not full token transfer or custody. |
| Research evidence | [research-baseline](https://github.com/Solizardking/Crust/blob/1f26cd82cbea90116e5e2e5085d366efa83c770b/research/baselines/2026-12-22/README.md) | Pinned reference catalog; not audit, independent replay or production readiness. |

## Related contributor research

Kevin Ehrentraut ([GitHub](https://github.com/kevkaseeker-source), [X @KEBNH123](https://x.com/KEBNH123)) reported two separate experiments. Neither is an upstream conformance result.

- [Solana and peaq](solana-peaq-observations.md) covers an offline model and a local compiler extension tested on Solana devnet and in peaq agung simulations.
- [Local Lean Prover 7B experiments](https://github.com/kevkaseeker-source/local-ai-lean-research/blob/c78182285e69d65b9c02952ea72d427e4b7ead9f/README.md) compare CPU proof generation with Q4 and Q8 quantization. The study distinguishes generated drafts from proofs accepted by Lean and records a parser correction. It did not replay the Crust Research Lab proofs.

## Proposed participation tracks

- Compiler authors: native ABI encoding, error mapping and ordinary arithmetic fixtures.
- VM researchers: separately compare ordinary local fixture outcomes and resource accounting on identical input artifacts; report unsupported behavior and timing boundaries.
- Protocol developers: reference arithmetic and accounting model checks; preserve existing implementation ownership and clearly distinguish quote-only from full transaction coverage.
- CI and tooling maintainers: reusable offline fixture checks and scoped evidence receipts.
- Research contributors: standards conformance, mathematical models and reproducible evidence, with independent review where possible.

These are invitations and prospective tracks, not statements that those projects have joined.

To replay the Lean proofs themselves, use the [Research Lab](../research/lab/README.md).

## Submit a result

Open a GitHub issue describing the track, exact pinned source and input hashes, local tool versions, receipt digest, number of cases and disagreements, coverage and limitations. Use JSON where practical; attach only publication-approved data, not secrets or executables. Do not weaken correctness checks to improve performance. Separate reference-model proofs, exact artifact correspondence, runtime replay, and measurements. Mark independent reproduction only when an independent participant actually reran the case.

Use local synthetic accounts and public test vectors only. No mainnet action, funding, keys, deployment or live service access is required. Security findings should follow [SECURITY.md](../SECURITY.md) privately. The catalog and fixtures are open source, as [LICENSING.md](../LICENSING.md) lists. Respect each participating project's terms.

Version 1 is a reference index. It neither executes submitted code nor automatically accepts claims.
