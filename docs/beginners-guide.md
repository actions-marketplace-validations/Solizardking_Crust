# Beginner's guide to Crust

This guide is for you if you have never written a Solana program. It takes about five minutes to read. You don't need a wallet, SOL, or anything installed to follow along in the browser.

**The quickest way in:** [open Studio in beginner mode](https://studio.crust.trade/#beginner). One click loads a tiny program and proves it for you.

## What Crust is

Crust is a small language for writing Solana programs together with the rules they must always follow. When you build a Crust program, Crust turns it into Solana bytes and then checks every rule you wrote against every possible input, not just a few test cases. If a rule can be broken, Crust tells you and shows an exact input that breaks it.

## Try it in one click

1. Open [Studio in beginner mode](https://studio.crust.trade/#beginner), or open [Studio](https://studio.crust.trade) and select **New to Crust? Start here (1 click)**.
2. Studio loads the piggy bank below and runs **Build and prove** straight away. In a few seconds you see **Proved · 840 B** and **Rules: 2 of 2 proved**.
3. Select **Break the rule**. Studio removes the one line that protects the cap and checks again. The result changes to **Not proved**, with an input that breaks the rule.
4. Select **Fix it back** to put the line back and see it proved again. Then select **Next: agent spending limit**, or **Show full Studio** to see every tool. Once the program is proved, **Download TypeScript client (web3.js v4)** saves a TypeScript client for it that uses `@solana/web3.js` v4 experimental `TransactionV2`.

## The starter program, line by line

This is the whole program, [piggy_bank.crust](../examples/programs/piggy_bank.crust). It keeps a count of coins. You choose a cap when you open the piggy bank, and you can add coins, but the coins saved must never go past the cap. It only keeps the count. It does not move real money.

```
// A piggy bank: add coins, but never past the cap you chose.
program piggy_bank;

account Piggy {
    cap: u64,
    saved: u64,
    always saved <= cap;
}

instruction open(piggy: new Piggy, cap: u64) {
    piggy.cap = cap;
}

instruction save(piggy: mut Piggy, amount: u64) {
    require piggy.saved + amount <= piggy.cap;
    piggy.saved = piggy.saved + amount;
}
```

| Line | What it means |
| --- | --- |
| `// A piggy bank…` | A comment. Crust ignores it; it is there for people reading the file. |
| `program piggy_bank;` | Names the program. |
| `account Piggy { … }` | Describes the data the program stores: one piggy bank. |
| `cap: u64,` | The most coins this piggy bank may hold. `u64` is a whole number that is never negative. |
| `saved: u64,` | How many coins are saved so far. |
| `always saved <= cap;` | **The rule.** Every piggy bank must keep this true, forever, no matter what anyone calls. |
| `instruction open(…)` | Creates a new piggy bank. `new Piggy` means a fresh account, and every field starts at 0. |
| `piggy.cap = cap;` | Stores the cap you chose. `saved` stays 0, so the rule holds. |
| `instruction save(…)` | Adds coins. `mut Piggy` means this instruction may change the piggy bank. |
| `require piggy.saved + amount <= piggy.cap;` | **The check.** If adding `amount` would go past the cap, the call is refused and nothing changes. |
| `piggy.saved = piggy.saved + amount;` | Adds the coins. |

The rule says what must be true. The `require` line is what makes it true. Take the `require` away, and the rule can be broken.

## What "Proved" and "Broken" mean

**Proved** means Crust checked the rule for every possible input: every cap, every amount, every starting value, in any order of calls. It is not a sample of test cases. For the piggy bank, Crust reports:

```
proved      the compiled bytes do what the source says
proved      open: always saved <= cap (piggy: Piggy)
proved      save: always saved <= cap (piggy: Piggy)
piggy_bank: PROVED. 2 of 2 rules, 840 bytes, 0.2 s
```

The top line says the compiled Solana bytes do what the source says. The next two say the rule holds after `open` and after `save`.

**Broken** means Crust found an input where a rule fails, and shows it to you. Delete the `require` line and build again:

```
proved      the compiled bytes do what the source says
proved      open: always saved <= cap (piggy: Piggy)
BROKEN      save: always saved <= cap (piggy: Piggy)
            examples/programs/piggy_bank.crust:7: there is an input that breaks it
            values: amount = 1
            before: piggy.cap = 0, piggy.saved = 0
            after: piggy.cap = 0, piggy.saved = 1
piggy_bank: NOT PROVED. 1 of 2 rules, 776 bytes, 0.2 s
```

Read it like this: with a cap of 0 and 0 coins saved, someone adds 1 coin. Now 1 coin is saved, which is more than the cap of 0. Without the `require` line, nothing stops that call. Crust does not write a program when a rule is broken.

One thing to remember: **Crust only checks the rules you write.** If you forget to write a rule, nothing checks it.

## Run it on your own machine

Linux or macOS, with Python 3.10 or newer:

```bash
git clone https://github.com/Solizardking/Crust.git
cd Crust
python3 -m pip install z3-solver==5.5.0
./crust program examples/programs/piggy_bank.crust --out-dir build
```

The last lines say `piggy_bank: PROVED. 2 of 2 rules`, and `build/` gets `piggy_bank.so` (the Solana program), `piggy_bank.idl.json` and `piggy_bank.proof.json` (the receipt).

To open the same beginner mode locally, run `./crust studio` and open `http://127.0.0.1:8040/#beginner`.

To try breaking it, delete the line `require piggy.saved + amount <= piggy.cap;` from a copy of the file and run the command again.

## What a proof does not cover

A proof covers the compiled bytes and the rules written in the file. It is an automated check, not a security audit, and Crust itself is unaudited. Compute limits and the Solana runtime are not part of it. Don't use these examples with real funds. See [what is proved](write-a-program.md#what-is-proved).

## Next steps

- [Five-minute guide](FIVE-MINUTES.md): the agent spending limit, breaking a rule, and keeping a receipt anyone can check.
- [Write a program](write-a-program.md): accounts, instructions, rules, moving SOL and tokens.
- [Example programs](../examples/programs/README.md): escrows, a token launchpad and more.
- Start your own in Studio with **New**, or change the piggy bank: add a rule that `saved` never goes down, or a rule about who may add coins.
