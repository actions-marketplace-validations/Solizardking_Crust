# Crust Research Lab

Replay the research proofs in this project, see exactly what each one covers, and tell us what you
found. Nothing here needs a wallet, a key or an account, and nothing is signed or sent.

You can browse the same material in Crust Studio: run `python3 -m studio` and open
<http://127.0.0.1:8040/#lab>.

## Replay it

You need git, Python 3.10 or later and [Lean](https://lean-lang.org/install/) 4.36.0, the version in
[`lean-toolchain`](../../lean-toolchain).

```sh
git clone https://github.com/Solizardking/Crust.git
cd Crust
./crust lab verify --by "your name" --independent
./crust lab compare lab-report.json
```

`verify` finds every Lean file, proof receipt and Crust spec in this repository, adds six receipts
pinned in [crypto-notes](https://github.com/Solizardking/crypto-notes), and checks each one again. It writes
`lab-report.json`. `compare` puts your report next to the [published one](REPORT.md).

- **It takes a while:** about 15 minutes on a machine with two cores and 8 GB of memory. Two proofs about a
  whole program take most of that.
- **One proof only:** `./crust lab verify native/SwapRoute.lean`. `./crust lab list` prints every name.
- **Offline:** the first run downloads the pinned files, and `--offline` works after that.
- **Deployed programs:** `--online` also compares two deployed programs with their pinned hashes. It
  reads a public RPC and changes nothing.
- **Leave out `--independent`** if you wrote any of the code or its evidence.

Checking a Lean file can run code from that file. Do it in a container if you don't trust this
repository.

## What "verified" means

1. Before anything else, the checker must refuse four fake proofs of `False`. If it accepts one, the run stops.
2. Lean compiles the file. Its printed output is never used as evidence.
3. `leanchecker` replays the compiled file through Lean's kernel, in a separate process.
4. A third process reads every theorem in it, with its statement and axioms. Anything beyond Lean's
   three standard axioms is a failure, and so is any `sorry`, including one in a theorem that nobody mentions.

For Lean files, statements are printed from the compiled file without Lean's notation, so `1 = 1`
appears as `Eq 1 1`. That is harder to read, but the file cannot dress it up.

| Result | Meaning |
| --- | --- |
| `verified` | All four steps passed for this exact file |
| `failed` | A step refused it. The report says which one |
| `not_run` | It could not be checked here, for example because Lean or a tool is missing. This is never a pass |

`compare` prints `differs` only when the same file gave another result. `changed` means the file is a
newer version than the one in the other report.

## What it does not mean

- **Not an audit.** A theorem can be true and still miss the attack that matters.
- **Mostly about models.** Each group in the [report](REPORT.md) says what its proofs cover. Few cover compiled code.
- **Assumptions stay assumptions.** Replaying a proof does not test them.
- **Lean only.** Tests, benchmarks, signature vectors and the symbolic proofs about sBPF have their own
  commands. The [Conformance Hub](../../conformance/README.md) covers client encoding, runtimes and performance.

The published report was made by this project. It is not an independent review, and none has been
recorded yet.

## What the first replay found

On 2026-12-22, before the report was published, it turned up two problems with old receipts:

- **The Cardano receipt was out of date.** A fix on December 21 stopped the Cardano model from accepting
  the same input twice in one transaction. The receipt was never made again, so it still held proofs about
  the old model. Its five statements also hold for the fixed model.
- **`crust gate` was failing for all five chain models.** Cardano was one cause. The other was a label that
  changed when the checker was hardened. No statement, proof or axiom differed for the other four.

All five receipts were made again with `python3 -m prover.freeze`. The gate now runs in the same
workflow as the replay.

## Record what you found

Open a [reproduction report](https://github.com/Solizardking/Crust/issues/new?template=reproduction.yml)
and attach your `lab-report.json`. A failure is as useful as a pass, and so is a proof that holds but
says less than its description claims.

- Reports that are complete and readable are added to [`reproductions/`](reproductions/) unchanged,
  whatever they say. "Independent" is your own statement. We don't verify who you are.
- The proofs, the checker and the `crust lab` command are open source under
  [Apache 2.0](../../LICENSES/Apache-2.0.txt), so you may run them and publish what you find.
  [LICENSING.md](../../LICENSING.md) covers the rest. You keep the copyright in your report and license
  it under Apache 2.0, as [CONTRIBUTING.md](../../CONTRIBUTING.md) explains.
- If you found something that could be used against a deployed program, use the private channel in
  [SECURITY.md](../../SECURITY.md) instead.

Good places to look first: the assumptions in the
[bridge model](../../docs/solana-zcash-bridge-model-v2.md), the open questions about the
[post-quantum gate](../../docs/pq-stack-review.md), and the gap between model and program in the
[key vault](https://github.com/Solizardking/crypto-notes/blob/main/notes/svm-000003-pq-key-vault/README.md).

## Files

| File | What it is |
| --- | --- |
| [`catalog.json`](catalog.json) | The groups, their scope and limits, and the files pinned elsewhere |
| [`report.json`](report.json) | The published results, with every statement and axiom |
| [`REPORT.md`](REPORT.md) | The same results as tables |
| [`reproductions/`](reproductions/) | Reports from other people |

A report is a snapshot of one commit. When a file changes later, Studio marks it as changed instead of
showing the old result as current. To publish a new report from a clean checkout:

```sh
./crust lab verify --online --by "Crust project" --out research/lab/report.json
./crust lab show > research/lab/REPORT.md
```
