# Contributing a Crust SVM Note

1. Open a discussion or PR with a small research question and a proposed identifier `SVMN-NNNN`.
2. Copy the template into `notes/svmn-NNNN-short-title/`. Explain the question, model, assumptions, methodology and limits.
3. Include source and evidence for each claim. Record exact source commit, compiler/prover/VM versions, commands, input corpus and seed, artifact hashes, pass/fail counts, and whether an independent reviewer reproduced it.
4. Keep proof claims separate from fixture results. A SHA-256 receipt identifies bytes; it is not proof of correctness. A mathematical model does not prove an executable unless a checked correspondence is provided.
5. Report mismatches, failed checks, timeouts, and unproved obligations as such. Do not use unproved assumptions to claim a verified result. No live keys, private data, target addresses, deployment or transaction execution are needed.
6. Submit via PR. Reviewers check provenance, stated assumptions, scope, and independent reproduction. Never require stars, social shares or wallet connections to submit work.

For proposed bounty slots, funding, assignment, acceptance and payout are separate maintainer decisions. A merged research PR does not itself imply payment. See the [actual bounty board](../BOUNTIES.md).

## Notes that CI checks

A note can also use Crust's [research note format](../docs/crypto-notes.md). Then one command checks its evidence, and CI repeats that check on every pull request that changes a note. [SVMN-0002](notes/svmn-0002-pq-signature-sizes/README.md) is a worked example. From the repository root:

```sh
./crust note init svm-notes/notes/svmn-NNNN-short-title --chain solana --id SVMN-NNNN --title "Your question?"
./crust note check svm-notes/notes/svmn-NNNN-short-title --mode full
```

The new folder passes as it is. Here `note.json` and `results/receipt.json` do the job of `EVIDENCE.json`. Commit both, together with `SOUNDNESS.md`, and link the note from the [index](README.md). A missing tool is reported as `not_run`, which is never a pass.

**Checking a note runs its code.** Read someone else's note before you check it, and use a container or a spare machine.
