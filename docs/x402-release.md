# x402 escrow release: build it, call it, check it

This preview takes one x402 instruction, `release_escrow`, from Crust source to
a Solana program you can call from Rust or TypeScript. One command builds it,
proves the binary, and replays it locally:

```sh
./crust x402-preview --out-dir /tmp/x402-preview
```

It needs no wallet and no RPC endpoint. Expect about five minutes the first
time, mostly to compile the Rust test app, and under a minute after that.

This is open source under [Apache 2.0](../LICENSING.md). It is unaudited, so do
not use it with real funds.

## Before you start

| Tool | Version |
| --- | --- |
| Python | 3.10 or newer, with `python3 -m pip install z3-solver==5.5.0` |
| Lean | 4.36.0, through [elan](https://github.com/leanprover/elan) |
| Rust | [rustup](https://rustup.rs). The pinned toolchain installs itself |
| Node | 22.6 or newer |
| Agave | Optional. Add `--validator PATH/solana-test-validator` to replay there too |

If something is missing, the command lists all of it and stops.

## What a good run looks like

```text
build     6776 bytes, sha256 0d8a1f92…
rules     8/8 obligations proved, and linked to the settlement model
binary    proved against the rules on all 59 paths
clients   Rust and TypeScript agree on 40 bytes and 8 accounts
replay    litesvm 0.18.4: 22/22 cases passed
match     same binary as the committed receipt
```

`receipt.json` in the output directory records the commit, every hash, both
proofs and each replayed case. The committed copy is
[native/receipts/x402-release.json](../native/receipts/x402-release.json).

## What happens on a release

1. The program checks the eight accounts, the escrow PDA and the
   settlement-state PDA.
2. It applies the rules in
   [`x402_release.crust`](../chains/demos/x402_release.crust): the escrow is
   pending, its nonce is unused, the sender or arbiter signed, the recipient and
   mint match, and the escrow has not expired.
3. It marks the escrow released and the nonce used.
4. It pays the recipient and the treasury with two SPL Token transfers.

Repeating the same release fails with error 6000 and changes nothing.

The PDAs are `["escrow", sender, payment_nonce]` and `["settlement"]`. The ABI
did not define them before, so a `create_escrow` program must use the same seeds.
The caller must be an account with no data, such as an ordinary wallet.

## What is proved

| Claim | How | Where it stops |
| --- | --- | --- |
| The rules pay out exactly the escrow amount and admit only valid releases | Lean 4 | The rules, not the program |
| The rules agree with the [settlement model](x402-settlement.md) on release | Lean 4, [`X402Release.lean`](../native/X402Release.lean) | Two models |
| This exact binary follows the rules for every input, including the bytes it writes and both transfers it requests | Z3, [`verify/x402_release.py`](../verify/x402_release.py) | See the assumptions below |
| Valid releases settle and invalid ones change nothing | 22 cases with the real SPL Token program | Those cases |

The binary proof assumes its own model of sBPF and of the runtime calls, the
loader and account serialization, that a failed transfer aborts the transaction,
and that the SPL Token program moves the amount it is asked to move. The replay
checks those assumptions on real runtimes, for the listed cases only.

## What is not here

- `initialize`, `create_escrow`, `refund_escrow` and `record_payment` have no
  program and no binary proof. The replay writes the escrow accounts directly.
- There is no deployment and no security audit. Do not use this with real funds.
- The compiler is not verified. The proof is about this one binary.

## Call it from your code

The clients are the generated ones in
[`sdk/x402-settlement/clients/`](../sdk/x402-settlement/clients/):

- Rust: [`sdk/x402-release/src/fixture.rs`](../sdk/x402-release/src/fixture.rs)
  builds the accounts and calls `release_escrow_instruction`.
- TypeScript: [`sdk/x402-release/ts/encode.ts`](../sdk/x402-release/ts/encode.ts)
  calls `releaseEscrowInstruction`.

## Report a replay

If you ran this from a clean checkout, please open an issue with the `revision`,
`binary` and `runtimes` sections of your `receipt.json`, your operating system,
and anything that slowed you down or stopped you.
