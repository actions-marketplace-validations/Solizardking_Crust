# Native finance port: 6 of 14 operations

The `sbpf-finance` target type-checks a Crust source module and
emits a self-contained sBPF ELF with no Rootbit bytes linked. Missing
opcodes reject. Vesting, Rent, Block Fit, Compute Budget and Priority Cost use restricted source profiles;
this target does not lower arbitrary Crust code.

| Operation | Native Crust mean CU | Full Rootbit v2.5.0 mean CU |
| --- | ---: | ---: |
| Vesting (9) | 47.5744 | 68.0066 |
| Vault Coverage (10) | 50 | 53 |
| Rent Transition (11) | 55.6266 | 73.7206 |
| Compute Budget (12) | 61.3826 | 95.2113 |
| Priority Cost (13) | 89 | 120.5 |
| Block Fit (14) | 49.4029 | 71.8511 |

The unmodified Rust/LiteSVM 0.18.1 harness checked the full output account
on 10,000 accepted cases per operation. All four previous CU results were
unchanged from the four-op ELF; the new ELF is 2,184 B and rebuilt
byte-for-byte. Crust implements six operations, while Rootbit's baseline
retains all 14: this is not a full-suite ranking or formal proof.

See [the six-op receipt](receipts/finance-six-op.json),
[the historical four-op receipt](receipts/finance-four-op.json),
[the historical two-op receipt](receipts/finance-two-op.json), and
[the pinned full baseline](../benchmarks/rootbit-vault-coverage/README.md).

## Reproduce

From Crust's root, use the full corpus and unmodified `decisions` binary
produced by the baseline recipe. Set `FULL_CSV`, `DECISIONS` and
`BASELINE_CSV` to absolute paths. `BASELINE_CSV` is the full Rootbit CSV,
not the hybrid CSV.

```sh
out=$(mktemp -d)
mkdir -p "$out/bin/rootbit"
python3 -m crustcli compile native/examples/finance.crust --target sbpf-finance --out "$out/bin/rootbit/full.so"
awk -F, '$2==9 || $2==10 || $2==11 || $2==12 || $2==13 || $2==14' "$FULL_CSV" > "$out/full.csv"
(cd "$out" && "$DECISIONS" --full rootbit > native.csv)
python3 -m native.finance_score "$BASELINE_CSV" "$out/native.csv" "$out/full.csv" "$out/bin/rootbit/full.so"
python3 -m unittest -v tests.test_native_finance
```

The Rust corpus is success-only. Python tests independently cover vesting
overflow, rent boundaries, legacy budget rounding wrap, priority reward wrap,
saturation, guard failures and unchanged account state on rejection.

## Next

Integrate the parallel wide-arithmetic and Claim lane.
Then add wide mul/div with exact rounding for the remaining operations.
Rank CU and ELF size on the full 14-op corpus, with separate held-out
boundary and rejection cases.
