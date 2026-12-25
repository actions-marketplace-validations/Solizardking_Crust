# Native Crust ports of the Crust-C fixtures

The two Crust-C fixtures, rewritten as native Crust specs and proved
with the toolchain prover (`crust prove`). The C originals stay where
they are; these are twins, not replacements.

| Port | Native twin of | Obligations |
| --- | --- | --- |
| [`capped_debit.crust`](capped_debit.crust) | [`../capped_debit/capped_debit.c`](../capped_debit/capped_debit.c) | 3/3 proved |
| [`swap_quote.crust`](swap_quote.crust) | [`../swap_quote/swap_quote_fixed.c`](../swap_quote/swap_quote_fixed.c) (the widened fix) | 4/4 proved |

`capped_debit` carries the C receipt's three claims (a successful
debit leaves the exact balance, a refusal leaves it unchanged, the
result matches the rule in `spec.json`). `swap_quote` is the fixed
quote: a 0.3% input fee, floor division, no wrap. Its obligations pin
it to the mathematical spec on the spec's domain, prove the value at
the refutation witness, bound it by the output reserve, and show it
agrees with the wrapping form exactly where that form does not wrap.

Receipts are the toolchain prover's, in
[`../receipts/v1/`](../receipts/v1/) next to the C receipts:
`capped-debit-crust.json` and `quote-crust.json`. Re-check one with:

```bash
python3 -m crustcli verify fixtures/crust-c/receipts/v1/quote-crust.json
```

## Negative controls

[`controls/`](controls/) holds the broken variants, one per broken C
fixture. Each control's receipt records the refusal: the spec is
**not verified**, the false obligations are marked failed, and a
`counterexample` obligation, proved by the kernel, pins the input
that breaks the rule.

| Control | Broken rule | Counterexample |
| --- | --- | --- |
| `capped_debit_unguarded` | No overdraft check | (1000, 1001): returns 0 here, must return 1000 |
| `capped_debit_refuses_exact` | `>=` in place of `>` | (1000, 1000): returns 1000, must return 0 |
| `swap_quote_wrapping` | Product and sum wrap at 2^64 | (10000000000, 1000000000, 10000000000): returns 680608899, spec 9088422971 |

One modelling difference: the unguarded C debit wraps to 2^64 - 1,
while the unguarded port's subtraction truncates to 0. Both break the
same obligation. The wrapping quote control also proves its
safe-region obligation: it agrees with the spec exactly where
nothing wraps, which is what makes it a faithful control.

## Differential

[`differential.py`](differential.py) compares the ports (evaluated
through the Lean model modules the compiler generates), the compiled
C references (gcc), and the mathematical specs on generated inputs:
the spec witnesses, a boundary grid (0, exact balance, one above,
2^32 and 2^63 edges, 2^64 - 1), and seeded randoms. Latest run
([`differential-result.json`](differential-result.json)):

| Function | Cases | Port vs C vs spec |
| --- | ---: | --- |
| `capped_debit` | 469 | 0 disagreements |
| `swap_quote` | 1,224 | 0 disagreements (680 cases take the widened path, product ≥ 2^64) |

The wrapping C kernel is run as a control and disagrees with the
spec on 722 of 1,216 runnable cases, the witness included (8 cases
are excluded: the wrapped denominator is 0 there and compiled C
traps instead of returning). The buggy output is never the ground
truth; the spec is.

## Scope

The C receipts are C-model evidence, not compiled C machine-code
proofs. The backend comparison is testing, not a proof. These native
ports are model-level Crust programs: their proofs are about the
Crust model of the two functions, and say nothing about the C code,
GCC's output, or any deployed program.
