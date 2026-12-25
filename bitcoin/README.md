# Spending policies for Bitcoin

**A prototype for Bitcoin's local test network (regtest). It has not been audited. Don't use it with real coins.**

You write who can spend a coin and when. Crust compiles that to a Bitcoin script and has Lean prove the script's bytes.

```
bitcoin policy vault;

key owner;
key backup;

spend now {
    signed by owner;
}

spend recover {
    signed by backup;
    after 144 blocks;
}
```

```sh
./crust bitcoin examples/bitcoin/vault.crust --network regtest \
  --key owner=0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798 \
  --key backup=02c6047f9441ed7d6d3045406e95c07cd85c778e4b8cef3ca7abac09b95c709ee5 \
  --out-dir build
```

Those two are well-known example keys: anyone can spend what they lock. `build/` gets the script, its address, the
witness for each way to spend, and the proof receipt. The script is written only if it is proved. The command needs
Lean 4.36.0, and public keys only: never give it a private key.

## The language

- `signed by a;` or `signed by 2 of (a, b, c);`. Signatures go in the order of that list.
- `after 144 blocks;` The coin must be that old, from 1 to 65,535 blocks. The wait starts when the coin confirms, and
  moving the coin to the same address starts it again.
- Up to 8 ways to spend. Any one of them is enough.

This is not the language for Solana programs. A Bitcoin script only decides whether a coin may be spent. It has no storage
to update, so a program such as `piggy_bank.crust` cannot become one. There are no hash locks, no fixed dates, no
Taproot and no limits on where the coins go.

## What is proved

[BitcoinPolicy.lean](BitcoinPolicy.lean) models the opcodes that the compiler uses. Its theorems hold for every policy in
the language, not only the examples:

- **Only these spends.** If the script accepts, then enough keys of one way signed, and the coin was old enough.
  "Signed" here means only that Bitcoin's signature check accepts the signature for this spend — it does **not**
  say what the signature commits to. See "Signature-scope research and evidence boundary" below.
- **Each way works.** If enough keys of a way signed and the transaction claims the age, some witness is accepted.
- **Exactly these witnesses.** The script and the policy agree on every possible witness — modulo the signature
  check itself and Core's stack-element and stack-size limits, which the model does not represent (a witness
  element over 520 bytes is the known case where model and Core consensus differ).

For each compiled script, Lean reads the actual bytes and checks that they are the ones the theorems are about. The Python
compiler is not trusted for the proof — it is still trusted for two things the theorems do not check: that a way's
keys are distinct (the theorems count key *positions*, so a hand-written `2 of (k, k)` way would be met by one
signer) and that keys are on the curve (a `Compiled` script only checks keys are 33 bytes starting `02`/`03`).

**What it relies on:** that the model matches Bitcoin's rules for these opcodes, Bitcoin's own signature check and
SHA-256, and BIP 68, which makes nodes enforce the age. It says nothing about fees, wallets, key storage, or what someone
agreed to by signing.

## Signature-scope research and evidence boundary

