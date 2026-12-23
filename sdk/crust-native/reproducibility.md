# Arithmetic fixture reproducibility

The arithmetic corpus is a fixed Cartesian product of seven values:
0, 1, 2, 9999, 10000, 18446744073709551614, 18446744073709551615.
Each row has a checked addition and subtraction expectation in decimal
strings, with null denoting arithmetic outside the u64 range.

A host arbitrary-precision review recomputed all 49 input pairs, with
98 expected results, and caught three synthetic corpus integrity controls:
a missing row, a duplicated row and a changed expected result. This is
evidence about the stored expectations only. Neither Crust execution nor
a solver proof was performed.

For future compiler replay, use the existing documented compiler commands
and compare its outputs independently with the fixed corpus. A corpus
that is missing a required suite, contains duplicate identities or has
zero executed cases must not be reported as a successful complete replay.
Distinguish expected outcomes, observed outcomes, and proof obligations.

The suggested JSON fixture dispatcher, package manifest and SDK CLI are
not implemented. No agent policy, trading route, automated approval or
execution capability is part of this research preview.

A separate rounding corpus records 42 synthetic allocation cases, including maximum u64. The host mathematical reference confirmed all four components sum to the original total and the rounding remainder is at most one unit. No allocation or payment is executed; no Crust proof is claimed.

The supplied mint/burn design is not adopted: authority and holder authorization cannot be established from a data field alone. Existing token lifecycle and ABI remain unchanged.
