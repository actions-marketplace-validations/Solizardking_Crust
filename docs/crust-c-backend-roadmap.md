# Crust-C independent backend migration

Status: research proposal; no existing backend or receipt semantics changed.

The current `prove-c` and `verify-c` supported profiles are capped debit and constant-product quote. Both use the Lean C integer model. The native Crust program prover uses Z3, but has a different source language and semantics. In particular, C unsigned arithmetic wraps and Crust checked arithmetic traps. They cannot be substituted without a correspondence argument.

## First isolated comparison

The capped debit reference returns the original balance if amount exceeds balance, otherwise the exact difference. A second mathematical expression subtracts zero for an out-of-range debit and subtracts the amount otherwise. These two expressions agree by case analysis. An exhaustive comparison of all 65,536 pairs of 8-bit inputs and 49 full-width boundary pairs found zero disagreements. This is a mathematical fixture comparison, not a C source or binary proof, and not a run of either proof checker.

## Release requirements

- Specify pinning, mathematical domains, C wrapping, truncation, promotions, signed overflow and undefined behavior before introducing a new backend.
- Independently reproduce the existing profile outcomes using the same supported source/spec pairs and existing regression tests. Unsupported cases remain unknown.
- Distinguish solver outcomes, bounded testing, machine-checked proof artifacts and independently checked certificates in reports.
- Keep all existing receipts and the Lean backend unchanged until an independent implementation and review establish correspondence. A new receipt format must explicitly identify its checker and version.
- Never silently substitute an incomplete checker or interpret a timeout as proof.
- Publish the scope of any replacement and retain the independent Lean check as an optional cross-check.

No new CLI flags, proof backend, network operation, or agent runtime are introduced.
