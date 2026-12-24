<p align="center">
  <img src="docs/assets/readme-hero.svg" alt="Crust. Write the spec. Check the evidence. The usdc_checkout spec has 3 of 3 obligations proved at model level." width="100%">
</p>

<p align="center">
  <a href="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml/badge.svg" alt="Preview checks"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml/badge.svg" alt="x402 settlement"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml/badge.svg" alt="CTC1 developer preview"></a>
</p>

<p align="center">
  <a href="https://studio.crust.trade/#program=agent_budget"><strong>Try it in your browser</strong></a>
  · <a href="#quickstart"><strong>Quickstart</strong></a>
  · <a href="#crust-model-check">GitHub Action</a>
  · <a href="#what-is-proved">What is proved</a>
  · <a href="#benchmarks">Benchmarks</a>
  · <a href="docs/INDEX.md">Docs</a>
  · <a href="https://benchmarks.crust.trade">Live benchmarks</a>
  · <a href="https://bounty.crust.trade"><strong>Bounties</strong></a> (<a href="BOUNTIES.md">board</a>)
  · <a href="https://crust.trade">Website</a>
  · <a href="https://discord.gg/GHHR4vXNk">Discord</a>
  · <a href="https://x.com/crustlanguage">X</a>
</p>

# Crust

Crust is a language and toolchain for Solana programs whose rules you can check. Write a program and its rules in one `.crust` file. Crust compiles it to sBPF v3 and proves the rules on the compiled bytes with the Z3 solver. You don't need Lean. If you want proofs about a design before you write the program, Lean 4 can check a separate spec.

Every result comes with a receipt that says what was checked and what was not.

> [!IMPORTANT]
> Crust is a developer preview. The language and tools are open source under [Apache 2.0](LICENSING.md), so you can use them freely, including commercially. It has not been independently audited, so do not trust it with real funds yet.

## See it work

