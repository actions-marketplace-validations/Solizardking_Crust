# Joint Crust–Rootbit finance benchmark: proposed measurement agreement

For discussion with the Rootbit maintainer in [issue 17](https://github.com/SrMessiSOL/rootbit/issues/17#issuecomment-7971478167). No changes to either compiler are included. The purpose is to attribute measured improvements honestly, not to claim a win against an unpublished build.

## Existing evidence

[Crust rematch receipt](https://github.com/Solizardking/Crust/blob/21b14e60ab18c9ca72311994a3f01ce9b1b71147/native/receipts/finance-full-14-op-rematch.json) records 14 operations, 10,000 accepted inputs each, Rootbit runner LiteSVM 0.18.1 and a cross-check using Solders 0.29.0. The pinned Rootbit source is [ec5fd4d](https://github.com/SrMessiSOL/rootbit/tree/ec5fd4d5fce63b28d5b73841d6b2885266edd277); the original public range build has 8,392 bytes. Crust's measured comparison artifact has 9,952 bytes.

| Seed | Crust mean CU | Rootbit v3.5 mean CU | Corpus SHA-256 |
|---|---:|---:|---|
| 350035 | 110.477 | 139.9632 | `12f6deb263de36b2832c680dd93c91c6ef630eb840701dd64e9e162fc0191c0a` |
| 350037 | 110.4506 | 139.893 | `6b58f6d56d80b27c86061b4b7d91bd64982e1c7422c554ddaee18a56d93bef49` |
| 10443294274603112228 | 110.4091 | 139.8631 | `69e890f630112e8590df69e14b05b6e64feaa6d627d9d322d6f1aa667716d2b1` |

These are previously recorded project-run measurements, not new results from this proposal or a joint independent reproduction. The latest Rootbit maintainer comment reports 6,688 bytes and 108.21725 mean CU on a ten-seed development set. It is a different build and corpus, not directly comparable to the table. The exact source revision, toolchain and corpus of that build are pending.

Baseline ELF SHA-256:

- Crust: `ebf25f9bc57e8c9a041debb11b0ed428e2e4cecd97845fa6d37bd2cd8bde36b7`
- Rootbit: `d1e20ccedc37100b888cd8b567b6b022b22f544f9a7afd63a4cc52106335b88f`

## Measurement agreement

1. Each maintainer supplies an independently built, authorized artifact for their own compiler and its pinned source revision, version, build flags, environment and ELF digest.
2. Agree on the same accepted input corpus, operation weights, VM version and feature set. Record input and oracle hashes. Keep rejection semantics and state effects in a distinct comparison lane.
3. For each proposed compiler optimization, its maintainer independently supplies a baseline and single-change candidate. Do not attribute aggregate savings to one change. Report per-operation accepted counts, mean/p95/max CU, ELF and executable-text bytes, static instruction count, result digest and rejection outcomes. Record unknown or unmeasured fields as such.
4. Verify preserved semantics under ordinary synthetic reference cases and report proof coverage separately. Any mismatch or unexpected error makes that comparison invalid.
5. Only after both sides freeze the artifacts and measurement plan, agree on a fresh seed. Independently replay and compare the raw result digests. Separate a development-set result from a held-out result.

## Results worksheet (pending measurement)

| Candidate | Source revision | Baseline hash | Candidate hash | ELF / text bytes | Static instructions | Mean / p95 / max CU | Correctness result |
|---|---|---|---|---|---|---|---|
| Baseline | Not supplied for latest build | Pending | Pending | Pending | Pending | Pending | Pending |
| Isolated change 1 | Pending | Pending | Pending | Pending | Pending | Pending | Pending |
| Isolated change 2 | Pending | Pending | Pending | Pending | Pending | Pending | Pending |
| Isolated change 3 | Pending | Pending | Pending | Pending | Pending | Pending | Pending |
| Aggregate candidate | Pending | Pending | Pending | Pending | Pending | Pending | Pending |

The current public receipt can serve as a readable historical control; it is not a measurement of each proposed rewrite. Request the maintainer's public build pins and ten-seed corpus description before claiming new comparative numbers. Review and testing are limited to authorized, isolated compiler performance fixtures. No funds, live RPC, deployment, or authorization changes.

## Status

Protocol proposal only. No competitor code modified, no private builds accessed, no new benchmark run, and no per-rewrite savings attributed.
