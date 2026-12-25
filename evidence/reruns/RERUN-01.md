# RERUN-01 · Crust-C

2026-12-25 · @dmulizhihui · [assignment #444](https://github.com/Solizardking/Crust/issues/444#issuecomment-8067975526)

All three results reproduced. In particular, reproducing EV-0002 means finding
the same disagreement in the original quote, while EV-0003 compares the fixed
quote to its specification.

## Setup

- Ubuntu 24.04.4 LTS on WSL2, Linux 6.6.87.2-microsoft-standard-WSL2,
  x86_64, Intel Core i9-14900HX.
- Python 3.12.3, GCC 13.3.0 (Ubuntu 13.3.0-6ubuntu2~24.04.2),
  Lean 4.36.0 Linux x86_64 release (`611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9`).
  I set `CRUST_LEAN` to the absolute path of that binary.
- Fresh clone in the Linux filesystem. The checks ran in a network-isolated
  namespace. I verified the five saved files against the digests in
  `evidence/catalog/records.json` at `70cb54b6d86a9ab56465de844a9b5a422a8e7ef7`.
  I restored each local control before the next check. The checkout was clean
  after the runs.

## EV-0001 and EV-0002

Both use the same baseline run. I used a new output directory beside the clone.

```sh
git checkout --detach e02b32f6187d95921729ae21e80aa3898549216a
fixtures/crust-c/baseline.sh ../rerun-c
```

Both commands exited 0. All 40 tests passed, none skipped. The final line was

```text
Crust-C baseline: 6 obligations proved, 3 wrong kernels refuted, no-Lean run unproved
```

### EV-0001 · Capped debit

The model proved 3/3 obligations. GCC replayed seven cases. The saved check
reported `proved`. The regenerated `../rerun-c/reference/debit.json` matched
`fixtures/crust-c/receipts/v1/capped-debit-proved.json` byte for byte
(SHA-256 `172e67cc9de591fc0aa161d94fac2f4b1343444027c7cb0b2f4d091c82c8772c`).

Control. In `fixtures/crust-c/capped_debit/capped_debit.c` I changed the guard
from `amount > balance` to `amount >= balance`. Spending the exact balance now
refuses the debit. This test exited 0 on the original and 1 after the change,
with `AssertionError: 'refuted' != 'verified'`.

```sh
python3 -m unittest -v tests.test_crust_c.DebitProofTests.test_proves_the_debit_and_replays_the_boundaries
```

### EV-0002 · Original swap quote

The baseline observed exit 3 from the original quote's proof command and
exit 2 from the saved refutation check, as expected. The result was
`refuted` with one counterexample. For inputs `(10000000000, 1000000000, 10000000000)`,
the C output was `680608899` and the specification gave `9088422971`.
The regenerated `../rerun-c/refuted/wrapping.json` matched
`fixtures/crust-c/receipts/v1/quote-refuted.json` byte for byte
(SHA-256 `7ce3efb6a3a900ad61045b6de46e3dd20db608ef5485a3691fe68417ba60b0be`).

Control. In `fixtures/crust-c/swap_quote/` I temporarily replaced the contents
of `swap_quote_buggy.c` with `swap_quote_fixed.c`. The test that requires the
original disagreement exited 0 before the substitution and 1 afterwards,
with `AssertionError: 'verified' != 'refuted'`.

```sh
python3 -m unittest -v tests.test_crust_c.ProveTests.test_buggy_witness_replay_and_lean_refutation
```

## EV-0003 · Native receipt checks and differential run

```sh
git checkout --detach 9923c0d467611d1a023cd132b62d2054b0e2400f
python3 -m crustcli verify fixtures/crust-c/receipts/v1/capped-debit-crust.json
python3 -m crustcli verify fixtures/crust-c/receipts/v1/quote-crust.json
python3 fixtures/crust-c/native/differential.py
```

All four commands exited 0. Both verifications accepted the local kernel
evidence (3/3 debit, 4/4 quote). Each ended with

```text
receipt verified: every obligation proved (model-level; local kernel evidence re-checked, non-local evidence labeled)
```

The differential run ended with `"passed": true`. Its stdout matched
`fixtures/crust-c/native/differential-result.json` byte for byte (SHA-256
`4e39312601d8ab5f5e3c1c5e8c0180cf42b3197c179f61995def3d279ae4bdf6`).
With seed 20261224 the debit disagreed on 0/469 cases and the fixed quote on
0/1,224, including 680 widened cases. The separate original-quote control
disagreed on 722/1,216. It excluded eight zero wrapped denominators.

Control. I added one to the return value of
`net * reserve_out // (reserve_in + net)` in the Python reference in
`fixtures/crust-c/native/differential.py` and repeated the last command.
Exit 1, `"passed": false`. All 1,224 quote cases disagreed, while the debit
remained at 0/469. The first quote gave 9088422971 in both implementations
and 9088422972 in the modified reference.

## Scope and assistance

No requested step was skipped. The pinned code needed no fixes. The output
directory for the baseline must be new. The identical generated files had no
tool or processor differences to reconcile. The model checks apply to the
specified subset. The generated examples exercise selected inputs and do not
establish correctness of every compiled execution.

I used OpenAI Codex to automate the local runs, compare the artifacts and
draft this report. No changes to the catalog, fixtures or tools are included.
