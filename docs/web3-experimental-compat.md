# Experimental Solana web3.js 4.x compatibility

Research lane. Exact version: `@solana/web3.js@4.0.0-experimental-20261223183733`, the `experimental` dist-tag on npm, published by `solana-devs`. It is installed only inside [`sdk/web3-experimental`](../sdk/web3-experimental/README.md), pinned by that folder's lockfile.

Crust's current TypeScript SDK is dependency-free and returns unsigned instruction descriptions. Keep that path unchanged. The experimental package belongs in an isolated, opt-in compatibility project, not the production dependency graph, hosted Studio or deployment commands.

## Acceptance checks

- Confirm the exact package version, npm integrity metadata and official publisher. Pin the exact version plus dependency lockfile; do not rely on a moving experimental tag.
- Verify import/typecheck and version compatibility locally using a fresh environment without wallet credentials, private keys or RPC tokens.
- Compare simple offline arithmetic and ABI field encodings using invented addresses and a pinned, harmless counter fixture. Record each supported API and version, and report unknown results or mismatches. No signature handling, transaction submission, deployment or live network testing.
- Keep legacy stable behavior unchanged; use a separate receipt that names the experimental package, source and dependency digest.
- Review experimental upstream changes before broadening adoption. Do not claim native PQ support just because the npm package imports.

References: [official web3.js repository](https://github.com/solana-foundation/solana-web3.js), [npm package](https://www.npmjs.com/package/@solana/web3.js), [Crust SDK](../sdk/README.md).

## What was built

Crust is a lean typed-codec layer beside web3.js, not a replacement for its runtime. web3.js keeps
`Connection`, `TransactionV2`, `estimateAndSetResourceLimits`, `setPriorityFeeLamports`, `sign` and
`sendTransaction`. Crust supplies the proved program and the fixed-width instruction codec.

`sdk/web3-experimental` installs the pinned package, proves `agent_budget.crust`, builds its `spend`
instruction with the Crust TypeScript SDK, and runs the `TransactionV2` flow against a loopback RPC
lane that executes the v2 bytes in LiteSVM. See its README for what the lane does and does not do.

## Reproduce every number on your own machine

```sh
cd sdk/web3-experimental
npm ci
npm run reproduce
```

`npm run reproduce` proves `agent_budget.crust`, runs the adapter tests, the TypeScript SDK tests and
`tsc --noEmit`, then runs the benchmark. It writes `receipts/reproduce/reproduce-web3-v4.md` and
`receipts/reproduce/reproduce-web3-v4.json`, with three separate tables:

1. **Wire size and SDK size**: bytes of the signed spend transaction (v2, legacy with ComputeBudget,
   plain legacy) and bundle bytes of the adapter, the Crust TypeScript SDK and the web3.js runtime.
2. **Encoding speed**: median and p95 nanoseconds for instruction encoding, adapting, v2 reading and
   `TransactionV2.serialize()`. Timings vary by machine; compare ratios.
3. **Program CU**: LiteSVM compute units of the proved program, read from its own log line.

Each receipt records Node, OS, CPU, the Crust commit and the exact web3.js version
`4.0.0-experimental-20261223183733`. The step-by-step challenge for independent developers is
[reproduce-web3-v4.md](reproduce-web3-v4.md).

## Live EdgeNet check

`sdk/web3-experimental/scripts/test-edgenet-v2.ts` builds a signed `TransactionV2` carrying the proved
`agent_budget` `spend` instruction and checks it against live Solana EdgeNet
(`https://edgenet.solana.com`, genesis `AE5oKD8UMTERYvmqBFaUepp6YFXUHzaeZfsxm4swKqFC`). The receipt is
[`sdk/web3-experimental/receipts/edgenet-v2-check.json`](../sdk/web3-experimental/receipts/edgenet-v2-check.json).

Result on 23 December 2026, EdgeNet `solana-core` 5.0.0-alpha.2:

- EdgeNet decoded the signed Crust v2 transaction. Its simulation ended in `ProgramAccountNotFound`,
  the same error as the same instruction sent as a legacy transaction, because the Crust program is
  not deployed on EdgeNet.
- A v2 System transfer simulated with `err: null` and ran the System program (150 CU).
- The same v2 System transfer was sent, landed in slot 106899 and was finalized, and
  `getTransaction` returned `version: 2` with `err: null`.
- Controls: changing the version byte to `0x83` gave `failed to deserialize transaction`, and a
  tampered signature gave `SignatureFailure`.
- A v2 transaction without a loaded-accounts-data-size limit failed with
  `MaxLoadedAccountsDataSizeExceeded`. Set the limit, or let `estimateAndSetResourceLimits` set it
  when the simulation it runs succeeds.

## Studio download

After "Build and prove" in Studio, the results show **Download TypeScript client (web3.js v4)**, also
in beginner mode. It saves a TypeScript client for the proved program, with one method per
instruction, built on `App`, `toTransactionInstruction` and `TransactionV2`, plus a README with the
install steps. It is offered only while the build in the editor is proved.
