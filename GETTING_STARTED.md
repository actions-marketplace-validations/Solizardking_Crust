<p align="center">
  <img src="docs/assets/readme-hero.svg" alt="Crust. Write the spec. Check the evidence. The usdc_checkout spec has 3 of 3 obligations proved at model level." width="100%">
</p>

# Crust quickstart in simple English

This page uses short sentences. The full page is [README.md](README.md).

It is also translated: [Deutsch](docs/i18n/README.de.md) · [Español](docs/i18n/README.es.md) · [Français](docs/i18n/README.fr.md) · [中文](docs/i18n/README.zh-CN.md) · [日本語](docs/i18n/GETTING_STARTED.ja.md) · [한국어](docs/i18n/README.ko.md)

> [!IMPORTANT]
> The Crust language and tools are free to use under [Apache 2.0](LICENSING.md), including commercially. Crust is unaudited, so do not trust it with real funds yet.

## What Crust does

Crust does three separate jobs:

1. It proves rules. You write the rules in a `.crust` file. Lean 4 checks them.
2. It builds small Solana programs and checks their bytes.
3. It generates Rust and TypeScript clients.

A proof of the rules is not a proof of the program. To check the program, use step 4.

<p align="center">
  <img src="docs/assets/readme-lanes.svg" alt="Three separate workflows: prove the model, build and check the program, and generate clients." width="100%">
</p>

## Words

| Word | Meaning |
| --- | --- |
| spec | A `.crust` file. It states what must be true. |
| obligation | One statement in a spec. Lean checks it. |
| receipt | A JSON file. It records what was checked. |
| ELF | The compiled program file. Its name ends in `.so`. |
| IDL | A JSON description of instructions, accounts and errors. |
| client | Generated code that prepares an instruction. It does not sign or send it. |
| CU | Compute units. They measure the work a Solana program does. |

## Fastest start

Do the [five-minute guide](docs/FIVE-MINUTES.md). You write the rules, compile a Solana program and prove it. You do not need Lean. The steps on this page are for specs and for the older fixed programs.

<a id="install"></a>

## 1. Install

Use Python 3.10 or newer. Run every command from the repository root. You do not need a wallet or an RPC endpoint.

Install Lean 4.36.0 for step 2 and step 3. The version is in [`lean-toolchain`](lean-toolchain).

Install these packages for step 4 and step 6:

```bash
python3 -m pip install --only-binary=:all: -r native/requirements-replay.txt
python3 -m pip install z3-solver==5.5.0
```

<a id="prove"></a>

## 2. Prove a spec

```bash
./crust prove chains/demos/usdc_checkout.crust --out /tmp/usdc.json
```

The last line must say `VERIFIED: 3/3 obligations proved (model-level)`. "Model-level" means that the proof is about the spec.

<a id="verify"></a>

## 3. Verify the receipt

```bash
./crust verify /tmp/usdc.json
```

This command runs the Lean check again. Exit code 0 means that the receipt is correct.

<a id="artifact"></a>

## 4. Build a program and check its bytes

```bash
./crust compile native/examples/counter.crust --target sbpf-counter --out /tmp/counter.so
./crust verify-artifact /tmp/counter.so --abi counter --spec counter.crust --out /tmp/counter.json
```

The output must say `symbolic: proved` and `bytecode_verified: True`. This result is about this file only. It does not cover compute units, or the parts of Solana that Crust does not model.

Crust can build 14 program shapes. To see them, run `./crust build --list-targets`.

<a id="export"></a>

## 5. Generate clients

```bash
./crust idl-export sdk/x402-settlement/abi.json --format anchor --out /tmp/x402.idl.json
./crust client-gen sdk/x402-settlement/abi.json --out-dir /tmp/x402-clients
```

The first command writes an Anchor IDL. The second command writes a Rust client, a `no_std` CPI helper and a TypeScript client.

Crust also reads Anchor IDLs and Rootbit manifests. See [IDL import and export](docs/anchor-idl.md) and [client generation](docs/client-gen.md).

<a id="benchmark"></a>

## 6. Measure compute units

```bash
./crust bench draft-amm
```

This command runs the program in a local test VM. The numbers are for the listed inputs only. They are not network fees.

The comparisons with other tools, and their limits, are in the [README](README.md#benchmarks).

## Before you deploy

The commands on this page run locally. They do not sign or send a transaction.

`crust solana deploy` is different. It can put a program on EdgeNet, Devnet or Mainnet. The programs are experimental and have no audit. Do not use real money with them.

## Next

- [README](README.md): what is proved and what is not
- [Documentation index](docs/INDEX.md)
- [Coming from another chain](docs/COMING-FROM.md)
