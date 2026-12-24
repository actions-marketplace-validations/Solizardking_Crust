# svm-000000: Title in a few words

By your name ([your GitHub](https://github.com/you)).

One paragraph: the question, and the answer as far as it goes.

## Claim

What is true, stated so it could be wrong. Name the model, the program, or the transaction it is about.

## What is proved, tested, and run

Point each claim at its row in [EVIDENCE.md](EVIDENCE.md). Keep model proofs, signature conformance and executable evidence apart: a Lean theorem about a model says nothing about a deployed program.

## What is trusted

Everything the result leans on and does not check: libraries, the Lean kernel, a precompile, an RPC, a ceremony.

## Check it

```
./check.sh
```
