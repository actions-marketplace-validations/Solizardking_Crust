# SVMN-0002: Which post-quantum signatures fit in a Solana transaction?

A Crust research note for the SVM, in the `crust-svm-research/v1` evidence profile.

## Claim

A signature that is larger than Solana's transaction limit cannot travel in one transaction, whatever else is left out. This note compares three post-quantum signature schemes with the 1,232-byte limit of legacy and v0 transactions and the 4,096-byte limit of v1 transactions.

| Scheme | Signature | With its public key | 1,232 bytes | 4,096 bytes |
| --- | ---: | ---: | --- | --- |
| FN-DSA-512 | 666 | 1,563 | Signature only | Both |
| ML-DSA-44 | 2,420 | 3,732 | Neither | Both |
| SLH-DSA-SHA2-128s | 7,856 | 7,888 | Neither | Neither |

"Fits" here counts only the bytes named. A real transaction also carries accounts, a blockhash, instructions and at least one Ed25519 signature, so a signature that fits in this table may still not fit in practice. The note does not say that a program can verify these signatures within Solana's compute limits, or that any scheme is the right choice.

## What is proved

Four theorems about byte counts in [`lean/Note.lean`](lean/Note.lean), and two rules of a small policy in [`spec.crust`](spec.crust):

- A signature over the limit fits in no transaction, for any amount of other data.
- Adding other data never makes a transaction fit.
- If each transaction has a fixed number of free bytes, the rounded-up quotient is enough pieces to carry a signature, and no smaller number is.

These are statements about numbers. They say nothing about signature security, a program's bytecode or a Solana cluster.

## What is tested and measured

Seven size comparisons, computed from the key and signature sizes in [`pq_registry.py`](../../../pq_registry.py). No signature is created or checked, and nothing is sent to a network. [SOUNDNESS.md](SOUNDNESS.md) lists each result.

## What is trusted

The two transaction limits, the published sizes, Lean's kernel and the Crust spec compiler. FN-DSA is not a final standard yet, so its sizes may change. The full list is in [SOUNDNESS.md](SOUNDNESS.md#assumptions).

## Open questions

- How large is the smallest complete transaction for each scheme, once accounts and the fee payer are counted?
- What must a program check to accept a signature that arrives in pieces, so that pieces from two signatures are never mixed?

## How to check

    ./check.sh quick   # every check that can run here; missing tools are reported as not_run
    ./check.sh full    # fails unless every check ran
