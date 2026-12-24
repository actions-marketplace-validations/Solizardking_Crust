# Crust typed-codec adapter for `@solana/web3.js@4.0.0-experimental`

Crust is a lean typed-codec layer that works **alongside** web3.js. It does not replace web3.js's
runtime: `@solana/web3.js@4.0.0-experimental` (`4.0.0-experimental-20261223183733`, the `experimental`
dist-tag) keeps `Connection`, `TransactionV2`, `estimateAndSetResourceLimits`,
`setPriorityFeeLamports`, `sign` and `sendTransaction`. Crust supplies the proved sBPF program and
the fixed-width instruction codec, and this folder adapts those instructions to `TransactionV2`.

This is an isolated, opt-in lane. The dependency-free SDK in [`../typescript`](../typescript) is
unchanged and still has no dependency on web3.js. Nothing here is deployed, and nothing talks to a
public network.

## Layout

| Path | What it is |
| --- | --- |
| `src/index.ts` | `toTransactionInstruction`: a Crust SDK `Instruction` becomes the web3.js `TransactionInstruction` that `TransactionV2.add` accepts |
| `src/v2wire.ts` | reader for v2 wire bytes (SIMD-0759): header, config mask and values, addresses, instructions, typed signatures |
| `harness/vmlane.py` | decodes v2 bytes independently and runs them in LiteSVM (solders) |
| `harness/localrpc.ts` | loopback JSON-RPC lane answering `getLatestBlockhash`, `simulateTransaction` and `sendTransaction` for v2 bytes |
| `examples/transaction-v2.ts` | the `TransactionV2` flow with a proved Crust program |
| `test/web3-experimental.test.ts` | compatibility gate and security gate |
| `bench/measure.ts` | size, encoding speed and on-chain CU, written to `receipts/` |
| `bench/reproduce.ts` | one-command reproduction: proof, tests, typecheck, benchmark, three separate tables |
| `scripts/test-edgenet-v2.ts` | controlled live EdgeNet `TransactionV2` check, receipt in `receipts/edgenet-v2-check.json` |

## Run

```sh
cd sdk/web3-experimental
npm ci                                   # pins @solana/web3.js@4.0.0-experimental-20261223183733
python3 -m venv /tmp/crust-venv && /tmp/crust-venv/bin/pip install --only-binary=:all: solders==0.29.0 z3-solver==5.5.0
export PATH=/tmp/crust-venv/bin:$PATH CRUST_PYTHON=/tmp/crust-venv/bin/python
npm run example
npm test
npm run bench
npm run reproduce                        # proof, tests, typecheck and benchmark, as three separate tables
```

`npm run reproduce` writes `receipts/reproduce/reproduce-web3-v4.md` and `.json`. See
[docs/reproduce-web3-v4.md](../../docs/reproduce-web3-v4.md) for the reproduction challenge.

## Live EdgeNet check

```sh
npm run edgenet:check                    # simulate only, against https://edgenet.solana.com
node scripts/test-edgenet-v2.ts --send   # also send one v2 System transfer with EdgeNet faucet SOL
```

The receipt is `receipts/edgenet-v2-check.json`; the result is summarized in
[docs/web3-experimental-compat.md](../../docs/web3-experimental-compat.md).

The example proves `examples/programs/agent_budget.crust` (9 of 9 rules), opens a budget, then runs
the screenshot flow for `spend`:

```ts
const ix = toTransactionInstruction(await app.instruction("spend", { budget, agent }, { amount: 60n }));
const tx = new TransactionV2({ feePayer, recentBlockhash }).add(ix);

await tx.estimateAndSetResourceLimits(connection);
tx.setPriorityFeeLamports(5_000n);

await tx.sign(payer);
await connection.sendTransaction(tx);
```

## What the local lane is, and is not

- It is a local harness on 127.0.0.1, not a validator and not edgenet.
- LiteSVM here runs legacy transactions. The lane decodes each v2 message and re-frames it as a
  legacy message with the same addresses, header, blockhash and instructions. The v2 compute unit
  limit is carried as a ComputeBudget instruction that LiteSVM understands, which adds its own
  compute units to the lane total. The program's own CU is read from its log line.
- Simulation does not commit state. Sending checks Ed25519 signatures over the v2 message bytes.
  ML-DSA-44 signatures are decoded but not verified by the lane.
- The id returned by `sendTransaction` is a stand-in (SHA-256 of the message, hex), not the draft
  sRFC 19 BLAKE3 transaction id.
- SIMD-0759 is experimental. The wire format, limits and ids may change.
