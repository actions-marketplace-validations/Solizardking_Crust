# PL-05: PropAMM pricing arithmetic against an exact reference

Slot PL-05 of [#471](https://github.com/Solizardking/Crust/issues/471), allocated to Radzshinwoo
([@Radz91](https://github.com/Radz91)) in
[this comment](https://github.com/Solizardking/Crust/issues/471#issuecomment-8067973784).

**Question.** How far can integer versions of the PropAMM pricing formula be from the same formula without any
rounding, and in whose favour?

**Answer, for the model.**

- With whole basis points at every step, as on the upstream page, the price stays within 1.5 bps of the mark plus one
  tick of the exact price. The largest error seen at marks of 10^6 ticks and above was 1.488 bps of the mark.
- Rounding down at every step does **not** always round in one direction. The discount for two sides is subtracted, so
  rounding it down makes the spread larger.
- Dividing only once keeps the error below one tick, but written this way it takes numbers of up to 232 bits.

**Label:** model-level arithmetic check on synthetic inputs. No program was run, and this says nothing about whether
compiled code matches the model.

## Pinned sources

| What | Revision |
|---|---|
| `Solizardking/Crust` main | `70cb54b6d86a9ab56465de844a9b5a422a8e7ef7` |
| `aeyakovenko/percolator-lean`, the commit named when [#454](https://github.com/aeyakovenko/percolator-lean/issues/454) was closed | `8b22ba20ec602c8fe41be3a4f5d6a2fc41a1ebc9` |
| [`Percolator/Matchers/Audit/PropAmm.lean`](https://github.com/aeyakovenko/percolator-lean/blob/8b22ba20ec602c8fe41be3a4f5d6a2fc41a1ebc9/Percolator/Matchers/Audit/PropAmm.lean), the formulas | git blob `7b179a3de0be24c9aca5eb2e1353e3ecd6b07780`, SHA-256 `6dc6ecc3f47ccece8bce956e6969dd043f16d0b46e5b9455da629d68e449bac2` |

The page was unchanged at `d26ec1ab2cf59cb28ad310b9ad1f0abe9edd21cd`, that repository's main on 25 December 2026. Its
formulas are restated here in Python; no code was copied. Crust, this report and its author are independent of
Percolator, and nothing here is endorsed by it.

## The model

For one ask, with quantity `q = min(asked, fill limit)`:

```
half     = h                                       asks on one side only
         = h - h/2 * min(1, other / mine)          asks on both sides
impact   = q * impact_bps / 10^6                   bps
distance = mark * (100 * (half + impact) + rate * age) / 10^6
price    = max(mark, real) + distance              taker buys
         = min(mark, real) - distance              taker sells
```

`mine` and `other` are the values at the mark of the asks on the same and on the opposite side. A quote is refused unless
`0 < price <= 10^12` and the price is within the band around the mark.

The **reference** evaluates this with `fractions.Fraction` and rounds nothing. It is neutral because it favours neither
the maker nor the taker. The **integer variants** differ in where they round:

| Family | Intermediates |
|---|---|
| `bps_*` | whole basis points; `bps_floor` is the upstream page's own rule |
| `q8_*` | the same steps in 1/256 of a basis point |
| `single_*` | one fraction, divided once at the end |

Each family is run with `floor`, `ceil`, `half_up` and `half_even`, which makes 12 variants. Only `bps_floor` comes from
upstream. The others exist for comparison.

**Input bounds** (anything else is refused by name; 20 vectors test this):

| Input | Range |
|---|---|
| mark, real price | 1 to 10^12 ticks (1 tick is 10^-6 of the quote unit) |
| asked quantity, fill limit | 1 to 2^64 - 1 |
| half-spread, impact, band | 0 to 10,000 bps |
| age | 0 to the maximum age, which is at least 1 |
| settings together | `100 * (h + limit * impact / 10^6) + rate * max_age < 2^64` |
| value of the other asks, each side | 0 to 7 * (2^64 - 1) * 10^12 |

## Error bounds

Let `u` be one unit of the intermediates in ticks: `mark / 10^4` for `bps_*` and 1/256 of that for `q8_*`. The table bounds
integer distance minus exact distance. Above zero favours the maker, below zero the taker.

| Rounding | One side, or half-spread 0 | Both sides, `bps_*` | Both sides, `q8_*` | `single_*` |
|---|---|---|---|---|
| floor | above -(u+1), up to 0 | -(u+1) to 1.5u | -(u+1) to u | above -1, up to 0 |
| ceil | 0 to u+1 | -1.5u to u+1 | -u to u+1 | 0 to below 1 |
| half_up | ±(u+1)/2 | -1.5u-½ to u+½ | ±(u+½) | above -½, up to ½ |
| half_even | ±(u+1)/2 | ±(1.5u+½) | ±(u+½) | ±½ |

Why: the impact is off by less than one unit, or half a unit when rounding to nearest. In whole bps, halving an odd
half-spread is off by another half. Scaling by `other / mine < 1` cannot enlarge that, and its own division adds less than
one unit. The discount is subtracted, so its error changes sign. The last division adds less than one tick. This is an
argument on paper. The checks below look for a counterexample; they are not a machine-checked proof of it.

## Results

| Check | Cases | Failures |
|---|---|---|
| Committed vectors, 568 x 12 variants | 6,816 | 0 |
| Deterministic sweep, 40,000 x 12 variants | 480,000 | 0 |
| Rounding primitive, divisor 10^6: every remainder, both parities, 4 roundings | 8,000,000 | 0 |
| Rounding primitive, divisors 1 to 40 | 13,120 | 0 |
| Error bounds of `bps_*` and `q8_*` on a small grid, every combination | 509,184 | 0 |
| Older is never cheaper, and never beyond the widest distance | 397,704 | 0 |
| Negative controls caught | 15 of 15 | 0 missed |

Every quote is checked against its error bound, a second computation with Python's own rounding of fractions, the worse of
the two prices, and the band. `bps_floor` is also checked against the page's formula written out again.

**Largest errors**, over the vectors and the sweep, where both the variant and the reference give a quote. The last
column covers sweep cases with a mark of at least 10^6 ticks.

| Variant | Furthest below exact, ticks | Furthest above exact, ticks | Largest error, bps of the mark |
|---|---|---|---|
| `bps_floor` | -96,326,076.869 | 111,444,585.191 | 1.4879 |
| `bps_ceil` | -87,763,991.365 | 99,997,200.000 | 1.3405 |
| `bps_half_up` | -94,467,200.000 | 78,596,009.379 | 1.4091 |
| `bps_half_even` | -94,467,200.000 | 78,596,009.379 | 1.2911 |
| `q8_floor` | -337,750.000 | 384,887.855 | 0.0122 |
| `q8_ceil` | -306,248.456 | 387,825.000 | 0.0135 |
| `q8_half_up` | -335,229.237 | 264,663.836 | 0.0062 |
| `q8_half_even` | -335,229.237 | 264,663.836 | 0.0062 |
| `single_floor` | -1.000 | 0.000 | 0.0096 |
| `single_ceil` | 0.000 | 1.000 | 0.0094 |
| `single_half_up` | -0.500 | 0.500 | 0.0047 |
| `single_half_even` | -0.500 | 0.500 | 0.0047 |

The large tick numbers belong to marks near 10^12, where 1 bps is 10^8 ticks. The ±1 of `single_*` is rounded for the
table; the error itself stays below one tick.

**At small prices the tick dominates**, whatever the rounding. Largest error in bps of the mark, sweep:

| Mark, ticks | `bps_floor` | `q8_floor` | `single_floor` | `single_half_even` |
|---|---|---|---|---|
| 10^0 to 10^2 | 9,432.17 | 9,432.17 | 9,432.17 | 4,950.93 |
| 10^2 to 10^4 | 98.36 | 98.36 | 98.36 | 48.99 |
| 10^4 to 10^6 | 1.7765 | 0.9771 | 0.9771 | 0.4687 |
| 10^6 to 10^8 | 1.4617 | 0.0122 | 0.0096 | 0.0047 |
| 10^8 to 10^10 | 1.4879 | 0.0040 | 0.0001 | 0.0000 |
| 10^10 to 10^12 | 1.4722 | 0.0039 | 0.0000 | 0.0000 |

Measured against the exact *price* instead, the error has no useful limit, because a seller's price can be close to zero.
The largest is 33,323,333.33 bps, in `edge-046`: the exact price is 0.0003 ticks and rounding down gives 1 tick.

**Floor at every step goes both ways.** In the sweep, `bps_floor` was above the exact distance in 7,286 quotes and below
it in 21,911. Two vectors worked by hand show each direction:

- `anchor-008`: 3 bps, both sides of nearly equal value. Half of 3 rounds to 1, and 1 * 0.999999 rounds to 0, so there is
  no discount: 300 ticks, where 150.00015 is exact. That favours the maker.
- `anchor-007`: an impact of 0.999999 bps rounds to 0, so the distance is 0 ticks, where 9,999.99 is exact. That favours
  the taker.

The upstream page states these rounding steps openly, so this describes the rule and does not report a defect in it.
Every variant still quoted at the worse of the two prices or beyond, in every case.

**Rounding can also change whether there is a quote.** Of the 40,000 sweep cases:

| Variant | Quoted, exact refuses | Refused, exact quotes |
|---|---|---|
| `bps_floor` | 492 | 4 |
| `bps_ceil` | 1 | 4,262 |
| `bps_half_up` | 372 | 56 |
| `bps_half_even` | 370 | 59 |
| `q8_floor`, `single_floor` | 487 | 0 |
| `q8_ceil`, `single_ceil` | 0 | 4,248 |
| `q8_half_*`, `single_half_*` | 368 | 57 |

Nearly all of these have marks below 10^6 ticks. Rounding the band limit itself down loses nothing: a whole number of ticks is
within a limit exactly when it is within that limit rounded down. These counts describe the synthetic mix, not any market.

**Width.** The widest numerators at the stated limits are 119 bits for `bps_*`, 127 for `q8_*` and 232 for `single_*` as
written here. The first two fit in 128 bits and the last does not. The vectors reach all three.

## Negative controls

Each control changes one field of a correct variant and still claims to be that variant.

| Control | What is wrong | Vectors that catch it |
|---|---|---|
| NC01 | rounds up, claims floor | 433 |
| NC02 | rounds down, claims ceil | 433 |
| NC03 | rounds down, claims nearest | 230 |
| NC04 | only ties go the wrong way | 34 |
| NC05 | ties always go up, claims half to even | 23 |
| NC06 | page rule, last step rounds up | 333 |
| NC07 | page rule, impact rounds up | 155 |
| NC08 | one tick too low | 548 |
| NC09 | divides in 64-bit floating point | 26 |
| NC10 | `mark * share` wraps at 64 bits | 28 |
| NC11 | spread given to the taker | 403 |
| NC12 | starts from the better price for the taker | 135 |
| NC13 | bps taken as hundredths of a bps | 464 |
| NC14 | band limit rounds up | 13 |
| NC15 | no discount for two sides | 186 |

The 200 random vectors alone would miss NC04 and NC05. Only the vectors built to land on a tie catch them. NC05 is caught
only by the second computation, because a tie rounded the wrong way is still within half a tick.

## What this shows, and what it doesn't

**Mathematical checks.** Over the stated inputs, the 12 integer rules kept their error bounds in every case tried. The
rounding primitive is checked for every remainder modulo 10^6. Adding `2 * 10^6` to the input adds 2 to each result, so that
covers every input for that divisor.

**Not implementation assurance:**

- No Lean, sBPF, Rust or Crust program was built, run or read back. `bps_floor` agreeing with the page's formula says
  nothing about the compiled matcher. Upstream has its own proofs, and they were not replayed here.
- The error bounds over all inputs rest on the argument above. The grid and the sweep are finite.
- One ask is modelled, with the values of both sides given as inputs. Not modelled: noting a price, clocks and freshness,
  confidence, accounts, signatures, fees, margin, and how Core uses a quote.
- The reference is the same formula without rounding. It does not say the formula is a good one, or what a fair price is.
- This is a Python model, as proposed for this slot. There is no `.crust` source and no Crust receipt.
- All inputs are made up. There are no live markets, keys, signatures, transactions or deployments, and nothing here is
  trading advice.

## Run it again

Python 3.10 or later is expected to work; only the versions below were tried. No packages and no network are needed. From
the repository root:

```
cd evidence/pl05-propamm-pricing-arithmetic
python3 -B run_pl05.py --check
python3 -B -m unittest -v test_pl05
```

On Windows, use `py` instead of `python3`. `--check` recomputes everything in a temporary folder, compares it byte for byte
with the files here and with `SHA256SUMS`, and must end with `RESULT: PASS`. It takes about 20 seconds. `--write`
regenerates the files in place.

| Run | System | Python | Result |
|---|---|---|---|
| From the three `.py` files alone | Windows 11, build 26300, AMD64 | 3.14.3 | PASS, all hashes the same, 19 tests OK |
| From the three `.py` files alone | Ubuntu 26.04.1 LTS on WSL2, x86_64 | 3.14.4 | PASS, all hashes the same, 19 tests OK |

Both runs were made by the AI assistant on Radzshinwoo's computer.

**Radzshinwoo's own rerun**, 25 December 2026 at about 22:21 WITA (UTC+8), in Windows PowerShell:

- `py -B run_pl05.py --check` gave `RESULT: PASS` in 13.7 s. The hashes matched `SHA256SUMS`, 15 of 15 negative controls
  were caught, and there were 0 rule violations.
- `py -B -m unittest -v test_pl05` gave `Ran 19 tests in 1.010s` and `OK`.

## Files

| File | Contents |
|---|---|
| `pricing_model.py` | reference, integer variants, bounds, negative controls |
| `run_pl05.py` | vectors, checks, result files, hash comparison |
| `test_pl05.py` | 19 self-checks, with expected values worked by hand |
| `vectors.json` | 568 synthetic inputs with the exact results as fractions |
| `results.csv` | every vector with every variant |
| `summary.csv`, `summary.json` | tallies and largest errors |
| `negative_controls.json` | what caught each control |
| `SHA256SUMS` | hashes of the eight files above |

## AI assistance

Claude (Opus 5.6, through Claude Code) wrote the model, the tests and this report at Radzshinwoo's direction, and ran the
checks listed above.

**Review by Muse, an AI agent, 25 December 2026.** Muse independently checked the allocation, the scope, the tally
arithmetic (9,406,824 cases, 0 failures), the negative controls (15 of 15), the 19 tests, Radzshinwoo's own rerun (PASS and
OK, matching hashes), the proposed path `evidence/pl05-propamm-pricing-arithmetic/`, that nothing had been pushed, opened as
a pull request or commented at that point, and the risks around Python versus native `.crust` and the confirmation of no
other active slot.

No independent person has reviewed this yet.
