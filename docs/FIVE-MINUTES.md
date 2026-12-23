# Your first checked program, in five minutes

You will compile a Solana program, prove its rules, break one on purpose, and keep a receipt that anyone can check. You don't need a wallet, an RPC endpoint, SOL or Lean.

The program is a spending limit for an AI agent: the owner sets it, and no sequence of calls can push spending past it.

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
