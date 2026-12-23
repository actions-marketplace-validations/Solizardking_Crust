# Your first Crust program

Start with a simple counter, not a financial contract. This guide is for your first local, offline evaluation. It never needs a wallet, RPC URL, real funds, or a deployment.

## 1. Source check: no additional dependencies

From a checkout, with Python 3.10 or newer:

    ./crust check chains/demos/usdc_checkout.crust

This checks source, not the compiled bytes and not a mathematical proof. The example is a model only.

## 2. Build a tiny native program

Open [counter.crust](../native/examples/counter.crust). The whole function increments an unsigned integer.

    ./crust compile native/examples/counter.crust --target sbpf-counter --out /tmp/crust-first-counter.so

The current native compiler supports documented program shapes; this is not a promise that arbitrary code compiles. See [language support](language.md).

## 3. Check what the binary does

If you have the replay and solver dependencies installed, follow [Verify an artifact](verify-artifact.md), including the exact ABI and declared specification:

    ./crust verify-artifact /tmp/crust-first-counter.so --abi counter --spec counter.crust --require-proved --out /tmp/crust-first-counter.json

Read the receipt, including the ELF digest, exact scope and verdict. If the checker cannot establish the result, stop at unknown. A locally proved model of the supported bytecode does not establish deployment safety or compiler correctness.

## 4. Next: model checking, generated clients and measurements

- [Simple-English quickstart](../GETTING_STARTED.md): Lean, artifact checks, clients.
- [Coming from another chain](COMING-FROM.md): migration guidance.
- [Conformance Hub](../conformance/README.md): independent examples and evidence.
- [Framework interoperability](anchor-idl.md): existing ABI tools.

For the browser route, [Crust Studio](https://studio.crust.trade) is a separate developer-preview interface. Test the example and confirm the displayed evidence matches the current runtime. Do not assume a recorded receipt is a new proof.

## First-run feedback

Record platform, pinned Crust revision, time to first successful check, build and verification separately, and the first blocker. Share the error or public receipt only; remove any credentials, paths containing personal data, wallet files or private source. Results are not automatically collected.

The goal is five minutes to a first source check with prerequisites already installed, not a measured guarantee. The full build and verification path has additional toolchain requirements. See the [adoption roadmap](DEVELOPER-ADOPTION.md).

Evaluation use is governed by the [evaluation license](../EVALUATION-LICENSE.md). No changes to rights are proposed here.
