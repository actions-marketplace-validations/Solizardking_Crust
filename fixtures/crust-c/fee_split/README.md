# fee_split: a basis-point split that loses nothing

```c
if (bps > 10000u) {
    return (unsigned __int128)amount << 64;
}
uint64_t share = (uint64_t)((unsigned __int128)amount * bps / 10000u);
uint64_t rest = amount - share;
return ((unsigned __int128)share << 64) | rest;
```

The function has two outputs. The C subset has no pointers or structs, so both
come back in one value: the share is `(uint64_t)(r >> 64)` and the remainder is
`(uint64_t)r`. The share is rounded down and the remainder is whatever is left.
Above 10000 basis points the share saturates at the amount and the remainder is
zero.

## What is proved

For every pair of `uint64_t` inputs, in Crust's C model:

| Obligation | Claim |
| --- | --- |
| `product_fits` | `amount * bps` does not wrap in 128 bits |
| `share_capped` | The share is at most `amount`, and equals `amount` from 10000 basis points up |
| `exact_sum` | The share plus the remainder equals `amount` |
| `matches_spec` | The result equals the rule in `spec.json` |

The last three also say that the result is defined. In `spec.json` the
saturated case is the `refusal` clause, the only condition the spec language
has. The spec must include witnesses for a share that rounds down, for 10000 and
for 10001 basis points. GCC replays them.

## Refuted version

`fee_split_floors_both.c` computes the remainder as its own rounded-down share,
`amount * (10000 - bps) / 10000`. When the division is not even, both halves
round down and one unit disappears.

| Counterexample (amount, bps) | C returns (share, remainder) | Correct | Refuted |
| --- | --- | --- | --- |
| 1, 5000 | 0, 0 | 0, 1 | `exact_sum`, `matches_spec` |

UBSan does not report it. Every step is defined in C.

## Commands

From the repository root, with Lean 4.36.0 and GCC:

```bash
s=fixtures/crust-c/fee_split
python3 -m crustcli prove-c $s/fee_split.c --spec $s/spec.json --out receipt.json
python3 -m crustcli verify-c receipt.json
python3 $s/differential.py --random 1000000
```

The last command compares the compiled C and Crust's interpreter with unbounded
integers. It is testing on the inputs it tries, not a proof.

## Scope

This is a synthetic example over two numbers. It covers no accounts, tokens or
Solana runtime. The receipts are evidence about Crust's C model, not proofs
about compiled machine code, and none of this is an audit.