This is part of the [starter program](examples/programs/agent_budget.crust), a spending limit for an AI agent. [Open it in Studio](https://studio.crust.trade/#program=agent_budget) to prove it, then break it:

```crust
account Budget {
    owner: key,
    agent: key,
    limit: u64,
    spent: u64,

    always spent <= limit;
    always owner == old(owner);
}

instruction spend(budget: mut Budget, agent: signer, amount: u64) {
    require agent == budget.agent;
    require amount > 0;
    require amount <= budget.limit - budget.spent;
    budget.spent = budget.spent + amount;
    ensure budget.spent == old(budget.spent) + amount;
}
```

`crust program` proves every `always` and `ensure` for all possible inputs, or shows you an input that breaks one.

### Prove a design with Lean

You can also write a spec with no program behind it, and Lean checks it. This checkout rule says an order is fulfilled only when the payment is final, the mint, merchant and reference match, and the amount is exact:

```crust
spec usdc_checkout {
  chain solana;
  fn fulfill(finalized: bool, mintOk: bool, merchantOk: bool, referenceOk: bool,
             paid: u64, due: u64) -> bool {
    finalized && mintOk && merchantOk && referenceOk && due > 0 && paid == due
  }
  obligation wrong_mint_denied {
    statement: "∀ (f m r : Bool) (paid due : Nat), fulfill f false m r paid due = false";
    proof: "by intros; simp [fulfill]";
  }
  // two more obligations in chains/demos/usdc_checkout.crust
}
```

```console
$ ./crust prove chains/demos/usdc_checkout.crust --out /tmp/usdc.json
wrong_mint_denied: proved via lean-local
quote_match: proved via lean-local
one_usdc_fixture: proved via lean-local
receipt -> /tmp/usdc.json
VERIFIED: 3/3 obligations proved (model-level)
```

<a id="crust-for-solanasvm-developers"></a>

## Quickstart

Install the `crust` command on Linux or macOS. Add `-s -- --lean` if you also want Lean specs:

```bash
curl -fsSL https://crust.trade/install.sh | sh
```

[`install.sh`](install.sh) works for the current user only, never uses sudo, and checks that the compiler reproduces a known program before it installs anything. Remove it with `-s -- --uninstall`. You can also use [Studio](https://studio.crust.trade) without installing, run it on your machine with `crust studio`, or connect an agent to `https://crust.trade/mcp` ([skill file](SKILL.md)).

Or work from a checkout. Run these from the repository root. You need Python 3.10 or newer. No wallet or RPC endpoint is needed.

**Write your own Solana program and prove its rules.** If you have never written a Solana program, start with the [beginner's guide](docs/beginners-guide.md) and [Studio's beginner mode](https://studio.crust.trade/#beginner). If this is your first one, follow [the five-minute guide](docs/FIVE-MINUTES.md), in the browser or on your machine. This needs the Z3 solver, not Lean. The starter is a spending limit for an AI agent. There are also escrows for [SOL](examples/programs/escrow.crust) and [tokens](examples/programs/token_escrow.crust), and a [token launchpad example](examples/programs/launch_curve.crust) (separate from the experimental [Crust Launchpad](#crust-launchpad)):

```bash
python3 -m pip install z3-solver==5.5.0
./crust new solana-program --out my_program.crust
./crust program my_program.crust --out-dir build
```

You get the program, its IDL and a proof receipt. If a rule can be broken, you get an input that breaks it instead. See [Write a program](docs/write-a-program.md).

**Use it from an app.** The [SDK](sdk/README.md) has Python and TypeScript APIs, with local examples for payments, token accounting and agent policy:

```bash
./crust python sdk/python/examples/payments.py
```

**1. Check a spec.** This uses only the Python standard library.

```bash
./crust check chains/demos/usdc_checkout.crust
```

**2. Prove it.** Install Lean 4.36.0, the version in [`lean-toolchain`](lean-toolchain), then:

```bash
./crust prove chains/demos/usdc_checkout.crust --out /tmp/usdc.json
./crust verify /tmp/usdc.json
```

**3. Build a program and check its bytes.** This needs the Solana test VM and the Z3 solver:

```bash
python3 -m pip install --only-binary=:all: -r native/requirements-replay.txt
python3 -m pip install z3-solver==5.5.0
./crust compile native/examples/counter.crust --target sbpf-counter --out /tmp/counter.so
./crust verify-artifact /tmp/counter.so --abi counter --spec counter.crust --out /tmp/counter.json
```

**4. Generate clients** from a Crust ABI, an Anchor IDL or a Rootbit manifest:

```bash
./crust client-gen sdk/x402-settlement/abi.json --out-dir /tmp/x402-clients
```

There is also a [simple-English quickstart](GETTING_STARTED.md), and a [runbook for AI agents](CRUST.md).

## Crust Model Check

Run [Crust Model Check](https://github.com/marketplace/actions/crust-model-check) on each pull request. Save this workflow as `.github/workflows/crust.yml` and replace `specs/payment.crust` with a file in your repository.

```yaml
name: Crust Model Check
on: [pull_request]
permissions:
  contents: read
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          persist-credentials: false
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - uses: Solizardking/Crust@1ff00474c9c938ec1839e149b9ee8eb79171d806
        id: crust
        with:
          mode: check
          spec: specs/payment.crust
      - run: echo "Evidence = ${{ steps.crust.outputs.fidelity }}"
```

The example pins the action to a specific commit. A successful `check` reports `source-check-only`. It does not run Lean.

| Mode | What to supply | What success means |
| --- | --- | --- |
| `check` (default) | A workspace-relative `.crust` path in `spec` | The source passed validation. |
| `compile` | `spec` and `chain` from `solana`, `bitcoin`, `ethereum`, `zcash` or `cardano` | A model package is available at `steps.crust.outputs.package-dir`. Proofs are still pending. |
| `gate` | Install Lean 4.36.0 first. Omit `spec` and `chain`. | The action's bundled examples passed. This does not check your project's specs. |
| `verify-artifact` | An sBPF ELF path in `artifact` and a profile name or layout JSON path in `abi` | Read the JSON at `steps.crust.outputs.receipt` for the exact scope. |

### Prove a Solana program

`verify-artifact` proves an sBPF program against the ABI and specification you declare. **Install `z3-solver` first and set `require-proved: 'true'`.** Without both, the step can pass with `artifact-unknown` or `artifact-replay-only`, which is not a proof. After the checkout and Python steps above, add:

```yaml
      - run: python -m pip install z3-solver==5.5.0
      - uses: Solizardking/Crust@1ff00474c9c938ec1839e149b9ee8eb79171d806
        id: artifact
        with:
          mode: verify-artifact
          artifact: dist/counter.so
          abi: counter
          require-proved: 'true'
      - run: cat "${{ steps.artifact.outputs.receipt }}"
```

Replace `dist/counter.so` with a program your job has built. `counter` is a built-in profile, so for your own program pass a layout JSON path in `abi`. Optional inputs include `spec`, `vectors` and `opcode`. A proof covers only the declared ABI and specification under Crust's model. It is not an audit or an on-chain check. See [`docs/verify-artifact.md`](docs/verify-artifact.md), and save the receipt before the job ends if you need it for review.

## How it fits together

<p align="center">
  <img src="docs/assets/readme-lanes.svg" alt="Three separate workflows. Prove the model: spec, prove, receipt, verify. Build and check the program: kernel, compile, verify-artifact, bench. Generate clients: ABI or IDL, idl-export, client-gen." width="100%">
</p>

`crust program` compiles and proves in one step. The workflows in the picture are separate from it and from each other: proving a spec does not compile it, and `crust compile` does not prove anything. Besides `program` files, native compilation accepts [14 specific program shapes](docs/language.md). List them with `./crust build --list-targets`.

| I want to | Command | Guide |
| --- | --- | --- |
| Write a Solana program and prove its rules | `crust program` | [Write a program](docs/write-a-program.md) |
| Prove the rules in a spec | `crust prove`, `crust verify` | [Toolchain](docs/crust-toolchain.md) |
| Find or rule out a bug in a C function | `crust prove-c`, `crust verify-c` | [Crust-C example](fixtures/crust-c/swap_quote/README.md) |
| Build an sBPF v3 program | `crust compile` | [Language and targets](docs/language.md) |
| Check a compiled `.so` | `crust verify-artifact` | [Verify an artifact](docs/verify-artifact.md) |
| See where compute units go | `crust cu-report`, `crust bench` | [CU report](docs/cu-report.md), [bench](docs/crust-bench.md) |
| Convert IDLs and generate clients | `crust idl-import`, `idl-export`, `client-gen` | [IDL](docs/anchor-idl.md), [clients](docs/client-gen.md) |
| Work with Rootbit programs | `crust rootbit-compile`, `rootbit-audit` | [Rootbit bridge](docs/rootbit-bridge.md) |

## What is proved

A proof covers only the thing it names. These are the kinds of evidence in this repository, and where each one stops.

| Evidence | What it covers | What it does not cover | Example |
| --- | --- | --- | --- |
| **Program proof** | Z3 shows the compiled bytes match your source and every rule you wrote holds, for all inputs | Rules you didn't write, compute units, the runtime | [Write a program](docs/write-a-program.md#what-is-proved) |
| **Model proof** | Lean 4 checks statements about the spec | The compiled program | [x402 settlement](docs/x402-settlement.md): 19 of 19 obligations |
| **C subset proof** | Lean 4 checks a C function in Crust's C11 model | Machine code from a C compiler | [`swap_quote`](fixtures/crust-c/swap_quote/README.md): finds an overflow bug, proves the fix |
| **Bytecode check** | Z3 finds no input where the ELF and its spec disagree | Compute units, syscalls, CPI, the runtime | Counter, and [two finance operations](verify/receipts/finance-proofs.json) plus unknown opcodes |
| **Exact-ELF proof** | Lean 4 checks one specific 880-byte transfer program | The loader and the sBPF rules it assumes | [CTC1 transfer](docs/crust-token-native.md) |
| **Local measurement** | Compute units on listed inputs in a test VM | Any other input, fees, live network behavior | [Benchmarks](#benchmarks) |

The compiler itself is not verified, and none of this is a security audit.

To see this on real protocols, read [Solana protocols in Crust](docs/solana-protocols.md): Percolator, Raydium, Token-2022 and Metaplex, each replayed beside the protocol's own code.

<a id="native-solana-compute"></a>

## Benchmarks

<p align="center">
  <img src="docs/assets/readme-bench.svg" alt="Mean compute units, lower is better. Token transfer: Crust 95, Pinocchio 127. Finance: Crust 110.4, Rootbit 139.9. Draft AMM at the 500K pool size: Crust 73, Rootbit 121." width="100%">
</p>

Mean compute units on accepted token transfers, across all finance cases, and across AMM swaps. Each row is a different program with its own test set, so don't compare rows with each other.

| Program | Crust | Compared with | Result | Evidence |
| --- | ---: | ---: | --- | --- |
| Token transfer | **95 CU**, 880 B | Pinocchio 0.10.2: 127 CU, 1,688 B | 147 cases per build | [Method](benchmarks/ctc1-pinocchio/README.md) |
| 14 finance operations | **110.4 CU**, 9,952 B | Rootbit 3.5: 139.9 CU, **8,392 B** | Lower mean; 70,267 lower, 30,401 equal, 39,332 higher | [Receipt](native/receipts/finance-full-14-op-rematch.json) |
| Draft AMM, 500K to 5T pools | **73.0 to 174.0 CU**, 4,744 B | Rootbit v3.5 candidate: 121.0 to 180.2 CU | 771 lower, 29 equal, 0 higher | [Receipt](native/receipts/draft-amm-802.json) |
| Draft AMM, same 800 swaps | **73.0 to 174.0 CU**, 4,744 B | Rattle v0.4.0: 202.5 to 293.0 CU, 6,904 B | Lower on all 800 swaps | [Receipt](native/receipts/draft-amm-same-vm.json) |

These limits matter when you quote the numbers:

- **The AMM test is one program on one client.** All three binaries were rebuilt and run on LiteSVM 0.13.1, and every reading matched [0sumTX's published data](https://github.com/0sumTX/rootbit-amm-replay). 0sumTX adapted the Rattle and Rootbit AMMs to that client. This is not a comparison of whole languages.
- **Rootbit's AMM binary is smaller:** 2,392 bytes, against 4,744 for Crust.
- **The finance result is a mean, not a clean sweep.** Crust is lower on 8 of 14 operations and ties one. Rootbit 3.5 is lower by 0.2 to 1.5 CU on the other five and has the smaller binary. We ran both sides ourselves on a seed drawn after both binaries were frozen. See [`BENCHMARK.md`](BENCHMARK.md#all-14-finance-operations).
- **The token transfer is one narrow program,** not a comparison of whole frameworks.

<details>
<summary><strong>Draft AMM results by pool size</strong></summary>

Each size has 100 swaps. Two extra boundary swaps, at 2^32 − 1 and 2^32, bring the receipt to 802. They cost 72 and 80 CU, against 118 for Rootbit and 201 for Rattle on both.

| Pool, each side | Crust mean CU | Rootbit mean CU | Rattle mean CU | Crust vs Rootbit: lower / equal / higher |
| --- | ---: | ---: | ---: | ---: |
| 500K | 73.00 | 121.00 | 202.50 | 100 / 0 / 0 |
| 5M | 73.00 | 121.00 | 202.50 | 100 / 0 / 0 |
| 50M | 73.00 | 121.00 | 202.50 | 100 / 0 / 0 |
| 500M | 73.00 | 121.00 | 202.50 | 100 / 0 / 0 |
| 5B | 78.04 | 121.00 | 202.50 | 100 / 0 / 0 |
| 50B | 158.35 | 176.25 | 286.58 | 100 / 0 / 0 |
| 500B | 171.01 | 179.37 | 290.56 | 91 / 9 / 0 |
| 5T | 173.95 | 180.16 | 292.95 | 80 / 20 / 0 |

ELF SHA-256: `c30498e7d726846a1e931466e968a7621089cec0ffe44e4b5df8890a5612f56c`. [Reproduce the run](benchmarks/draft-amm-802/README.md), or replay the smaller in-repo set with `./crust bench draft-amm`.

The [benchmark loop](BENCHMARK.md) replays fresh transactions every six hours and fails on a wrong result, a larger ELF or higher CU.

</details>

## What is in the repository

| Path | Contents |
| --- | --- |
| [`crustcli/`](crustcli/), [`compiler/`](compiler/) | The `crust` command, parser, type checker and sBPF backends |
| [`chains/`](chains/) | Specs for Solana, Bitcoin, Ethereum, Zcash and Cardano. The four besides Solana are models only |
| [`native/`](native/) | sBPF example sources, Lean models and benchmark receipts |
| [`verify/`](verify/) | The bytecode checker |
| [`crust_c/`](crust_c/) | The C11 subset analyzer and prover |
| [`sdk/`](sdk/) | Generated clients for x402 settlement and the CTC1 token |
| [`fixtures/rootbit-abi-1/`](fixtures/rootbit-abi-1/) | Rootbit test fixtures: [v1](fixtures/rootbit-abi-1/v1/ABI-SUBSET.md) for the adapter, [v2](fixtures/rootbit-abi-1/v2/README.md) exported by Rootbit's compiler, and the [ABI 1.0 negative corpus](fixtures/rootbit-abi-1/abi-1.0-negative/) (35 cases) for the opt-in strict profile from [#305](https://github.com/Solizardking/Crust/issues/305) |
| [`studio/`](studio/), [`editors/vscode/`](editors/vscode/README.md) | A local browser editor and VS Code support |
| [`tests/`](tests/) | Python unit, compiler and replay tests; see the [test guide](tests/README.md) |
| [`benchmarks/`](benchmarks/), [`conformance/`](conformance/) | Benchmark harnesses, fixtures and reproducibility checks |
| [`docs/`](docs/INDEX.md), [`examples/`](examples/) | Developer guides and example programs |
| [`crust-svm/`](crust-svm/) | Imported snapshot of [Solizardking/crust-svm](https://github.com/Solizardking/crust-svm) at `227bdf9`: the separate Lean-based Crust-SVM compiler. See [docs/crust-svm.md](docs/crust-svm.md) |
| [`examples/launchpad/`](examples/launchpad/README.md) | The experimental Crust Launchpad bonding curve, its proof and replay receipts, and the [Beat this curve challenge](examples/launchpad/CHALLENGE.md). See [Crust Launchpad](#crust-launchpad) |
| [`bounties/ledger.json`](bounties/ledger.json), [`BOUNTIES.md`](BOUNTIES.md) | The bounty ledger and the generated board. See [Bounties](#bounties) |
| [`crypto-notes/`](crypto-notes/) | Curated SVM and research subset of [Solizardking/crypto-notes](https://github.com/Solizardking/crypto-notes) at `0a48c5b`: cryptography research notes, the SVM post-quantum notes, and the [SIMD 0772 post-quantum finality evidence draft](crypto-notes/research/simd-0772-pq-finality-evidence/README.md) (Round 3 slot R3-05). Research drafts, not audits |
| [`percolator-crust/`](percolator-crust/) | Imported snapshot of [Solizardking/percolator-crust](https://github.com/Solizardking/percolator-crust/tree/crust) (`crust` branch) at `f77efb2`: the Percolator model port and the [Round 3 Crust × Percolator work](percolator-crust/docs/round-3/README.md) (R3-01 model, R3-02 to R3-04 briefs). Experimental and unaudited |
| [`svm-notes/`](svm-notes/) | Crust-native independent SVM research notes, evidence templates and open bounty briefs. Research only. |

Pinned sources and import details: [SYNC_PROVENANCE.md](SYNC_PROVENANCE.md).

Coming from another chain? Start with [this guide](docs/COMING-FROM.md). Everything else is in the [documentation index](docs/INDEX.md).

## Crust Launchpad

[`examples/launchpad/launchpad.crust`](examples/launchpad/launchpad.crust) is an experimental bonding-curve launchpad written in Crust, with a pool it graduates into, a spending limit for AI agents and creator fees that can be locked to a post-quantum key. **It is an experimental, unaudited developer preview, and it is strictly NO-GO for mainnet until the blocking release gates clear.** Do not fund it.

Keep these three apart:

- **The live site, [launch.crust.trade](https://launch.crust.trade),** lets people launch and trade test tokens. It is devnet only.
- **The research program in [`examples/launchpad/`](examples/launchpad/README.md)** has only run on EdgeNet, a test network that gets wiped. Moving it to devnet is still a plan ([next steps](examples/launchpad/NEXT-STEPS.md)).
- **The earlier mainnet curve** ([`Ce7VhHqg…kHvxn`](https://explorer.solana.com/address/Ce7VhHqg6URfPTLqQHafQuZ2GVjE7mbys2Tq2H8kHvxn)) is a separate program. The research program replays its prices, fees and rounding, but its accounts, graduation and fee rules differ, so existing curves and clients do not carry over.

In [`results/proof.json`](examples/launchpad/results/proof.json), Z3 shows that 103 of 103 written rules hold on the compiled bytes. That proof is about the program under Crust's model. It says nothing about the website, and it does not cover rules nobody wrote, the post-quantum verifier, SPL Token or the runtime. `lock_fee_wallet` stores only the SHA-256 of an ML-DSA-44 key. That commitment limits who can move the fee wallet later. It is not post-quantum-secure custody, and trades, claims and fees still rely on Ed25519.

The [Beat this curve challenge](examples/launchpad/CHALLENGE.md) compares compute units on the same 20,000 trades. @0sumTX's Rust entry won round 1 on buy, sell and fee claim. Crust leads round 2, which is open.

## Bounties

Bounties pay for independent replays, reviews and offline research. The live board is [bounty.crust.trade](https://bounty.crust.trade), and [BOUNTIES.md](BOUNTIES.md) is the generated copy in this repository.

As of the board sync on 2026-12-24, the pool has **41 slots worth 10.25 SOL**, at 0.25 SOL (or the USDC equivalent) per slot:

| Status | Slots | Amount |
| --- | ---: | ---: |
| Open for activation | 7 | 1.75 SOL |
| Active (in progress or awaiting review) | 10 | 2.50 SOL |
| Accepted, awaiting payout | 24 | 6.00 SOL |
| Paid | 0 | 0.00 SOL |

**Round 3** opened five slots, `R3-01` to `R3-05`, from [issue #321](https://github.com/Solizardking/Crust/issues/321) ([PR #322](https://github.com/Solizardking/Crust/pull/322)). `R3-02` and `R3-04` are accepted, and `R3-01`, `R3-03` and `R3-05` are active. They fund offline research on small synthetic reference models and receipts related to public Percolator, Lean-SVM and SIMD 0772 discussions. The baselines live in sibling repositories: [percolator-crust `crust` at `661d3f2`](https://github.com/Solizardking/percolator-crust/commit/661d3f23311dca4cea9a55fc648db2b30b1997d4) ([PR #29](https://github.com/Solizardking/percolator-crust/pull/29)) for the Percolator and Lean-SVM slots, and [crypto-notes `main` at `0a48c5b`](https://github.com/Solizardking/crypto-notes/commit/0a48c5bb0e06e9c346c5635406d912532f75fbc8) ([PR #10](https://github.com/Solizardking/crypto-notes/pull/10)) for the SIMD 0772 note. The active slots include Round 2 Crust-SVM work ([crust-svm#3 to #7](https://github.com/Solizardking/crust-svm/issues/3)) and the Rootbit × Crust ABI 1.0 slots ([#305](https://github.com/Solizardking/Crust/issues/305)).

**PqAI** has two open slots, `PQ-01` and `PQ-02`, in [issue #339](https://github.com/Solizardking/Crust/issues/339): a model of a SHRINCS signer's counter, and an independent review of the SHRINCS evidence.

To take part:

1. **Ask for activation before you start.** Comment on the bounty issue with the slot and your plan, and wait for a maintainer to activate you. Work started before activation does not count toward payment.
2. **Star and fork [Solizardking/Crust](https://github.com/Solizardking/Crust).** Link your fork in your claim comment. The [claim page](https://bounty.crust.trade/claim) checks for your star and fork before it takes your payout address.
3. **Submit, then get reviewed.** A maintainer reviews the submission and posts acceptance on the issue. After acceptance, submit your payout address on the claim page or DM @crustlanguage on X. Never post wallet addresses, keys or seed phrases publicly.

Round 3 submissions are due by **2027-01-06**. The board lists **2026-12-30** as the target payout date. A merged PR is not by itself a payout, and there is no escrow.

## Deployment

The prove, compile, check and bench commands run locally and never sign or send a transaction.

`crust solana` is the exception. It can create a keypair, request test SOL and deploy a compiled program to EdgeNet, Devnet or Mainnet. Mainnet deploys require `--confirm-mainnet`. The native targets are experimental and unaudited, so do not put real funds behind them.

<a id="ci-workflows"></a>

## Tests

```bash
python3 -m unittest -q
python3 -m unittest discover -s conformance/tests -p 'check_*.py' -q
```

Run an individual suite with `python3 -m unittest tests.test_compiler -v`. See [tests/README.md](tests/README.md) for the layout and optional dependencies.

CI also runs [finance regression](https://github.com/Solizardking/Crust/actions/workflows/finance-regression.yml), [native performance](https://github.com/Solizardking/Crust/actions/workflows/native-performance.yml) and [Solana readiness](https://github.com/Solizardking/Crust/actions/workflows/solana-readiness.yml) checks. Some run only when related files change.

## Feedback, security and license

Ideas and bug reports are welcome in [issues](https://github.com/Solizardking/Crust/issues). Code contributions are too: [CONTRIBUTING.md](CONTRIBUTING.md) has the terms. Report security problems privately through [SECURITY.md](SECURITY.md).

Copyright © 2026 Solana Clawd. The language and tools are licensed under [Apache 2.0](LICENSES/Apache-2.0.txt). The Crust name, logo, websites and hosted Studio are not. [LICENSING.md](LICENSING.md) explains the split. Crust is independent of the Solana Foundation and Solana Labs.

**Other languages:** [Deutsch](README.de.md) · [Español](docs/i18n/README.es.md) · [Français](docs/i18n/README.fr.md) · [中文](docs/i18n/README.zh-CN.md) · [日本語](docs/i18n/README.ja.md) · [한국어](docs/i18n/README.ko.md). Translations may lag behind this page.
