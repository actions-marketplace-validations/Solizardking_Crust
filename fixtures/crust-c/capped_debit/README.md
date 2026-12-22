# capped_debit: a debit that refuses overdrafts

```c
if (amount > balance) {
    return balance;
}
return balance - amount;
```

The function returns the balance after the call. A refusal returns the old
balance, so it looks the same as a debit of zero. A caller that needs to tell
them apart must compare the inputs.

## What is proved

For every pair of `uint64_t` inputs, in Crust's C model:

| Obligation | Claim |
| --- | --- |
| `success_debits` | If `amount <= balance`, the result plus `amount` equals `balance` |
| `refusal_unchanged` | If `amount > balance`, the result equals `balance` |
| `matches_spec` | The result equals the rule in `spec.json` |

The spec must include witnesses for amount zero, the exact balance and one above
it. GCC replays them.

## Refuted versions

| File | Mistake | Counterexample (balance, amount) | C returns | Correct |
| --- | --- | --- | ---: | ---: |
| `capped_debit_unguarded.c` | No overdraft check | 1000, 1001 | 18446744073709551615 | 1000 |
| `capped_debit_refuses_exact.c` | `>=` in place of `>` | 1000, 1000 | 1000 | 0 |

UBSan reports neither. Unsigned wraparound is defined in C.

## Commands

From the repository root, with Lean 4.36.0 and GCC:

```bash
d=fixtures/crust-c/capped_debit
python3 -m crustcli prove-c $d/capped_debit.c --spec $d/spec.json --out receipt.json
python3 -m crustcli verify-c receipt.json
```

## Scope

This is a synthetic example over two numbers. It covers no accounts, signers,
tokens or Solana runtime, and it is not a proof about compiled machine code.
