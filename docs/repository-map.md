# Repository map

What each top-level folder holds. For guides, use the [documentation index](INDEX.md).

| Path | Contents |
| --- | --- |
| [`crustcli/`](../crustcli/), [`compiler/`](../compiler/) | The `crust` command, parser, type checker and sBPF backends |
| [`chains/`](../chains/) | Specs for Solana, Bitcoin, Ethereum, Zcash and Cardano. The four besides Solana are models only |
| [`bitcoin/`](../bitcoin/README.md) | A prototype that compiles spending policies to Bitcoin scripts and proves the bytes. Test network only |
| [`native/`](../native/) | sBPF example sources, Lean models and benchmark receipts |
| [`verify/`](../verify/) | The bytecode checker |
| [`crust_c/`](../crust_c/) | The C11 subset analyzer and prover |
| [`sdk/`](../sdk/) | Generated clients for x402 settlement and the CTC1 token |
| [`fixtures/rootbit-abi-1/`](../fixtures/rootbit-abi-1/) | Rootbit test fixtures: [v1](../fixtures/rootbit-abi-1/v1/ABI-SUBSET.md) for the adapter, [v2](../fixtures/rootbit-abi-1/v2/README.md) exported by Rootbit's compiler, and the [ABI 1.0 negative corpus](../fixtures/rootbit-abi-1/abi-1.0-negative/) (35 cases) for the opt-in strict profile from [#305](https://github.com/Solizardking/Crust/issues/305) |
| [`studio/`](../studio/), [`editors/vscode/`](../editors/vscode/README.md) | A local browser editor and VS Code support |
| [`tests/`](../tests/) | Python unit, compiler and replay tests; see the [test guide](../tests/README.md) |
| [`benchmarks/`](../benchmarks/), [`conformance/`](../conformance/) | Benchmark harnesses, fixtures and reproducibility checks |
| [`docs/`](INDEX.md), [`examples/`](../examples/) | Developer guides and example programs |
| [`crust-svm/`](../crust-svm/) | Imported snapshot of [Solizardking/crust-svm](https://github.com/Solizardking/crust-svm) at `227bdf9`: the separate Lean-based Crust-SVM compiler. See [docs/crust-svm.md](crust-svm.md) |
| [`examples/launchpad/`](../examples/launchpad/README.md) | The experimental Crust Launchpad bonding curve, its proof and replay receipts, and the [Beat this curve challenge](../examples/launchpad/CHALLENGE.md). |
| [`bounties/ledger.json`](../bounties/ledger.json), [`BOUNTIES.md`](../BOUNTIES.md) | The bounty ledger and the generated board. |
| [`crypto-notes/`](../crypto-notes/) | Curated SVM and research subset of [Solizardking/crypto-notes](https://github.com/Solizardking/crypto-notes) at `0a48c5b`: cryptography research notes, the SVM post-quantum notes, and the [SIMD 0772 post-quantum finality evidence draft](../crypto-notes/research/simd-0772-pq-finality-evidence/README.md) (Round 3 slot R3-05). Research drafts, not audits |
| [`percolator-crust/`](../percolator-crust/) | Imported snapshot of [Solizardking/percolator-crust](https://github.com/Solizardking/percolator-crust/tree/crust) (`crust` branch) at `f77efb2`: the Percolator model port and the [Round 3 Crust × Percolator work](../percolator-crust/docs/round-3/README.md) (R3-01 model, R3-02 to R3-04 briefs). Experimental and unaudited |
| [`svm-notes/`](../svm-notes/) | Crust-native independent SVM research notes, evidence templates and open bounty briefs. Research only. |
| [`research/crust-perps/`](../research/crust-perps/README.md) | Offline fictional perpetuals accounting, shared fixed-point ABI with Imperial research, deterministic replay, local host bench, static synthetic evidence, and funded PERPS tracks (0.25 SOL each). |

Imported folders are pinned copies. Commits, licenses and what was left out are in [sync-provenance.md](sync-provenance.md).
Older drafts that are not active are in [archive/](archive/): two bounty drafts that were never funded, and the first protocol challenge.
