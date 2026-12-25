# Your first checked program, in five minutes

You will compile a Solana program, prove its rules, break one on purpose, and keep a receipt that anyone can check. You don't need a wallet, an RPC endpoint, SOL or Lean.

The program is a spending limit for an AI agent: the owner sets it, and no sequence of calls can push spending past it.

This guide is also a page, with the steps after it: [crust.trade/start](https://crust.trade/start).

Also in [日本語](i18n/FIVE-MINUTES.ja.md).

## In the browser

1. [Open the starter in Studio](https://studio.crust.trade/#program=agent_budget). `agent_budget.crust` is in the editor.
2. Select **Build and prove**, or press Ctrl+Enter (⌘+Enter on a Mac). Studio compiles the program and checks every rule for every possible input. Expect *9 of 9 proved*.
3. Select **Break a rule**. This opens a copy without the line that checks the limit. Studio shows the rule that no longer holds and an input that breaks it. **Go to line** takes you to the rule.
4. Go back to the `agent_budget.crust` tab, build it again and select **Download receipt**. You get `agent_budget.proof.json`. Use **Download .crust** to keep the source with it.

To start your own, select **New**. **Copy link** gives you a link that opens your file in Studio for anyone you send it to. The code is inside the link, so don't share a link to code you want to keep private.

To run Studio on your own machine, use `crust studio`, or `crust studio my_program.crust` to open a file in it.

Studio stops a proof after 20 seconds of CPU time. Larger programs, such as the launchpad example, need the command line.

## On your machine

Linux or macOS, with Python 3.10 or newer:

```bash
curl -fsSL https://crust.trade/install.sh | sh
```

Open a new terminal, then:

```bash
crust new solana-program --out my_program.crust
crust program my_program.crust --out-dir build
```

The last lines should be:

```
agent_budget: PROVED. 9 of 9 rules, 1744 bytes, 0.8 s
Wrote agent_budget.idl.json, agent_budget.proof.json, agent_budget.so to build
```

Now delete the line `require amount <= budget.limit - budget.spent;` and run the second command again. Crust prints `BROKEN` with an input that overspends, and does not write a program.

## Prove it on GitHub

GitHub can prove your programs again on every push, with no wallet, key or RPC. Put `agent_budget.crust` at the top of a
repository, then add this file as `.github/workflows/crust.yml`. [The start page](https://crust.trade/start#github) opens
both files on GitHub for you, already filled in.

```yaml
name: Crust
on: [push, pull_request]
permissions:
  contents: read
jobs:
  prove:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683 # v4.2.2
        with:
          persist-credentials: false
      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683 # v4.2.2
        with:
          repository: Solizardking/Crust
          ref: cfdfa3b928a639d0c1dc462dd656dcd9d3a228b0
          path: .crust
          persist-credentials: false
      - uses: actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065 # v5.6.0
        with:
          python-version: '3.12'
      - run: pip install z3-solver==5.5.0
      - name: Compile and prove every program
        run: for f in *.crust; do python .crust/crust program "$f" --out-dir target/deploy; done
      - uses: Solizardking/Crust@cfdfa3b928a639d0c1dc462dd656dcd9d3a228b0
        with:
          mode: receipt
      - uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 # v4.6.2
        with:
          name: crust
          path: |
            target/deploy
            ${{ runner.temp }}/crust-build-receipt.json
```

The run fails if any rule can be broken. If every rule holds, the run page shows each program's size and hash, and the
`crust` download has the program, its proof receipt and a [build receipt](build-receipt.md). It covers every `.crust` file
at the top of the repository, so you can add your own programs without changing it. Crust is pinned to one commit.

## Check a receipt

Anyone with the source can check a receipt, including one downloaded from Studio:

```bash
crust program agent_budget.crust --receipt agent_budget.proof.json
```

`MATCHES` means that Crust compiled and proved the program again on this machine and got the same bytes and the same verdicts. Nothing in the receipt is trusted. The receipt also names the Crust version, the compiler hash and the Z3 version that made it.

## Use it from an app

The [SDK guide](../sdk/README.md) has Python and TypeScript examples for payments, token accounting and agent policy. The Python ones run the program in a local Solana VM:

```bash
crust python ~/.crust/src/sdk/python/examples/agent_policy.py
```

## What you have, and what you don't

The proof covers the compiled bytes and the rules written in the file. A rule you did not write is not checked. This is not a security audit, and Crust itself is unaudited, so don't use it with real funds yet. See [what is proved](write-a-program.md#what-is-proved).

## If something stops you

Tell us in a [first program report](https://github.com/Solizardking/Crust/issues/new?template=first-program.yml), whether it worked or not. We want to know where you got stuck and how long it took.

Next: [write your own program](write-a-program.md).