The published Bitcoin Core comparison is pinned to the earlier executable reference theory. The
additive Lean research from [PR #394](https://github.com/Solizardking/Crust/pull/394) is retained in
Git history as a historical reference, not as an active extension of that pinned theory. It identified
important limitations of the abstract signing relation. The existing proof still does not establish
what a signature commits to, or enforce signature scope in the policy language. No broader Bitcoin
support or mainnet readiness is claimed.

New research begins in native Crust. [scope_review.crust](../examples/bitcoin/research/scope_review.crust)
is a small, independent evidence-review example: it records a positive review verdict only when both
abstract input facts are confirmed. The Crust checker proves the rules of this example on its own
compiled sBPF bytes. This is **not** a Bitcoin signature verifier, a Bitcoin script, a Bitcoin Core
comparison, or proof that the caller's input facts are true. It does not change the existing Bitcoin
compiler or expand the scope of its proofs.

## Theorem scope and environmental assumptions

The theorems are statements about the Lean model. Reading them as statements about Bitcoin needs all of:

- `chk` means "Bitcoin's own signature check accepts this signature, for this key, for this spend" —
  signature encoding rules (strict DER, low-S, NULLFAIL) live inside it, unmodelled.
- BIP 68 enforcement (`Enforced` in the Lean file) is an **assumption**, not a theorem: nodes refuse a spend
  whose claimed age exceeds the coin's real age. The age conclusion of "Only these spends" is exactly as
  strong as that assumption.
- The model is Bitcoin **consensus** for the opcodes it uses, not relay (mempool) policy. Witnesses the
  model accepts can be refused by relay rules — non-minimal `OP_IF` selectors are the measured example
  (review cases C12–C14, C16) — and a sequence claiming a wait also signals BIP 125 replace-by-fee opt-in,
  which the model says nothing about.
- A `Spend` is **one input**. Nothing proved covers a transaction spending several policy coins at once,
  fees taken from a coin, or another input's conditions.
- This is a model of these opcodes in a version 0 witness script — not a model of Bitcoin Core. Core is the
  comparison target in the tests below, not something the theorems are about.

## Unsupported cases

Not in the language or the model: Taproot, hash locks, absolute locktimes and fixed dates, time-based
(BIP 68 type-flag) waits, limits on where coins go, multi-input policies as one statement, signature-scope
requirements in a policy (see above), and any claim about mainnet, real keys or real coins. The random
spends in the Core comparison use waits up to 256 blocks; `wait_check.py` goes to 65,535.

## Compared with Bitcoin Core

`core_check.py` starts a private Bitcoin Core node with no connections, and asks it about real, signed transactions.
The comparison is against Core's **consensus** verdicts (the vault steps additionally check relay acceptance).
With the official Bitcoin Core 32.1:

- The vault behaves as written: the owner can spend at once, and the backup key is refused one block early and accepted
  at 144. A script compiled without the wait lets the backup key take the coin at once, and Lean refuses that script.
- 4,650 good and altered spends of 93 policies (three runs, most policies random): Core and the Lean model agree on
  every one. Core accepted 1,229 and rejected 3,421. [core-comparison.json](core-comparison.json) is the first run.
- Waits in those spends go up to 256 blocks, and the random coins are older than every wait.

```sh
python3 -m bitcoin.core_check --bitcoind /path/to/bitcoind --policies 30 --cases 50 --seed 1
```

The same seed and the same Core version give the same file. The other two runs used seeds 2 and 3.

`wait_check.py` tests the waits themselves, on coins of an exact age: 13 waits from 1 to 65,535 blocks, and the 12,960 blocks
of `family.crust`.

- Each coin is spent on time, in a block that the node keeps. Every one except the wait of 1 is also refused one block early:
  for a wait of 1, that would be the coin's own block.
- At the right age, Core still refuses a spend that claims one block less, sets the disable bit, counts in time instead of
  blocks, or uses transaction version 1.
- Lean's model accepts the script of the early spend, because it does not know the coin's age. Only BIP 68 stops that spend,
  which is the assumption named above.

[wait-comparison.json](wait-comparison.json) has all 83 spends. They follow the G-CSV shapes of the
[correspondence spec](../docs/bitcoin-script-correspondence.md), but they are evidence for this prototype and do not pass
that gate for a supported target.

```sh
python3 -m bitcoin.wait_check --bitcoind /path/to/bitcoind
```

## Where this stands

Crust's [acceptance plan](https://github.com/Solizardking/Crust/blob/main/docs/bitcoin-script-target.md) for a Bitcoin target
has five gates. This prototype offers evidence for the first three: the meaning and limits above, a checked link from the
policy to the script's bytes, and a comparison with an isolated Bitcoin Core. For the fourth, an independent review has
since been provided and accepted ([`evidence/review-372`](../evidence/review-372/REPORT.md), PR #383) — it repeated the
comparison on its own cases and flagged the gaps listed above, sighash scope first among them; whether that review counts
as meeting the gate is the maintainers' call, and this remains a research prototype and not a claim that Crust supports
Bitcoin. The fifth asks for no deployment, real keys or real transactions, and there are none here.

The wait is counted in blocks, not in days. Blocks take about ten minutes on average, but no wait is exact in clock time.
