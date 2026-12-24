# 6. Witnesses larger than a transaction

An Ed25519 signature always fits in the transaction that needs it. Many post-quantum witnesses do not: an SLH-DSA-128s signature is 7,856 bytes, three ML-DSA signatures of a bunker policy 11,831, Anza's seed-knowledge proof about 400 kB. Solana already has a pattern for this. The ZK ElGamal Proof program can write a verified proof's context to a [context state account](https://docs.anza.xyz/runtime/zk-elgamal-proof), "useful in settings where ZK proofs are required from PDAs or when proof data is too large to fit inside a single transaction". Programs are deployed the same way, in chunks.

## Staging

A staging account holds four things: the digest of the message to execute, the chunks received so far, whether the signature has been checked, and whether the authorization has been used. Writes add chunks. A verify step checks the signature over the staged digest. An execute step runs the message once.

How many writes? bunker-mode reports about 1,023 bytes of payload per legacy write and 3,887 per v1 write, an overhead of 209 bytes ([MEASUREMENTS.md](https://github.com/Solizardking/bunker-mode/blob/main/MEASUREMENTS.md)). With that overhead ([code/staging.out](code/staging.out)):

| Witness | Bytes | Legacy | v1 (4,096) | 8 KB | 12 KB |
|-|-:|-:|-:|-:|-:|
| ML-DSA-65 signature | 3,309 | 4 | 1 | 1 | 1 |
| SLH-DSA-128s signature | 7,856 | 8 | 3 | 1 | 1 |
| SLH-DSA-128f signature | 17,088 | 17 | 5 | 3 | 2 |
| bunker-mode 3-of-3 | 11,831 | 12 | 4 | 2 | 1 |
| 17 ML-DSA-65 signatures ([000001](../000001-threshold-ml-dsa/README.md)'s list for 17-of-25) | 56,253 | 55 | 15 | 8 | 5 |
| Anza seed-knowledge proof | ~400,000 | 392 | 103 | 51 | 34 |

Each write is a transaction, with its own fee and its own fee payer. If the fee payer is an ML-DSA-44 typed signer, a v1 write has only 217 bytes of room for payload. Staging and post-quantum fee payers compete for the same bytes until 8 KB arrives.

## What can go wrong between transactions

Splitting one authorization across several transactions opens gaps that a single transaction does not have. We list the ones our rule closes.

- **Swap after verify.** An attacker writes a different chunk after the signature has been checked. Rule: every write clears the verified flag.
- **Execute a different message.** The verify step checked a signature over one digest, and the execute step is asked to run another. Rule: verify marks the stage verified only if the signed digest is the staged digest, and execute runs only the staged digest.
- **Execute early.** Rule: execute requires all chunks.
- **Execute twice.** Rule: execution consumes the stage.

[spec/staged_verify.crust](spec/staged_verify.crust) states the rule, and Lean proves each closure, including that the executed message is the signed one and that along any run of attempts a stage executes at most once.

Other gaps are not closed by the rule and belong to a real program: who may write to a stage (a griefer can fill it with junk, so stages should be keyed to their owner), what happens to an abandoned stage's rent, and whether the verify step itself fits in one transaction.

## Splitting the verification too

If verification does not fit in 1.4M CU, it must be split as well. ML-DSA-44 in one transaction is about 1,338,000 CU; ML-DSA-65 would not fit. A verifier can save its intermediate state, the NTT-domain vectors for instance, in the stage and resume. That makes the stage's state a cryptographic object: each resumed step must check that it continues the same computation, typically by hashing the intermediate state into the stage. We have not built this, and list it as open.

SLH-DSA does not need it. By our model in [Chapter 4](04-program-verifiers.md), SLH-DSA-128s verifies in about 296,000 CU of hash syscalls and 128f in about 864,000, both under the cap.

---

[Contents](README.md#contents) · Next: [Signed shreds](07-shreds.md)
