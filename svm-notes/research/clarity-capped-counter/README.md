# Clarity × Crust: capped-counter compatibility experiment

Independent educational experiment inspired by [lean-clarity](https://github.com/jakob-btc/lean-clarity). No affiliation or upstream acceptance claimed.

The Clarity contract holds fictional counters, not tokens. Its cap starts at 100, and deposits operate only over the common unsigned 64-bit input domain. The equivalent Crust example is `examples/programs/piggy_bank.crust`. In both implementations a successful increment changes the saved counter; a rejected increment leaves it unchanged. We compare Boolean success and the resulting counter, not error codes, execution cost, transaction formats or account authorization.

## Evidence

- Crust revision `f18c3b9d52cb24682b25b6aef60cf01b5607dce7` (the verified compiler checkout).
- lean-clarity revision `f4f01b410cbc3572e0e991d2dff43357bb061458`, Apache-2.0. The simnet helper is used from its original checkout, not redistributed.
- Z3 5.5.0, Solders/LiteSVM 0.29.0, Clarinet SDK 4.3.0, Clarity 4.
- Eight sequential synthetic calls, all matched, two scoped Crust program rules proved, 840-byte sBPF ELF. Two runs produced identical normalized receipts.
- [receipt.json](receipt.json), SHA-256 `7002ed92955259bd43e720ba856c4764f33f57af952f49291a533d29c6cf0ed2`.

## Every amount, and many more calls

The eight calls above are a sample. Two further checks go beyond them:

- **A Lean proof about the Clarity contract**, [CappedCounter.lean](CappedCounter.lean), built on lean-clarity's model.
  `save_exact`: for every `uint` amount and every caller, `save` returns `(ok true)` and stores the sum, or returns
  `(err u1)` and changes nothing. `never_over_cap`: after any number of calls to `save`, the saved amount is within the cap
  and has not gone down. `step_is_crust_rule`: for a cap of at most 64 bits, the rule in the Clarity proof is the
  `require` line of `piggy_bank.crust`. The last one is arithmetic about the line as we read it; Lean does not read Crust source.
- **2,000 recorded calls** to 100 fresh counters on the official VM (epoch 4.1), mostly near the edges. lean-clarity's
  own replay tool agrees with the VM on all of them. Of these, 1,606 fit Crust's 64-bit amounts, and Crust's compiled
  program gave the same outcome and the same counter each time. The other 394 are above 64 bits: Clarity refuses them,
  and they cannot be sent to Crust. See [trace-receipt.json](trace-receipt.json).

Crust separately proves that its 840 bytes do what `piggy_bank.crust` says, and that `saved <= cap` always holds.

Each check was tried on a planted fault. The Lean proof fails to build for four altered contracts (cap ignored, wrong sum, no
64-bit check, different starting cap). The comparisons reject a trace with one altered value, and a Crust program with `<` in place of `<=`.

To repeat them, with Lean 4.37.1 and this folder as the working directory: `lake build --wfail`. CI runs the same build
on every pull request and push to main that touches this folder. Then copy
`record-counter.mjs` and `capped-counter.clar` into lean-clarity's `harness/`, and from that checkout run, for seeds 1 to 4:

```sh
node harness/record-counter.mjs harness/capped-counter.clar 1 25 20 /tmp/t1.json
lake build replay && .lake/build/bin/replay /tmp/t1.json
```

From the Crust checkout, with the four traces in order, the output should equal `trace-receipt.json`:

```sh
PYTHONPATH=. python3 svm-notes/research/clarity-capped-counter/compare_traces.py /tmp/t1.json /tmp/t2.json /tmp/t3.json /tmp/t4.json
```

The recordings run contracts on a local simulator only. We ran them directly, not in the Docker container that lean-clarity's scripts use.

## Reproduce the eight calls

Clone the pinned Crust and lean-clarity revisions into separate writable folders. Install Crust's pinned native Python dependencies using its lockfile, and install the pinned Clarinet packages with `npm ci --ignore-scripts --prefix harness` from the lean-clarity checkout.

Copy `clarity-counter.mjs` into the lean-clarity `harness/` directory (it imports that checkout's `sim.mjs`). Run it with the absolute path to this note's `capped-counter.clar` and redirect JSON output to a temporary file. Then from the pinned Crust checkout, run `PYTHONPATH=. python /absolute/path/to/compare_crust.py /absolute/path/to/clarity-results.json`. Compare the emitted receipt with the committed receipt. No RPC, wallet, or network runtime execution is needed; dependencies must be installed before offline runs.

## Limits

- The compiled comparison covers 64-bit amounts and a sample of calls. It is not a proof that the two programs are equivalent.
- The Lean proof is about lean-clarity's model of Clarity, and Crust's proof is about Crust's model of sBPF. No theorem joins the two.
- Nothing here translates Clarity to Crust or Crust to Clarity. Crust compiles to Solana bytecode only: it does not produce Bitcoin or Stacks programs.
- `cap` never changes in the Clarity contract. The Lean proof covers calls to `save`, its only public function.
- No live contract, no security claim, no deployment. No upstream code has changed.

## Proposed upstream discussion

Would a small, optional, external Crust comparison of a harmless Clarity counter be useful as an independent executable reference? Keep the existing Lean checker and Clarinet harness authoritative for their respective scopes. If maintainers agree, we can submit a reproducible example with the source and receipt, without adding Crust as a mandatory dependency.
