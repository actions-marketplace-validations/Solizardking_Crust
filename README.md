<div align="center">

# CRUST 🦞

### Code without blind trust.

**The proof-oriented language behind PQai, built for verifiable AI and blockchain policy.**

Solana-first · Five chain models · Checked arithmetic · Proofs you can replay yourself

[![Preview checks](https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml/badge.svg)](https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml)

[The numbers](#the-numbers) · [Solana/SVM](#crust-for-solanasvm-developers) · [Quickstart](#quickstart) · [Docs](docs/INDEX.md) · [Five chains](#five-chains-one-language) · [Benchmarks](#benchmarks) · [Language](docs/language.md) · [Join in](#crustaceans-everywhere)

**Developer preview** — publicly viewable, proprietary software.

</div>

---

Most smart-contract bugs are claims nobody checked. Crust makes the claim part
of the program: you write the logic, state what must hold, and get an artifact
with evidence anyone can replay. Small native Solana programs, a Lean kernel
for the proofs, and no wallet, key or RPC needed to try any of it.

## The numbers

Every figure below comes from a receipt committed in this repository, with the
command to reproduce it. Each links to its scope; read that before quoting one.

| What | Result | Against | Evidence |
|---|---|---|---|
| Draft AMM, 802 LiteSVM swaps | **77 / 85 CU** at the u32 boundary; mean CU lower on **8 of 8** pool sizes | Rootbit 3.5 candidate: 118 CU boundary; 121.00–180.16 mean CU | [Draft AMM](#draft-amm-802-swaps-against-rootbit-35) |
| 14 finance workloads, one sBPF ELF | **154.41 mean CU**, lower on **140,000 of 140,000** cases | Rootbit v2.5.0: 237.24 mean CU (34.9% higher) | [Finance](#native-finance-all-14-workloads-against-rootbit) |
| Same suite, fresh inputs incl. rejections | Cheaper on **274,400 of 274,400** paired cases, 0 output mismatches | Rootbit v2.5.0, same VM | [Sweep receipt](native/receipts/finance-full-14-op-sweep.json) |
| Token transfer (CTC1) | **880 B, 95 CU** | Pinocchio 0.10.2: 1,688 B, 127 CU | [Matched replay](benchmarks/ctc1-pinocchio/README.md) |
| Checked 5-term dot product | **664 B, 41.876 CU kernel = the instruction floor** (1.000×) | Its own first lowering: 904 B, 1.716× floor | [Dot product](#checked-dot-product-at-the-instruction-floor) |
| Matrix and training kernels | Fastest on **7 of 7** CPU workloads on one machine | Candle, NumPy, PyTorch | [Crust ML](#crust-ml-faster-than-pytorch-numpy-candle-and-boros-checked-before-it-runs) |
| Shipped-bytes proofs | 2 opcodes and every unknown opcode proved for **all 2^576 inputs** | The ELF's own specification | [Crust Verify](#crust-verify-proofs-about-the-shipped-bytes) |
| Chain models | **5 chains, 23 obligations**, kernel-checked by Lean 4.36.0 | n/a | [Five chains](#five-chains-one-language) |
| Crustacean messaging | **20 of 20** chain pairs routed offline, 80 misroutes and every replay refused, 25 obligations proved | n/a | [Crustacean](docs/omnichain-messaging.md) |

These are local development measurements on pinned toolchains and synthetic
inputs. None is a leaderboard result, an audit, or a statement about live
fees. Nothing here is deployed.

## Start here

- **Agent onboarding.** Fetch [CRUST.md](CRUST.md) or
  [https://crust.lean.trading/CRUST.md](https://crust.lean.trading/CRUST.md)
  for the pinned CTC1 pipeline, language quick reference, and required report.
- **Ten minutes, your chain.** [Coming to Crust](docs/COMING-FROM.md) maps
  Solana, Bitcoin, Ethereum and Zcash habits onto Crust and ends with a
  Lean-verified receipt.
- **Call CTC1 from Rust in under 10 minutes.** The
  [CTC1 Rust quickstart](docs/ctc1-rust-quickstart.md) builds the transfer
  program, runs a typed Rust client in LiteSVM, and writes a receipt. No
  wallet, RPC, or rewrite. There is a [TypeScript client](sdk/ctc1/README.md)
  too.
- **Run a native Solana token transfer.** The [CTC1 quickstart](benchmarks/README.md#native-solana-compute)
  builds sBPF, moves 30 fixture units, then shows a stale nonce rejected in
  LiteSVM.
- **Keep an Anchor client.** [Import an Anchor IDL](docs/anchor-idl.md) to a
  Crust skeleton, ABI manifest, and replay stub.
- **Take the guided tour.** The [public notebook](notebook.md) walks through
  the language, the proof workflow and the Pinocchio comparison.
- **Reproduce a benchmark.** [All recipes](benchmarks/README.md).
- **See where it is going.** [EdgeNet and PQ roadmap](docs/EDGENET-PQ-ROADMAP.md)
  separates what is tested today from what still needs network rehearsal.

The source is proprietary. Read the [license](LICENSE) before running or
contributing code. Public visibility is not a grant of rights.

A full map of guides, native evidence, benchmarks, and tools is in
[docs/INDEX.md](docs/INDEX.md).

## Crust for Solana/SVM developers

Crust sits **beside Rust**, as a checked kernel and verification layer.
Use Anchor, Pinocchio, or native Rust for programs that need a general
Solana toolchain. Use Crust when you want a small, audited sBPF image,
checked `u64` arithmetic, and evidence you can replay locally.

What that means in this preview:

- Fourteen experimental native sBPF v3 targets. Each admits one source
  shape and refuses the rest. This is not general Solana compilation,
  SPL compatibility, or a network deployment.
- Fixed lowerings emit reviewed images from audited profiles.
  `sbpf-wide-expr` and `sbpf-draft-amm` are bounded source-driven
  emitters. Hello, PDA/CPI, payment, and vault targets take a greeting
  or seed literal on a fixed ABI.
- Lean proofs, LiteSVM receipts, and shipped-byte checks are separate.
  A successful `crust build` is not a bytecode proof.

List the native targets and their accepted source shapes:

```bash
python3 -m crustcli build --list-targets
```

Build the CTC1 transfer either way; both commands emit the same 880-byte
ELF:

```bash
python3 -m crustcli build stdlib/token.crust --target sbpf --kernel token --out /tmp/token.so
python3 -m crustcli compile stdlib/token.crust --target sbpf-token --out /tmp/token.so
```

Replay that transfer locally after installing the pinned Solders wheel
(`native/requirements-replay.txt`):

```bash
python3 -m native.token_replay /tmp/token.so
```

Nothing above needs a wallet, RPC, or live transaction. Devnet remains
blocked: the transfer program cannot create token cells, so the replay
supplies fixtures.

Keep an existing Anchor client, or check a compiled ELF beside Rust:

```bash
python3 -m crustcli idl-import fixtures/anchor/draft_amm.idl.json --check
python3 -m crustcli compile native/examples/counter.crust --target sbpf-counter --out /tmp/counter.so
python3 -m crustcli verify-artifact /tmp/counter.so --abi counter --json --out /tmp/counter.receipt.json
```

`idl-import` (alias `anchor-skeleton`) writes a Crust skeleton and ABI
manifest; it does not compile sBPF. `verify-artifact` records only the
replay and symbolic checks that actually ran. See
[docs/anchor-idl.md](docs/anchor-idl.md) and
[docs/verify-artifact.md](docs/verify-artifact.md).

### Sixteen starters

`crust templates` lists the 16 `crust new` starters. Generate one, then
compile or prove it with the target printed by `templates`:

```bash
python3 -m crustcli templates
python3 -m crustcli new solana-token --out /tmp/token.crust
python3 -m crustcli new solana-hello --greeting "Hello, Crust on Solana!" --out /tmp/hello.crust
python3 -m crustcli new solana-finance-full --out /tmp/finance_amm.crust
python3 -m crustcli new solana-spec --out /tmp/spl_transfer.crust
python3 -m crustcli compile /tmp/spl_transfer.crust --chain solana --out-dir /tmp/spl-transfer
```

| Starter | Chain | Typical next step |
| --- | --- | --- |
| `solana-token` | Solana | `crust build … --target sbpf --kernel token` |
| `solana-supply` | Solana | `--kernel token-supply` |
| `solana-lifecycle` | Solana | `--kernel lifecycle` |
| `solana-hello` | Solana | `--kernel hello` |
| `solana-counter` | Solana | `--kernel counter` |
| `solana-vault` | Solana | `--kernel ctc1-vault` (local fixture) |
| `solana-pda-cpi` | Solana | `--kernel pda-cpi` |
| `solana-finance` | Solana | `--kernel finance` |
| `solana-finance-full` | Solana | `--kernel finance-full` |
| `solana-anton` | Solana | `--kernel anton` |
| `solana-policy` | Solana | `crust check` / Studio fixture |
| `solana-spec` | Solana | `crust compile --chain solana` then `prove` |
| `bitcoin-payment` | Bitcoin | chain spec → Lean obligations |
| `ethereum-counter` | Ethereum | chain spec → Lean obligations |
| `zcash-sapling` | Zcash | chain spec → Lean obligations |
| `omnichain-bridge` | Omni | `crust omni` offline routing |

Native starters still require the matching source shape. Chain specs
produce model-level Lean packages, not on-chain programs.

### CI workflows

Badges report the latest GitHub Actions result for each workflow file.
Path-filtered jobs stay idle until a matching change lands.

| Workflow | Status | Runs on |
| --- | --- | --- |
| Preview checks | [![Preview checks](https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml/badge.svg)](https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml) | pull requests and `main`; offline unit, conformance, and Shield checks |
| CTC1 Rust developer preview | [![CTC1 Rust developer preview](https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml/badge.svg)](https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml) | pull requests and `main`; builds CTC1, runs the Rust LiteSVM fixtures, and checks the receipt |
| Anton canary replay | [![Anton canary replay](https://github.com/Solizardking/Crust/actions/workflows/anton-canary.yml/badge.svg)](https://github.com/Solizardking/Crust/actions/workflows/anton-canary.yml) | pull requests and `main` |
| Native performance preview | [![Native performance preview](https://github.com/Solizardking/Crust/actions/workflows/native-performance.yml/badge.svg)](https://github.com/Solizardking/Crust/actions/workflows/native-performance.yml) | pull requests that touch compiler, CLI, native, or SDK paths |
| Finance regression | [![Finance regression](https://github.com/Solizardking/Crust/actions/workflows/finance-regression.yml/badge.svg)](https://github.com/Solizardking/Crust/actions/workflows/finance-regression.yml) | matching pull requests, nightly, and dispatch |
| Solana readiness | [![Solana readiness](https://github.com/Solizardking/Crust/actions/workflows/solana-readiness.yml/badge.svg)](https://github.com/Solizardking/Crust/actions/workflows/solana-readiness.yml) | matching pull requests and dispatch |
| Agave canary | [![Agave canary](https://github.com/Solizardking/Crust/actions/workflows/agave-canary.yml/badge.svg)](https://github.com/Solizardking/Crust/actions/workflows/agave-canary.yml) | matching pull requests |
| Agave token lifecycle | [![Agave token lifecycle](https://github.com/Solizardking/Crust/actions/workflows/agave-lifecycle.yml/badge.svg)](https://github.com/Solizardking/Crust/actions/workflows/agave-lifecycle.yml) | matching pull requests and dispatch |
| Workbench | [![Workbench](https://github.com/Solizardking/Crust/actions/workflows/workbench-check.yml/badge.svg)](https://github.com/Solizardking/Crust/actions/workflows/workbench-check.yml) | matching pull requests |
| Alpha checks | [![Alpha checks](https://github.com/Solizardking/Crust/actions/workflows/alpha-check.yml/badge.svg)](https://github.com/Solizardking/Crust/actions/workflows/alpha-check.yml) | matching pull requests and dispatch |
| Action smoke | [![Action smoke](https://github.com/Solizardking/Crust/actions/workflows/action-smoke.yml/badge.svg)](https://github.com/Solizardking/Crust/actions/workflows/action-smoke.yml) | matching pull requests |
| Release preview | [![Release preview](https://github.com/Solizardking/Crust/actions/workflows/release-build.yml/badge.svg)](https://github.com/Solizardking/Crust/actions/workflows/release-build.yml) | matching pull requests and dispatch; does not publish a GitHub Release |
| E2B sandbox CI | [![E2B sandbox CI](https://github.com/Solizardking/Crust/actions/workflows/crust-e2b-ci.yml/badge.svg)](https://github.com/Solizardking/Crust/actions/workflows/crust-e2b-ci.yml) | pull requests; falls back to local unit tests when the E2B secret is unset |
| Solana playground deploy | [![Solana playground deploy](https://github.com/Solizardking/Crust/actions/workflows/solana-deploy.yml/badge.svg)](https://github.com/Solizardking/Crust/actions/workflows/solana-deploy.yml) | dispatch only; not part of the default preview |
| Bounty payout preparation | [![Bounty payout preparation](https://github.com/Solizardking/Crust/actions/workflows/bounty-payout-prepare.yml/badge.svg)](https://github.com/Solizardking/Crust/actions/workflows/bounty-payout-prepare.yml) | dispatch only, on `main` |

Passing CI establishes the checks named in each workflow. Read each
workflow's scope before treating a green run as more than those checks.

## Quickstart

With authorization under the [repository terms](LICENSE), use Python 3.10+
from the repository root:

```bash
python3 -m compiler check unlock.crust
python3 -m compiler compile unlock.crust --target ir-json --out unlock.ir.json
python3 core.py unlock.crust
python3 -m studio
```

The sample executes against synthetic Solana EdgeNet evidence, accepts an exact
payment, then refuses a replay of that receipt. The Studio prints its local
address, `http://127.0.0.1:8040`.

### A first Crust policy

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

This is native Crust syntax. The policy is a synthetic fixture, not an on-chain program.
Crust also has typed function declarations, checked `u64` arithmetic,
conditionals, matches, and a language-authored standard library. See the
[language guide](docs/language.md).

## Five chains, one language

One language, a separate execution model per chain, each written in Lean and
checked by its kernel. The models share no consensus assumptions.

| You write today | Start with | Strongest result today |
|---|---|---|
| Anchor / Pinocchio | `chains/starter/spl_transfer.crust` | Native sBPF: 880 B transfer at 95 CU; mint/burn at 97/95 CU; 14 finance workloads in one 10,184 B ELF |
| Bitcoin Script | `chains/starter/bitcoin_payment.crust` | Kernel-checked value conservation |
| Solidity / Vyper | `chains/starter/eth_owned_counter.crust` | Kernel-checked owner gate and balance conservation |
| Zcash | `chains/starter/sapling_policy.crust` | Fee/value arithmetic and spent-note gate |
| Cardano (Aiken / Plutus) | `chains/examples/cardano_spend.crust` | Kernel-checked eUTXO spend: value conservation, validator gate, validity window, missing input |

| Target | Available today | Not implemented |
|---|---|---|
| Solana EdgeNet | Native sBPF fixed lowerings in LiteSVM, offline execution, receipt reconstruction, replay refusal, read-only genesis probe | Network deployment, TxV2 verification, live settlement |
| Bitcoin | UTXO model and proofs, synthetic depth fixture | Header/UTXO validation and settlement |
| Ethereum | Account model and proofs, synthetic finalized-evidence interface | EVM execution and receipt proof verification |
| Zcash | Note/nullifier model and proofs, transparent depth fixture | Sapling viewing keys, shielded notes and proof verification |
| Cardano | eUTXO model and proofs (validator verdict is an input) | Plutus/UPLC evaluation, native tokens, staking, settlement |

### Crustacean: the chains talk

Crustacean is Crust's message layer. One `chain omni;` rule compiles to all
five chain models, and the same five admission theorems are proved against
each: an unverified message, an untrusted emitter, a wrong destination and a
replay are refused; an eligible message is accepted. In the offline demo an
86-byte frame crosses all 20 ordered chain pairs, the 80 wrong inboxes refuse
it, and one value travels a ring through all five chains.

```bash
out=$(mktemp -d)
python3 -m crustcli omni chains/omni/message.crust --out-dir "$out/build"
python3 -m chains.omni.roundtrip "$out/build"
```

This is the first concrete milestone toward a universal policy language, not
a claim that every chain runs Crust today. It is offline routing between
models: no bridge, light client, signature, token or network call, and the
transport verdict is a fixture input. [Scope and path to testnet](docs/omnichain-messaging.md).

## Benchmarks

### Draft AMM: 802 swaps against Rootbit 3.5

[PR #117](https://github.com/Solizardking/Crust/pull/117) changed the
`sbpf-draft-amm` lowering only. The AMM source, ABI, inputs, and measurement
code stayed the same. One source-compiled binary is used for every case:

```bash
python3 -m crustcli compile native/examples/draft_amm.crust --target sbpf-draft-amm --out draft_amm.so
```

That image is **5,936 bytes**, SHA-256
`7b335bc3ed31adaa714c5503b46ad2d2f3bc80a98bcc3f5908a809f0262f2f8a`.
The previous [PR #117](https://github.com/Solizardking/Crust/pull/117) image
was 5,216 bytes. Rootbit 3.5 candidate remains smaller at 2,392 B in the
0sumTX package.

The 802-swap run is two one-unit boundary swaps plus eight pool sizes of
100 swaps each. Crust CU is from local solders 0.29.0 LiteSVM. Rootbit CU
and the Crust #112 baseline come from the pinned
[0sumTX `pool-sizes.csv`](https://github.com/0sumTX/rootbit-amm-replay/blob/443a66affb037ba8a357e188c9227373f999d4f2/results/pool-sizes.csv)
(Rootbit v3.5 candidate, default build, LiteSVM 0.13.1). This replay does
not load a Rootbit ELF. Receipt:
[`native/receipts/draft-amm-802.json`](native/receipts/draft-amm-802.json).

![One-unit swaps at the u32 boundary: Crust main 77 and 85 CU, Rootbit 3.5 118 CU](benchmarks/graphics/draft-amm/boundary-swaps.png)

| Starting Y | Crust #112 | Rootbit 3.5 | Crust main |
| --- | ---: | ---: | ---: |
| `4,294,967,295` (`2^32 − 1`) | 106 CU | 118 CU | **77 CU** |
| `4,294,967,296` (`2^32`) | 139 CU | 118 CU | **85 CU** |

X starts at 5,000,000,000. The swap amount is 454,805,675. The challenge
target on the second swap was ≤ 117 CU. Both products fit in 64 bits.

![Mean CU across eight pool sizes: Crust main lower than Rootbit 3.5 on every size](benchmarks/graphics/draft-amm/pool-sizes.png)

| Pool (each side) | Crust #112 mean CU | Rootbit 3.5 mean CU | Crust main mean CU | W/T/L vs Rootbit |
| --- | ---: | ---: | ---: | ---: |
| 500K | 109.50 | 121.00 | **78.00** | 100/0/0 |
| 5M | 109.50 | 121.00 | **78.00** | 100/0/0 |
| 50M | 109.50 | 121.00 | **78.00** | 100/0/0 |
| 500M | 109.50 | 121.00 | **78.00** | 100/0/0 |
| 5B | 130.29 | 121.00 | **83.04** | 100/0/0 |
| 50B | 206.81 | 176.25 | **167.50** | 99/0/1 |
| 500B | 209.79 | 179.37 | **176.46** | 84/0/16 |
| 5T | 211.68 | 180.16 | **179.05** | 65/0/35 |

Mean CU is lower than Rootbit 3.5 on every pool size, and lower than
Crust #112 on every pool size. W/T/L is per swap: 50B, 500B and 5T still
include swaps where Rootbit used fewer CU. All 802 swaps matched the
expected pool state.

The CU drop comes from general sBPF lowering, not AMM source or ABI edits:
`lddw` for 64-bit constants; a 64-bit product fast path whenever
`a * b < 2^64`, including when one factor exceeds `u32`; a 32×64 product
when exactly one factor is below `2^32`; exact wide 128-bit mul/div that
keeps `vn0` in a register; constant-fee mul/div when the product fits;
and fewer stack spills.

Read these numbers with their scope. This is a local LiteSVM measurement
on synthetic virtual reserves. The in-repo 100-swap fixture at 500K also
reports mean **78.0 CU**
([receipt](native/receipts/draft-amm-replay.json)). The independent 0sumTX
LiteSVM 0.13.1 Draft Compare rerun of this ELF is still a separate check.
This is not a leaderboard result, a formal proof of the emitted bytes, or a
deployment. Do not compare these CU figures with the 14-op finance suite.

Reproduce: [benchmarks/draft-amm-802](benchmarks/draft-amm-802/README.md).
Graphics: [benchmarks/graphics/draft-amm](benchmarks/graphics/draft-amm/).

### Native finance: all 14 workloads against Rootbit

All 14 financial workloads in [Rootbit's](https://github.com/SrMessiSOL/rootbit)
benchmark compile from Crust to **one native sBPF ELF of 10,184 B**, with no
Rootbit code linked. Rootbit v2.5.0's own 14-op build is 10,248 B. Rootbit's
unmodified Rust harness (LiteSVM 0.18.1) replayed the full official corpus,
140,000 accepted cases, and asserted the full output account on each.
**Crust used fewer compute units on all 140,000 paired cases** (0 ties, 0
losses): 154.41 mean CU vs 237.24, or 34.9% lower.

![140,000 cases, 140,000 wins](marketing/crust-vs-rootbit-140000.webp)

| Workload (opcode) | Crust mean CU | Rootbit v2.5.0 mean CU | Lower by |
| --- | ---: | ---: | ---: |
| Wallet (1) | 57.14 | 112.27 | 49% |
| Claim (2) | 142.32 | 233.63 | 39% |
| Swap, input fee (3) | 218.79 | 416.42 | 47% |
| Swap, output fee (4) | 214.37 | 418.77 | 49% |
| Add Liquidity (5) | 371.55 | 471.80 | 21% |
| Remove Liquidity (6) | 206.03 | 251.88 | 18% |
| Pump Curve (7) | 397 | 465.69 | 15% |
| Fee Schedule (8) | 182.55 | 468.68 | 61% |
| Vesting (9) | 52.57 | 68.01 | 23% |
| Vault Coverage (10) | 50 | 53 | 6% |
| Rent Transition (11) | 60.63 | 73.72 | 18% |
| Compute Budget (12) | 66.38 | 95.21 | 30% |
| Priority Cost (13) | 88 | 120.50 | 27% |
| Block Fit (14) | 54.40 | 71.85 | 24% |

The wide operations use Crust's exact 128-bit `muldiv` and ceiling, with
cheaper exact forms where the bounds allow (10^9 and 10^18 splits, a shared
two-share path, an add-liquidity identity that skips a division). sBPF v3
internal calls share that code across operations, which keeps the full suite
smaller than the Rootbit v2.5.0 build measured here.

Read these numbers with their scope. This is a development measurement on
the pinned harness, not a leaderboard result. The evidence is differential:
the full corpus, plus a 28,000-case fresh lane with rejections, boundary
values and unknown opcodes (0 mismatches). Run head to head against Rootbit's
own ELF on those fresh inputs, both agree on every output and Crust is cheaper
on every one of the 27,440 paired cases, rejections included
([details](native/FINANCE-FULL.md#head-to-head-on-fresh-inputs)). That is
sampling, so it shows "every case tried", not "every possible input". It is not a formal proof, and
the source profiles are fixed lowerings, not general compilation.

**Wider sampling since.** A five-seed sweep ran 280,000 fresh cases on both
binaries in one LiteSVM: 0 output mismatches, and Crust was cheaper on all
154,691 accepted and all 119,709 rejected paired cases
([receipt](native/receipts/finance-full-14-op-sweep.json)). The narrowest
margin was 1 CU, on a rejected Add Liquidity. The nightly gate repeats this on
448,000 cases (439,040 paired) and fails on any tie or loss
([receipt](native/receipts/finance-full-14-op-nightly.json)).

**Rootbit has moved on.** These figures are against Rootbit v2.5.0
(commit `e582f7d`). Rootbit has since published smaller builds, 8,840 B for
v3.4 and 8,392 B for v3.5, both smaller than Crust's 10,184 B. Crust has not
been measured against them here; a jointly frozen replay is being arranged in
[rootbit PR 5](https://github.com/SrMessiSOL/rootbit/pull/5). No claim is
made about the newer versions.

Details, receipts and exact replay commands:
[all 14 in one ELF](native/FINANCE-FULL.md) ([harness receipt](native/receipts/finance-full-14-op.json),
[fresh lane](native/receipts/finance-full-14-op-fresh.json)) ·
earlier partial ports: [six-op](native/FINANCE-PORT.md), [wide muldiv, Claim and Wallet](native/FINANCE-WIDE.md).

### Checked dot product at the instruction floor

A dot product is five multiplies and four adds. On Solana every sBPF
instruction costs one compute unit, so the cost can be counted exactly rather
than timed. The floor for the checked kernel is 19 instructions of loads,
multiplies and adds, plus 4 per overflow-checked multiply (1 when its left
factor is 0) and 4 for the checked adds: **41.876 CU on average** over the
1,716 accepted cases of a 2,000-case seeded run.

| Lowering | Mean CU | Kernel CU | Kernel ÷ floor | ELF |
|---|---:|---:|---:|---:|
| v0: copy every parameter to the frame | 94.876 | 71.876 | 1.716 | 904 B |
| v1: read parameters where used | 74.876 | 51.876 | 1.239 | 744 B |
| **v2: one expression, operands in registers** | **64.876** | **41.876** | **1.000** | **664 B** |
| Q9 fixed point, 128-bit products | 303.639 | 280.639 | n/a | 2,248 B |

Mean CU includes a fixed 23 CU of account guards, store and exit. Each step
removes an exact, predictable amount: 20 CU for the ten parameter copies, then
10 CU for the five spilled products. All four agree with the interpreter on
every case, including the 284 that overflow and trap.

```bash
python3 native/dot_bench.py --asm
python3 -m crustcli compile native/examples/dot5.crust --target sbpf-wide-expr --out /tmp/dot.so
python3 -m crustcli cu-report /tmp/dot.so
```

`cu-report` is a static sBPF ELF profiler: size, path CU bounds, spills and
calls. It does not replace the LiteSVM measurement. [Usage](docs/cu-report.md).

Rootbit programs can lower supported kernels through Crust, audit the
sBPF, and compare frozen LiteSVM inputs with
[`crust rootbit-compile`](docs/rootbit-bridge.md). Gzip packaging shrinks
download size only; runtime CU changes only when the lowering changes.

The source is one line, [`native/examples/dot5.crust`](native/examples/dot5.crust).
This is a fixed-shape expression lowering with at most ten `u64` inputs, not a
loop or vector compiler. [Method](docs/dot-product-cu.md).

### Token transfer against Pinocchio

| Build | Stripped ELF | Accept CU |
|---|---:|---:|
| **Crust fixed lowering** | **880 B** | **95** |
| Pinocchio 0.10.2, opt-level=3 | 1,688 B | 127 |
| Pinocchio 0.10.2, opt-level=z | 2,056 B | 259 |

Against the better Pinocchio build, Crust is 47.9% smaller and uses 25.2%
fewer CU on a successful transfer, across 147 matched cases. One workload,
not a framework ranking: Crust emits a bespoke minimal ELF, and no SPL
compatibility or fee saving follows. [Recipe and limits](benchmarks/ctc1-pinocchio/README.md).

### Crust ML: faster than PyTorch, NumPy, Candle and Boros, checked before it runs

![Crust is fastest on all seven Boros CPU workloads on the same machine](marketing/boros/crust-ml-same-machine.webp)

Crust now generates binary64 matrix-product and training kernels for fixed
shapes. Before a kernel is compiled, [`verify/lanes.py`](verify/lanes.py)
proves that every SIMD lane adds its products in the same order as the plain
scalar loop; an edit such as `acc = acc + acc` is rejected with the first
output it breaks. Exact kernels produce output bits identical to the
references Boros recorded for its own run.

On the seven CPU workloads the [Boros](https://github.com/Solizardking/boros)
framework publishes, measured on one machine over 18 rounds
([receipt](ml/receipts/boros-comparison.json)):

| Workload | Crust (µs) | Candle | NumPy | PyTorch | Boros, published |
| --- | ---: | ---: | ---: | ---: | ---: |
| Matrix product 13 × 17 × 11 | **0.26** | 0.91 | 1.23 | 1.75 | 0.30 |
| Matrix product 32 × 32 × 32 | **0.87** | 2.46 | 1.98 | 2.63 | 1.80 |
| Matrix product 64 × 64 × 64 | **6.46** | 14.57 | 7.93 | 8.17 | 14.26 |
| 20 SGD steps, 4 × 3 × 2 | **0.78** | 70.42 | 168.06 | 459.86 | 2.98 |
| 20 SGD steps, 32 × 16 × 8 | **6.82** | 104.10 | 209.71 | 485.82 | 15.13 |
| Reverse mode, 4 × 3 × 2 | **0.83** | 252.22 | n/a | 1557.34 | 11.17 |
| Reverse mode, 32 × 16 × 8 | **12.20** | 338.28 | n/a | 1549.01 | 45.05 |

Against all ten rows of Boros's benchmark table, Crust's bit-exact kernels
are ahead on every one ([graphic](marketing/boros/crust-vs-boros-ten-rows.webp)).

Read with the scope: Boros was not rebuilt here; its figures are its published
medians on an Intel Core i5-14400, and Crust ran on a slower 2.1 GHz Xeon. The
two larger products in the first table use a fused multiply-add lane checked
by tolerance, as the other frameworks are; every other Crust result is
bit-exact. Against Boros, five of the ten Crust results use AVX-512, which the
Boros machine lacks. With AVX2 only, Crust is ahead on all ten rows relative to
the same C and Candle controls, and ahead in raw time on six. Details:
[ml/README.md](ml/README.md).

### Crust Verify: proofs about the shipped bytes

[`verify/sbpf.py`](verify/sbpf.py) executes the finance ELF symbolically, with
all nine instruction words unconstrained, and asks Z3 for any input on which
the program and its specification disagree. Other sBPF ELFs can be checked
against a declared ABI with [`crust verify-artifact`](docs/verify-artifact.md). For **Block Capacity, Vault
Coverage and every unknown opcode, there is none**: the bytes match the
specification for all 2^576 instruction inputs, not a sample
([receipt](verify/receipts/finance-proofs.json)). The other five six-op
kernels are not yet decided within a ten-minute solver limit and are not
claimed. Flip one comparison in the binary and the prover returns an input the
edited program gets wrong, which the tests replay to confirm. The sBPF model is
checked against LiteSVM; the compiler and compute units are outside the proof.

## Native Solana

### What works today

Everything here runs locally with fixture keys. Nothing is deployed.

| Piece | Status | Evidence |
| --- | --- | --- |
| CTC1 token transfer | 880 B sBPF, 95 CU | [Rust developer preview](docs/ctc1-rust-quickstart.md); [Matched replay against Pinocchio](benchmarks/README.md#native-solana-compute); [exact-ELF refinement](docs/ctc1-refinement-plan.md), kernel-checked in Lean by `native/check_ctc1_certificate.sh` |
| CTC1 mint and burn | 97 / 95 CU | [Replay fixtures and model theorems](docs/crust-token-native.md); no exact-ELF proof yet |
| PDA-signed payout vault | Caller signs a CPI into the unchanged transfer program | [Replay with atomic rollback](native/CTC1-VAULT.md) |
| Parameterized vault candidate | Explicit controller, token program and counter addresses; one-time initializer | [12 LiteSVM cases and 5 Lean model theorems](native/CTC1-VAULT.md#parameterized-candidate-still-offline); the emitted caller is not proved |
| TypeScript client | Generated for the CTC1 transfer | [sdk/ctc1](sdk/ctc1/README.md) |
| Rust client | Typed CTC1 transfer encoding, LiteSVM fixtures, scoped receipt | [sdk/ctc1-rs](sdk/ctc1-rs/README.md) · [quickstart](docs/ctc1-rust-quickstart.md) |
| Finance workloads | All 14 native in one 10,184 B ELF; every corpus and fresh head-to-head case below Rootbit's CU | Table above |
| Checked arithmetic | `+ - * / %` lowered natively with overflow traps; 5-term dot product in 664 B at its instruction floor | [Method and receipt recipe](docs/dot-product-cu.md) |
| Finance proofs | Block Capacity, Vault Coverage and unknown opcodes proved for all inputs on the shipped bytes | [Crust Verify](verify/receipts/finance-proofs.json) |

**Devnet is still blocked.** The 880-byte transfer program cannot create or
initialize token cells, so the replays supply them locally. The next steps
are an authorized initializer with supply accounting, then a recheck of the
exact binaries before any rehearsal.

### Solana developer practice lab

Run the [offline practice lab](examples/solana-practice/README.md) to replay the native CTC1 lifecycle, check SDK PDA vectors, test detached ML-DSA-44 artifact verification, and try Crust policies for NFTs, agents, perps and Bunker Mode. Only the token lifecycle runs in LiteSVM; the remaining exercises have separately labeled scopes.

### Native Solana PDA + CPI probe

[Build and replay the prototype](native/PDA-CPI.md): the Crust CLI emits
a 1,208-byte sBPF v3 caller that derives a canonical PDA and uses it to sign
a local CPI. See the [LiteSVM receipt](native/receipts/pda-cpi-litesvm.json).
This is fixed lowering, not general PDA/CPI syntax or a network deployment.

## The Crust manifesto

The future of financial software should be inspectable, not a leap of faith.
Crust brings the clarity of a strongly typed, Rust-inspired language together
with formal specifications, explicit trust boundaries, and a Solana-first
execution model.

- **Express the intent.** Write policy and financial logic in native Crust.
- **Make the boundaries explicit.** Distinguish chain identity, units, finality,
  post-quantum authorization, and encryption. Unsupported protections reject;
  they never silently fall back.
- **Check the result.** Produce deterministic artifacts and replayable fixture
  receipts. Generate proof obligations for an independent Lean checker.
- **Keep control local.** The preview requires no wallet, custody, or live
  transaction submission.

Crust is its own language, compiler, and standard library. Lean checks formal
properties; Rattle is a research reference, not the runtime or implementation.

## The Crust stack

```text
Crust source (.crust)
   |
   +--> Lexer / parser / type checker --> Typed IR --> Python backend
   |
   +--> Fixture runtime --> Deterministic receipt --> Offline reconstruction
   |
   +--> Generated Lean obligations --> Independent kernel replay (separate)

Crust Shield: detached PQ lab + opt-in, read-only EdgeNet identity probe
```

| Component | What it does |
|---|---|
| [Crust Compiler](compiler/) | Parses and type-checks original source; emits IR or Python. |
| [Crust Standard Library](stdlib/) | Typed amount, protection, chain-profile and receipt helpers. |
| [Crust Studio](studio/) | Local editor, target profiles, trace, IR, receipt and obligation downloads. |
| [Crust Prover](P0.md) | Small abstract Lean receipt/protection models; generated declarations require kernel replay. |
| [Crust Conformance](docs/receipt-conformance.md) | Reconstructs complete fixture receipts and separates proof requests, checker evidence, and anchors. |
| [Crust Shield](DEVELOPER-PREVIEW.md#shield-ml-dsa-44-and-edgenet) | Experimental library-backed ML-DSA-44 detached demo and separate EdgeNet genesis check. |

### Crust Studio

Learn by doing: edit the starter policy, type-check it, switch target profiles,
and compare a correct payment with wrong-amount, wrong-recipient,
wrong-finality, and replay fixtures. Download the resulting fixture record
or generated Lean declarations to inspect them independently.

The Studio is an authorized loopback preview, not a public hosting server.
Its prover console generates obligations; it does not run Lean or label
generated output as a kernel proof.

- [Studio quickstart](docs/PUBLIC-QUICKSTART.md)
- [Developer preview setup](DEVELOPER-PREVIEW.md)

### Crust Shield and EdgeNet

Install the pinned optional dependency in a virtual environment, then run:

```bash
python3 -m pip install -r requirements-pq.txt
python3 shield_edgenet.py demo
python3 shield_edgenet.py probe
```

The demo creates a disposable key and checks a detached synthetic ML-DSA-44
signature. The explicit probe asks the fixed EdgeNet endpoint for its genesis
hash. A matching response is a read-only identity check, not a consensus,
feature-activation, or payment proof. Neither command submits a transaction.
Encrypted payloads and PQ enforcement in live payment policies remain future work.

**PQ Crust:** [offline publisher attestations](docs/pq-artifact.md) and
[detached role-scoped ML-DSA-44 / hybrid signature verification](docs/pq-crust.md).
These are separate from chain-native authorization, encryption, and finality.

**Crust Core / Crust Token:** [compact token balance-cell preview](docs/crust-token.md)
with typed checked transfer arithmetic, explicit classical/hybrid detached
fixture authorization, and a Pinocchio performance roadmap. The [native transfer benchmark](https://github.com/Solizardking/Crust/pull/47)
is local and classical-only. It does not establish live fees, settlement or SPL compatibility.

## Verify the preview

```bash
python3 -m unittest -v
python3 -m unittest discover -s conformance/tests -p 'check_*.py' -v
```

The [Preview checks workflow](.github/workflows/preview-check.yml) runs the
offline suite on Python 3.10 and 3.12, target smokes, and the detached Shield
demo. [P0](P0.md) and [P1](P1.md) document separate Lean replay steps. Passing
tests establish their stated fixture and conformance checks, not compiler
correctness, deployed-bytecode equivalence, or production security.

[Run the compiler, prover, and client workflow](docs/verification-workflow.md).

## Crustaceans everywhere

**The shell is stronger together. 🦞** Builders, researchers, designers,
educators and developers across Solana, Bitcoin, Ethereum, Zcash and Cardano are
welcome to take part in the community.

- Solana builder? [Help shape Crust](https://github.com/Solizardking/Crust/issues/102):
  tell us what breaks, what is slow and what you would build.
- [Open an issue](https://github.com/Solizardking/Crust/issues/new/choose) for
  feedback, feature ideas, documentation improvements, non-sensitive bugs,
  or a proposed synthetic test.
- Read the [language guide](docs/language.md) and
  [contribution guide](CONTRIBUTING.md) to find a place to help.
- Request authorization before submitting source changes. Authorized code
  contributors should use focused PRs with tests and a clear statement of what
  was verified and what was not.
- Report sensitive concerns through [the private reporting process](SECURITY.md),
  not a public issue.

We especially welcome proposals for stronger diagnostics, documentation and
accessibility, deterministic fixtures, standard library semantics, chain
evidence profiles, and reviewed proof obligations.

Follow the [community conduct guide](CODE_OF_CONDUCT.md). No production keys,
private witnesses, sensitive evidence, or real transactions belong in examples.

## Name and compatibility

Crust is the language formerly called Dionysus. This preview uses `.crust` source files, the `crust.py` policy compiler, the
`Crust` Lean namespace, and the `crust/*/v1` artifact identifiers. The detached
demo uses a Crust-specific signature domain.

This is an intentional compatibility break from the historical `.dio` and
`dionysus/*` formats. Retain the original revision and checker for historical
records; do not relabel a previous receipt, proof, digest, or signature.
A migration of old artifacts is not implemented.

## License and release status

Copyright © 2026 Solana Clawd. All rights reserved.

This public repository is proprietary, not open source. Public visibility is
not a license grant. Public ideas and feedback are welcome; source use,
modification, distribution, and code contributions remain subject to the
[license](LICENSE) and separate written authorization where required.

The [release checklist](RELEASE-CHECKLIST.md) separates public onboarding from
approved distribution, verified artifacts, and hosted execution. No live
adapters, transaction signing, settlement, custody, or on-chain deployment
are provided by this preview.

<div align="center">

**CRUST 🦞 — Write the logic. Check the evidence.**

</div>
