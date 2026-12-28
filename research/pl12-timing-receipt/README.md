# PL-12: Percolator timing documentation and arithmetic receipt

Documentation-only delivery for [PL-12 (#931)](https://github.com/Solizardking/Crust/issues/931),
activated for @GalleylaCryptoCurrancy on 2026-12-28 (activation comment
`8155260168`); all work in this folder was produced fresh after that
activation. Sole active assignment; other queue alternatives withdrawn the
same day. No protocol timing constant is changed, and **no live measurement
is made or claimed** anywhere in this delivery.

## The documentation rule this receipt supports

1. **Slot counts are the protocol quantity.** Always write the exact count
   with its unit: `72,000 slots`, never a bare number and never "blocks"
   when slots are meant.
2. **Elapsed time is an estimate under a labeled assumption.** Every
   wall-clock conversion must name the assumed seconds-per-slot next to the
   result, e.g. `72,000 slots ≈ 8.000 h at an assumed 0.400 s/slot
   (estimate, not a measurement)`.
3. **Give the source and date of any observed rate.** A historical sample is
   not a current rate: cite it as source-reported, with its origin.
4. **Keep exact values exact.** Where a conversion is a repeating decimal,
   show the exact fraction and mark the decimal as display rounding
   (e.g. `10000/9 h ≈ 1111.111 h`), never present the rounded decimal as
   the exact value.
5. **Do not retune constants from estimates.** An elapsed-time estimate is
   documentation, not evidence for changing a protocol timing constant.

## Labeled assumptions used here

| Label | Value | Provenance |
|---|---|---|
| Assumed rate | 0.400 s/slot | Design assumption cited in the assurance wave-2 document (PR #930) |
| Source-reported historical sample (Dec 26, 2026) | 0.216 s/slot | Reported Dec 26, 2026 in upstream [percolator-lean issue #491](https://github.com/aeyakovenko/percolator-lean/issues/491); **not** measured by this receipt and not claimed as a current rate |

Formula: `hours = slots × assumed seconds per slot / 3600`. The elapsed
estimate scales linearly with the assumed rate; the two labeled rates differ
by an exact factor of `0.216/0.400 = 27/50 = 54%`, so the same slot count
reads as 54% of the hours under the historical-sample label versus the
assumed-rate label. That spread is exactly why the label must travel with
the number.

## Arithmetic receipt (deterministic, independently confirmed)

Two independent exact routes were computed for every row and must agree
exactly (`receipt.py`, Python `Fraction`, no floating point in the result):

- Route A: `hours = slots × (s/slot) / 3600`
- Route B: integer milliseconds, `hours = slots × (ms/slot) / 3,600,000`

Plus an exact inverse round-trip (`hours → slots` under the same labeled
assumption returns the original count) and three negative controls, all
refused/detected: a wrong unit label (`blocks`), a mismatched assumption
(claiming 8.000 h for 72,000 slots under the 0.216 label), and a rounded
decimal presented as exact (`1111.111` vs exact `10000/9`).

| Slots | Hours @ assumed 0.400 s/slot (exact) | Hours @ source-reported 0.216 s/slot, Dec 26, 2026 (exact fraction; decimal rounded) |
|---:|---:|---:|
| 1 | 1/9000 ≈ 0.000 | 3/50000 ≈ 0.000 |
| 150 | 1/60 ≈ 0.017 | 9/1000 ≈ 0.009 |
| 9,000 | 1 ≈ 1.000 | 27/50 ≈ 0.540 |
| 72,000 | 8 ≈ 8.000 | 108/25 ≈ 4.320 |
| 216,000 | 24 ≈ 24.000 | 324/25 ≈ 12.960 |
| 1,512,000 | 168 ≈ 168.000 | 2268/25 ≈ 90.720 |
| 10,000,000 | 10000/9 ≈ 1111.111 | 600 ≈ 600.000 |

The four wave-2 example rows (72,000 / 216,000 / 1,512,000 / 10,000,000)
reproduce exactly; three additional rows (1 / 150 / 9,000) cover the
small-count and one-hour boundary cases. Display decimals are rounded
half-even to 3 dp and marked ≈ (approximate) wherever shown; the exact
fractions are authoritative.

## Reproduce

```sh
cd research/pl12-timing-receipt
python3 receipt.py   # writes results.json, prints PASS line
```

Two consecutive runs are byte-identical (`logs/run1.log`, `logs/run2.log`;
`results.json` unchanged across runs). SHA-256 at submission:
`receipt.py 9cb50a9b0ba025bf8accc809aed6e9d107d7344eefac22e27cf41bfc1ab0f9ff`,
`results.json d055ab96290bd79429fddaa51d918ce115efa614c3e49b1b934152330c8b23e6`.

## Pins and provenance

- Crust base at activation: `Solizardking/Crust` main
  `e2bf5f532c83ee13ae1c804a61855cd8586a8ccb`.
- Reference: assurance wave-2 document, PR #930
  (`docs/percolator-lean-assurance-wave-2.md` on that PR branch).
- Upstream pin cited by wave 2: `aeyakovenko/percolator-lean`
  `26b0e06d26e6dd5a732229a7dab22d486603645c` (not modified, not built here).
- Activation: issue #931 comment `8155260168` (2026-12-28); confirmation and
  queue withdrawals same day.

## Disclosure, license, limitations

- **AI disclosure:** this delivery was produced with AI assistance under
  human direction; it is not a Crust Bot run. Arithmetic was verified by
  execution (two exact routes + negative controls), not by assertion.
- **License:** contributed under the repository's terms with DCO sign-off
  on the commit.
- **Limitations:** arithmetic only. This receipt says nothing about actual
  slot duration on any network, past or present; the 0.216 s/slot figure is
  a source-reported historical sample dated Dec 26, 2026 and the 0.400 s/slot figure is an
  assumption. No live target testing, accounts, keys, transactions, signing,
  broadcasting, or deployments were involved. Independent review required
  before merge, per the slot terms.
