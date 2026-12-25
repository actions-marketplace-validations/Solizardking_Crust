# Crust-C independent backend migration

Status: research proposal; no existing backend or receipt semantics changed.

The current `prove-c` and `verify-c` supported profiles are capped debit, constant-product quote and saturating fee split. All use the Lean C integer model. The native Crust program prover uses Z3, but has a different source language and semantics. In particular, C unsigned arithmetic wraps and Crust checked arithmetic traps. They cannot be substituted without a correspondence argument.

## First isolated comparison

The capped debit reference returns the original balance if amount exceeds balance, otherwise the exact difference. A second mathematical expression subtracts zero for an out-of-range debit and subtracts the amount otherwise. These two expressions agree by case analysis. An exhaustive comparison of all 65,536 pairs of 8-bit inputs and 49 full-width boundary pairs found zero disagreements. This is a mathematical fixture comparison, not a C source or binary proof, and not a run of either proof checker.

## Corner-lattice comparison

The comparison now covers the capped debit and the quote on the full corner lattice, run by `python3 -m crust_c.corner_lattice`. The corpus is every combination of derived boundary values per input -- 0, 1, the fee and rounding edges, the exact-balance diagonal, values at and just past the 2^64 wrap point of each intermediate product and sum, and 2^64 - 1 -- not a sample. The small-domain sweep above is rerun unchanged inside the same run: all 65,536 pairs of 8-bit capped-debit inputs, zero disagreements.

Capped debit takes 28 boundary values for each of balance and amount, 784 cases in all, including 28 exact-balance cases and 378 refusals. The constant-product quote takes 36 values of `amount_in`, 24 of `reserve_in` and 26 of `reserve_out`, 22,464 cases in all. Of those, 20,566 are inside the profile domain; 1,872 are excluded because `amount_in * 3` reaches 2^64 and 26 because the denominator is zero, and excluded cases are counted, not compared -- the proof makes no claim there. Among the in-domain cases, 9,024 put `net_in * reserve_out` at or past 2^64 and 1,638 put `reserve_in + net_in` at or past 2^64, so the widened arithmetic is exercised across both wrap points, including cases exactly at them.

Each in-domain case is compared against the mathematical spec three ways: the Crust-C interpreter on the fixture source, and the fixture compiled by GCC at `-O0`, `-O2` and `-O0` with UBSan. At revision `d80226d6aa7d7cb1772bd02c1e5cfb4351a9e7c5`, with Python 3.12.3 and GCC 13.3.0 on `x86_64-linux-gnu`, every lane found zero disagreements for both profiles. Four deliberately wrong variants run over the same lattice and are all caught: a debit that refuses the exact balance disagrees 27 times, an unguarded wrapping debit 378 times, the narrow uint64 quote 9,747 times (and is undefined on 52 more, where its wrapped denominator is zero), and a quote with the fee rounded up 6,326 times (undefined on 26 more). This is testing on a defined corpus, not a proof: it says nothing about inputs outside the lattice, about the excluded region, or about code from any other compiler, and it does not replace the Lean check.

## Release requirements

- Specify pinning, mathematical domains, C wrapping, truncation, promotions, signed overflow and undefined behavior before introducing a new backend.
- Independently reproduce the existing profile outcomes using the same supported source/spec pairs and existing regression tests. Unsupported cases remain unknown.
- Distinguish solver outcomes, bounded testing, machine-checked proof artifacts and independently checked certificates in reports.
- Keep all existing receipts and the Lean backend unchanged until an independent implementation and review establish correspondence. A new receipt format must explicitly identify its checker and version.
- Never silently substitute an incomplete checker or interpret a timeout as proof.
- Publish the scope of any replacement and retain the independent Lean check as an optional cross-check.

No new CLI flags, proof backend, network operation, or agent runtime are introduced.
