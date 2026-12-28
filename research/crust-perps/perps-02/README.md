# PERPS-02 · Checking a fictional settlement

[Issue #760](https://github.com/Solizardking/Crust/issues/760) · synthetic, offline model only.

A long payer starts with 5 atoms, the short side with 7, and the fee pot with 0.
For 20 lots at 50 ticks and 25 bps, the fee numerator is 25,000. Floor division
by 10,000 sends 2 atoms to the pot and leaves 5,000 numerator units unallocated.
Both `(3, 7, 2)` and `(3, 8, 1)` add up to 12. Only the first is valid.

## Replay

From the repository root with the changes applied, Python 3.10+, a POSIX
shell, mktemp, cmp and sha256sum. No packages or network are needed.

```sh
d=research/crust-perps/perps-02
PYTHONHASHSEED=0 sh "$d/run.sh"
PYTHONHASHSEED=427 sh "$d/run.sh"
python3 -B research/crust-perps/test_perps.py
```

For the whole local research pack run `sh research/crust-perps/check.sh`
in a disposable checkout. It regenerates the pack's evidence and ABI files.
The new runner only writes to a temporary directory. To inspect the full
regenerated receipt run `python3 -B "$d/verify_settlement.py"`.

## What is compared

- [settlement.crust](settlement.crust) checks a *proposed* movement by
  directional differences, with a fixed third balance and a representable
  starting total. It reconstructs the priced numerator from whole atoms and
  a bounded residual. Inputs are already priced. This checker uses local
  operation tags 0 for fee and 1 for funding, distinct from tape event IDs.
- [verify_settlement.py](verify_settlement.py) runs the unchanged accounting
  model and this checker through both the Crust interpreter and the Python
  backend. The latter two paths share a frontend. The independent integer
  reference stays unchanged and imports no Crust code. For each operation
  the runner checks the exact refusal code before using any next-state
  helper. On success it checks the amount, remainder numerator and all three
  balances, plus conservation. Fee and funding are evaluated separately
  from the same starting book.
- [results.json](results.json) pins all five named price results, source and
  generated Python hashes, counts and a SHA-256 over the ordered compact
  JSON lines of the pricing and application trace. Each line includes its
  inputs and outputs. The runner fails on the first disagreement or byte
  difference. Platform metadata stays outside the receipt.

## Observed coverage

| Check | Result |
| --- | --- |
| Original pricing report | 5 named + 625 lattice = 630, zero mismatches |
| Additional prices | 7 rounding/cap rows and 23 boundary rows |
| Fee and funding applications | 6 named + 5,574 grid + 46 boundary = 5,626 |
| Application outcomes | 5,072 accepted, 554 exact refusals, zero mismatches |
| Equal-total candidates | 140 accepted and 2,196 refused, all as expected |
| Unequal-total candidates | All 4,064 refused |
| Arithmetic | 36 fit checks, 6 deliberately trapping calls in each backend |
| Planted errors | All 4 rejected despite conserving whole atoms |
| Existing research pack | Both model checks passed, pack script passed, 8 unit tests passed |

The old report incremented `checked` twice on each of the three named
successes. The count check in `run.sh` fails on the old 633 and passes at
630 after removing the extra increment. Neither pricing nor fixture data changed.

The base lattice crosses lots and ticks 1–5 with bps {0,1,25,30,10000}
and ppm {0,1,500,2000,1000000}. Add each scale ±1 and exactly at the
scale at rate 1, plus all caps together. For each operation and direction,
vary payer cash by −1, 0 and +1 around the charge, skipping negative cash.
The other side starts at 7 and the pot at 3. Separate rows test invalid
inputs, precedence, irrelevant rates, and limits of the receiver, pot and
total. The highest legal product is 10^18, below the u64 limit. Thus
codes 5–7 are unreachable under these caps. Direct helper tests exercise
multiplication limits separately from valid price inputs.

For the checker alone, pair each of 20 starting books with each of 20
proposed books (each book totals 0–3). Test both operations and directions,
amounts 0–3 and a half-atom residual. This gives 6,400 pairs across the
16 settings. Keeping unequal totals tests the third account independently.
For example, a funding transfer from (2, 0, 0) to (1, 1, 1) moves one atom
between the correct parties but also creates an atom in the fee pot.
An integer delta vector gives the expected result even for impossible
movements. The four controls divert a fee atom, alter only the residual,
use a noncanonical split, or credit an extra atom. Counts describe checks,
not unique economic scenarios.

## Reproduction record and limits

Base and compiler sources: `7dad677f1cb1413347626eeffc96ec9c0990ec11`.
Local replay used CPython 3.12.16 on Linux x86_64, with the relevant source
subset from that revision. Both compiler checks printed `ok`. The generated
Python hashes also matched separate `python3 -B -m compiler compile SOURCE
--target python --out OUTPUT` runs. Receipt SHA-256:

```text
ddae35163fdac46b8ea866a0751136bcc775eea15678a6a5e74979faa2de587f
```

This covers bounded synthetic model behavior. No full-domain proof, Lean,
sBPF, LiteSVM, deployment, live data, real positions, margin, liquidation
or venue behavior was tested or inferred. Repository-wide CI was not run.

Apache-2.0 under the repository's REUSE.toml. No external dependencies added.
OpenAI Codex prepared the implementation, test data, documentation and
automated local checks. No personal manual verification is claimed.
