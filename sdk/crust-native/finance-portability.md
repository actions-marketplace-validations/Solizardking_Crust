# Finance arithmetic and portability
The fixed corpus contains 42 gross-amount/fee-rate combinations. The
Crust interpreter and Monty 1.7.0 each matched 168 component values
against an independent arbitrary-precision integer oracle. Crust also
refused eight invalid-rate calls. Conservation and a rounding remainder
of at most one integer unit held on every fixture. The receipt is stable
across two runs. No financial action is executed, and the fixture result
is not a universal proof.

From the repository root:
```sh
python3 -m compiler check sdk/crust-native/fee-rounding.crust
python3 -m unittest tests.test_sdk_fee_rounding
```
Optional Monty comparison, using the pinned environment in the prior
comparison: `python sdk/crust-native/fee-rounding-check.py --monty`.

## Five-chain roadmap (not deployment evidence)
The integer specification and expected values are portable; network
execution is not. Each backend must have separate support and conformance
evidence. A host replay cannot establish a chain's TPS.

| Network | Execution boundary to evaluate |
| --- | --- |
| Solana | Native sBPF with account state and compute-unit limits |
| Ethereum | EVM integer semantics and gas under a local VM |
| NEAR | WASM contract semantics, receipt lifecycle and gas |
| Bitcoin | Restricted script/UTXO semantics; off-chain math where unsupported |
| Zcash | Transparent script/UTXO semantics; shielding remains a separate protocol |

Before advertising a rate, pin the chain runtime, artifact and corpus;
report workload, correctness, accepted/rejected cases, serialized bytes,
gas or CU when applicable, and measured local throughput. Do not compare
chain throughput from dissimilar environments or claim all targets run
the same arbitrary program. The present test is host-only; no chain
adapters, bridging, deployment, or live throughput are added.

## CI and compression
Use deterministic source and receipt hashes, fixed test corpora, bounded
artifact retention, and ordinary lossless artifact compression. GitHub
Actions can replay and archive evidence after changes; its scheduling
cannot guarantee real-time operation, and compression cannot guarantee
unbounded scaling or shorten consensus finality. Keep any compressed
artifact independently decompressible and hash-checked. Measure byte
size separately from network throughput. No autonomous optimizer,
deployment, or production runtime control is introduced.
