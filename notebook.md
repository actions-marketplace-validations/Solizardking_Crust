# Welcome to Crust 🦞

**Code without blind trust.** Crust is a proof-oriented, Rust-inspired programming language and standard library for blockchains and financial systems. Write down what your program should do, name the conditions under which it should do it, and make the evidence for each claim inspectable.

Crust has its own syntax, compiler, and standard library. Lean checks the formal claims. Rattle is a research reference, not the runtime.

## Start here

**Reading only?** Follow the example below, then see the [matched transfer benchmark](https://github.com/Solizardking/Crust/pull/47) or the [Crust Check release notes](https://github.com/Solizardking/Crust/releases/tag/v.1.0).

**Running the examples?** The repository is publicly viewable but proprietary, not open source. You may run them for free under the [evaluation license](https://github.com/Solizardking/Crust/blob/main/EVALUATION-LICENSE.md). Production use, redistribution and code contributions need separate written permission. Crust was formerly called Dionysus. New examples use `.crust`; some historical identifiers remain for compatibility. Use the formats documented for your version.

## 1. Try a payment policy without making a payment

Imagine an API that unlocks one response only when the **correct request** has the **correct payment** for the **correct recipient**, and only once. Here is the starter fixture in [native Crust syntax](https://github.com/Solizardking/Crust/blob/main/unlock.crust):

```text
policy unlock {
  chain solana.edgenet;
  asset sol;
  amount 1000000 lamports;
  recipient quote;
  finality finalized;
  pq_signature none;
  encryption none;
  boundary public_fixture;
  bind request;
}
```

The amount is 0.001 SOL in the fixture. `recipient quote` takes the expected recipient from the quote. `bind request` ties the evidence to that specific request. `public_fixture` uses synthetic evidence; the example does not check a real payment, open a wallet, or move funds. The two `none` fields explicitly say this example does not require PQ signatures or encryption.

With authorized source access, from the repository root with Python 3.10+:

```bash
python3 -m compiler check unlock.crust
python3 -m compiler compile unlock.crust --target ir-json --out unlock.ir.json
python3 core.py unlock.crust
```

**Expected:** The first synthetic receipt returns `accepted`. Reusing it returns `already_consumed`. This is deterministic fixture execution, not a chain receipt or Lean verdict.

To try the same workflow in a browser, run `python3 -m studio` and open the printed loopback address (normally `http://127.0.0.1:8040`). Try a wrong amount, wrong recipient, insufficient finality, and replay. Inspect the compiler's intermediate representation (IR) and download the fixture evidence. Studio can generate Lean obligations; it does not run the Lean kernel. See the [Studio quickstart](https://github.com/Solizardking/Crust/blob/main/docs/PUBLIC-QUICKSTART.md).

## 2. Take a claim to the checker

A **test** checks what happened with specific inputs. A **proof** checks a precise claim under stated assumptions. A **receipt** records which artifact and claim were checked. Those are three different things.

1. **Check:** Crust validates source syntax and types. The language includes typed functions, checked `u64` arithmetic, conditionals, matches, and standard-library helpers.
2. **Compile:** For a chain spec, Crust produces a Lean model and a manifest of named proof obligations. The statements and proof scripts in the spec are Lean text. The compactor removes source trivia while preserving tokens; this is not a bytecode optimization.
3. **Prove and verify:** A local Lean kernel checks the obligations. Crust records the result and axiom dependencies; verification replays evidence instead of trusting a receipt's headline.
4. **Keep the claim scoped:** A model proof is not a proof of the compiler, deployed bytecode, or the network. That next step needs a correspondence proof and matching executable evidence.

With the same authorization and [Lean 4.36.0](https://github.com/leanprover/lean4/releases/tag/v4.36.0) installed, try:

```bash
work="$(mktemp -d)"
python3 -m crustcli compile chains/examples/solana_transfer.crust --chain solana --with-compact --out-dir "$work" &&
python3 -m crustcli prove chains/examples/solana_transfer.crust --out "$work/solana.receipt.json" &&
python3 -m crustcli verify "$work/solana.receipt.json"
```

In this model, moving 30 units from balances of 100 and 50 yields 70 and 80. One goal checks that the total stays 150 in this example; others check rejection rules. The example replays **5/5** model obligations. Run `python3 -m crustcli gate` to replay the bundled corpus: **18/18** checked locally (Solana 5, Bitcoin 4, Ethereum 4, Zcash 5). These are bundled model goals, not 18 verified contracts.

## 3. One language, different chain models

| Chain | What the preview models | What it does not establish |
|---|---|---|
| Solana | Account ownership, balances and selected transfer rules; synthetic payment-policy replay | Full runtime, live settlement, TxV2 authorization, or SPL compatibility |
| Bitcoin | UTXO spending with an abstract script result; synthetic depth evidence | Full script, header, or consensus validation |
| Ethereum | Selected balance and storage transitions; synthetic finalized evidence | EVM execution or verified receipt inclusion |
| Zcash | Selected note-value and nullifier rules; a separate transparent fixture profile | Sapling key handling or shielded proof verification |

**One proposed architecture:** Ethereum records source provenance; Solana settles authenticated messages; Bitcoin anchors the evidence. The [omnichain prototype](https://github.com/Solizardking/Crust/pull/39) models Solana and Ethereum messages offline; it is not an operational bridge.

**Proof capsules:** One 33,938-byte prototype bundle includes the exact Crust source and ten standalone Lean files, five for each model. All ten were extracted and rechecked in Lean 4.36.0. The capsule was prepared, not inscribed. A Bitcoin Ordinals inscription would preserve bytes; it would not replace Lean or prove the software behind a deployment.

**Post-quantum lab:** Crust Shield uses a library-backed ML-DSA-44 detached signature demo with disposable keys; an explicit EdgeNet probe only checks the endpoint's reported genesis. [PQ Crust](https://github.com/Solizardking/Crust/pull/36) separately demonstrates hybrid Ed25519 + ML-DSA-44 checks offline. Neither makes this token program, bridge, or payment policy post-quantum on-chain.

## 4. What we measured

### Crust vs. Pinocchio: one matched CTC1 transfer

Same two 96-byte cells and same 24-byte instruction. Same signer, owner, writable, mint, nonce, epoch, and checked-arithmetic conditions. Both account states were checked after every case. All three builds matched **147/147** fixtures each: 65 accepts and 82 rejects.

| Implementation | Whole ELF | Successful transfer | Reject CU (min / median / max) |
|---|---:|---:|---:|
| Crust fixed lowering | 880 B | 95 CU | 4 / 90 / 90 |
| Pinocchio 0.10.2, opt-level=3 | 1,688 B | 127 CU | 4 / 120 / 120 |
| Pinocchio 0.10.2, opt-level=z | 2,056 B | 259 CU | 5 / 228 / 228 |

Against the best Pinocchio build tested, Crust's whole file was **47.9% smaller** and its successful transfer used **25.2% fewer compute units**. This is sBPF v3 under LiteSVM / Solders 0.29.0 on Linux x64. CU is metered execution, not elapsed time or a fee quote. Not every reject path was faster. The two implementations have different code-generation and linking strategies. Mint/burn, CPI, native PQ authorization, stock Agave, and real fees were not benchmarked. [Reproduction commands and source](https://github.com/Solizardking/Crust/pull/47).

For a closer look, named cases from that same replay cost **95 CU** on success, **90** on overflow, **87** on overdraft, **81** on wrong nonce, **39** on wrong mint, **36** on wrong authority, **31** on wrong owner, **26** on missing signer, and **12** on a short cell. These are specific fixture outcomes, not upper bounds. An earlier 18-case smoke replay was a separate run, not additional cases in the 147.

### Crust Token: 96 bytes of account data

[CTC1](https://github.com/Solizardking/Crust/pull/40) is a proposed balance cell that includes balance, mint, authority, replay nonce, and key epoch. Its raw record is **96 B vs. 165 B** for a legacy SPL Token account, or **41.82% smaller**. This excludes external registry storage and does not match the SPL account's feature set. PR #40 matched 4,401 arithmetic cases and passed 11 local tests. Its hybrid authorization fixtures are separate from the classical-only executable benchmark.

### Son of Anton: a porting experiment, not a vault

The [Anton canary](https://github.com/Solizardking/Crust/pull/44) emits a reproducible **384-byte** sBPF candidate for a stateless accounting transition. The later follow-up matched **782** local LiteSVM cases on the exact image and checked a scoped Lean instruction theorem. It does not implement vault accounts, PDA allocation, membership, deposits via CPI, closure, or custody. This evidence is not a deployment receipt.

## 5. Where to go next

- **Learn:** Read the [language guide](https://github.com/Solizardking/Crust/blob/main/docs/language.md) and the [proof notes](https://github.com/Solizardking/Crust/blob/main/P1.md). Try changing one fixture condition and explain why the result changes.
- **Reproduce:** Follow the [benchmark README](https://github.com/Solizardking/Crust/blob/main/benchmarks/ctc1-pinocchio/README.md). Keep the workload and runtime fixed; report failures and regressions as well as wins.
- **Contribute:** Crustaceans everywhere are welcome to share non-sensitive feedback, suggest examples, and request authorization for code contributions. Read the [contribution guide](https://github.com/Solizardking/Crust/blob/main/CONTRIBUTING.md) and use the [private process for security reports](https://github.com/Solizardking/Crust/blob/main/SECURITY.md). Never paste real keys or private witnesses into an example.
