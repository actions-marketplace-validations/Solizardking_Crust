# Crust + web3.js v4 experimental: reproduction receipt

Three separate measurements. Compare each table on its own: a smaller SDK does not mean fewer compute units, and wire bytes are not SDK bytes.

## Environment

| Item | Value |
| --- | --- |
| Generated | 2026-12-23T21:48:37.440Z |
| Node | v24.22.3 |
| OS | Linux 6.12.115+ (linux-x64) |
| CPU | Intel(R) Xeon(R) Processor x 8 |
| Crust commit | 11baee70c9b9d6bf44f66bfa23cc9174a8c2994b (working tree had changes) |
| @solana/web3.js | 4.0.0-experimental-20261223183733 |

## Steps

| Step | Result | Detail |
| --- | --- | --- |
| proof: crust program agent_budget.crust | ok | proved: 9 of 9 rules, 1744-byte ELF |
| adapter tests: sdk/web3-experimental | ok | 12 of 12 passed, 0 failed |
| SDK tests: sdk/typescript | ok | 9 of 9 passed, 0 failed |
| typecheck: tsc --noEmit | ok | ok |
| benchmark: bench/measure.ts | ok | ok |

## 1. Wire size and SDK size

### Wire size (signed spend transaction, bytes on the wire)

| Transaction | Wire bytes | ComputeBudget instructions |
| --- | --- | --- |
| v2 spend (TransactionV2, limits and priority fee in the config) | 241 | 0 |
| legacy spend + ComputeBudget instructions | 271 | 2 |
| plain legacy spend | 219 | 0 |

### SDK size (esbuild bundle, bytes)

| Bundle | Raw | Minified | Minified + gzip |
| --- | --- | --- | --- |
| Crust v2 adapter (with the Crust TypeScript SDK it imports, web3.js external) | 5,815 | 3,805 | 1,809 |
| Crust TypeScript SDK | 8,281 | 5,062 | 2,353 |
| web3.js experimental runtime (all dependencies bundled) | 6,683,006 | 2,926,165 | 788,422 |

## 2. Encoding speed (nanoseconds per operation)

| Operation | Median ns | p95 ns | Rounds x iterations |
| --- | --- | --- | --- |
| Crust SDK app.instruction('spend') -> Instruction | 26,648 | 28,537 | 9 x 2,000 |
| toTransactionInstruction(ix) -> web3.js TransactionInstruction | 123,677 | 135,256 | 9 x 20,000 |
| readV2Transaction(wire) of the signed spend | 6,976 | 7,848 | 9 x 20,000 |
| TransactionV2.serialize() of the signed spend | 306,789 | 310,328 | 9 x 5,000 |

Timings depend on the machine and its load. Compare ratios on your own machine rather than exact nanoseconds.

## 3. Program CU (LiteSVM, local lane)

| Transaction | Program CU | Total CU | Note |
| --- | --- | --- | --- |
| v2 spend (re-framed by the local lane) | 73 | 223 | lane total includes the ComputeBudget instruction the lane adds to carry the v2 CU limit |
| legacy spend + ComputeBudget instructions | 73 | 373 |  |
| plain legacy spend | 73 | 73 |  |

Program: agent_budget, 1744-byte ELF, sha256 2afa17716abdbae65e11837737a7a600998a3e5eb9177a9b37d283e5fcdcb02a, 9 rules proved. VM: LiteSVM via solders, legacy re-framing of v2 messages (see harness/vmlane.py).

## Limits

- Local measurements on one host. Not a network, fee or throughput result.
- The lane executes v2 messages re-framed as legacy transactions in LiteSVM; LiteSVM here does not implement v2 natively.
- Lane total CU includes the ComputeBudget instruction the lane adds to carry the v2 compute unit limit; program CU is read from the program's own log line.
- SDK size changes do not change on-chain CU.
- The live EdgeNet check is separate and is not run by this command: see receipts/edgenet-v2-check.json.
