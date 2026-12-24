# Reproduce the Crust + web3.js v4 measurements

An open reproduction challenge for Solana developers. Clone the repository, run one command, and
compare your wire bytes, SDK bytes, encoding timings and LiteSVM compute units with the receipt
in this repository. Then open an issue or pull request with your numbers, whether they match or not.

This is the same kind of independent check that Kevin Ehrentraut (Kevka) did for the
[Raydium quote benchmark](../conformance/raydium-234-replay.md).

## One command

```sh
git clone https://github.com/Solizardking/Crust.git
cd Crust
git checkout clawd/web3-experimental-adapter     # draft PR #241 until it is merged

python3 -m venv /tmp/crust-venv
/tmp/crust-venv/bin/pip install --only-binary=:all: solders==0.29.0 z3-solver==5.5.0
export PATH=/tmp/crust-venv/bin:$PATH CRUST_PYTHON=/tmp/crust-venv/bin/python

cd sdk/web3-experimental
npm ci                                          # pins @solana/web3.js@4.0.0-experimental-20261223183733
npm run reproduce
```

Needs Node 22.22.2, 24.15 or newer (the run below used Node v24.22.3), Python 3.10 or newer, and git.
Everything runs locally. The command uses no wallet, no key and no public RPC.

## What the command does

1. Proves `examples/programs/agent_budget.crust` (expected: proved, 9 of 9 rules, 1,744-byte ELF).
2. Runs the adapter tests in `sdk/web3-experimental` (expected: 12 of 12).
3. Runs the Crust TypeScript SDK tests in `sdk/typescript` (expected: 9 of 9).
4. Typechecks `sdk/web3-experimental` with `tsc --noEmit`.
5. Runs the benchmark and writes `receipts/reproduce/reproduce-web3-v4.md` and
   `receipts/reproduce/reproduce-web3-v4.json`.

It exits with a non-zero status if any step fails.

## What to compare

Keep the three measurements separate. A smaller SDK does not mean fewer compute units, and wire
bytes are not SDK bytes.

### 1. Wire size and SDK size

These should match exactly on any machine.

| Signed spend transaction | Wire bytes |
| --- | ---: |
| v2 (`TransactionV2`, limits and priority fee in the config) | 241 |
| legacy + 2 ComputeBudget instructions | 271 |
| plain legacy | 219 |

| Bundle | Raw | Minified | Minified + gzip |
| --- | ---: | ---: | ---: |
| Crust v2 adapter (includes the Crust TypeScript SDK it imports) | 5,815 | 3,805 | 1,809 |
| Crust TypeScript SDK | 8,281 | 5,062 | 2,353 |
| web3.js experimental runtime | 6,683,006 | 2,926,165 | 788,422 |

### 2. Encoding speed

Timings depend on your CPU and load. Compare the ratios, not the exact nanoseconds.

| Operation | Median ns (our host) | p95 ns (our host) |
| --- | ---: | ---: |
| Crust `app.instruction('spend')` | 25,529 | 26,056 |
| `toTransactionInstruction` | 118,405 | 127,926 |
| `readV2Transaction` | 6,914 | 7,047 |
| `TransactionV2.serialize()` | 293,430 | 315,187 |

### 3. Program CU

These should match exactly, because LiteSVM counts deterministically.

| Transaction | Program CU | Total CU |
| --- | ---: | ---: |
| v2 spend (re-framed by the local lane) | 73 | 223 |
| legacy spend + ComputeBudget instructions | 73 | 373 |
| plain legacy spend | 73 | 73 |

The v2 lane total includes the ComputeBudget instruction the lane adds to carry the v2 compute
unit limit. LiteSVM here runs legacy transactions, so the lane re-frames each v2 message.

Our host: Linux x64, Intel Xeon, 8 CPUs, Node v24.22.3. The full receipt is
[`sdk/web3-experimental/receipts/reproduce/`](../sdk/web3-experimental/receipts/reproduce/).

## Optional: the live EdgeNet check

`npm run edgenet:check` contacts Solana EdgeNet (`https://edgenet.solana.com`) and only simulates.
`node scripts/test-edgenet-v2.ts --send` also sends one System transfer as a `TransactionV2`, paid
with EdgeNet faucet SOL on a throwaway keypair. It never contacts mainnet. Our result is in
[`receipts/edgenet-v2-check.json`](../sdk/web3-experimental/receipts/edgenet-v2-check.json).

## Report your result

Open an [issue](https://github.com/Solizardking/Crust/issues) or a pull request with:

- your `receipts/reproduce/reproduce-web3-v4.md` (it records Node, OS, CPU, the Crust commit and the web3.js version)
- whether the wire bytes, SDK bytes and CU matched
- anything that failed, including setup problems

Differences in timings are expected. Differences in bytes or CU are not, and we want to hear about them.
