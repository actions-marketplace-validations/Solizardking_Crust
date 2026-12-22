# Wide muldiv, native Claim (2) and Wallet (1), isolated lane

`compiler/sbpf_finance_wide.py` adds exact `floor(a * b / d)` over a 128-bit
product and a two-op image (Wallet, Claim) on the finance ABI (one writable,
program-owned 48-byte output account; 80-byte instruction data). It does not
touch `sbpf_finance.py`; wiring these into the shared dispatcher is
integration work for the primary lane.

| 10,000 accepted fixtures each | Crust two-op ELF, mean CU | Full Rootbit v2.5.0, mean CU |
| --- | ---: | ---: |
| Wallet (1) | 54.1388 | 112.2676 |
| Claim (2) | 134.8227 | 233.6341 |
| Claim, `raised < 2^42` (5,000) | 80 | 226.491 |
| Claim, `raised >= 2^42` (5,000) | 189.6454 | 240.7772 |
| ELF size | 2,560 B (two ops) | 10,248 B (14 ops) |

All 20,000 pairs used fewer CU; the unmodified Rust harness asserted the
full output account on each. This is an isolated two-op ELF against the
full 14-op baseline: a development measurement, not a ranking, and the CU
will change once these sit behind the shared dispatcher. No Lean kernel
check was run for this lane; the evidence is differential testing.

Receipts: [Rust harness](receipts/finance-wide-two-op.json),
[fresh seeded lane with rejections](receipts/finance-wide-two-op-fresh.json)
(60,000 cases, 24,026 rejections, 0 mismatches, account unchanged on reject).
The earlier [Claim-only receipts](receipts/finance-wide-claim.json) describe
the 2,288 B image that the Claim profile alone still compiles to.

## Helper interface

`emit_muldiv(asm, reject, slot=-8)`: general helper, inlined.

- In: `r6 = a`, `r7 = b`, `r8 = d`. Out: `r6 = floor(a*b/d)`; falls through.
- Rejects by jumping to `reject` (no writes made by the helper) when
  `d == 0` or the quotient exceeds u64. A wide product with a u64 quotient
  is accepted.
- Clobbers `r0`, `r2`-`r9` and the stack word at `r10+slot`. Preserves `r1`.
- No relocations, syscalls, or calls. sBPF v3 subset only: no `lddw`, PQR,
  or `sub imm`. The only loop is the Knuth digit correction (at most two
  rounds per digit).

Claim uses two specializations, both guarded so behavior is identical for
every u64 input:

- `raised < 2^42`: three u64 divisions per share over 21-bit chunks of
  `paid` (valid because `paid <= raised`).
- otherwise: `paid` is shifted with `raised` during normalization, so the
  product is already the normalized dividend and the overflow guard is
  unreachable. Both shares reuse the normalization and limbs.

Wallet computes `muldiv(max(floor, raised), bps, 10000)` with
`1 <= bps <= 10000` as `sq*bps + floor(sr*bps/10000)` for
`soft = sq*10000 + sr`; both terms and the sum fit u64, so no overflow guard
is reachable there either.

Source profile: `native/examples/finance_wide.crust`. `muldiv` is a target
intrinsic there; making it a first-class Crust builtin (type checker,
interpreter, Lean codegen) is a shared change and is not included.

## Reproduce

Build the pinned baseline as in
[the baseline runbook](../benchmarks/rootbit-vault-coverage/README.md)
(Rootbit e582f7d8, Lean-Rattle d9db0597, Rust 1.100.1). Set `FULL_CSV`,
`DECISIONS` and `BASELINE_CSV` to absolute paths.

```sh
out=$(mktemp -d)
mkdir -p "$out/bin/rootbit"
python3 -c "import sys; from compiler.sbpf_finance_wide import compile_finance_wide as c; open(sys.argv[2],'wb').write(c(open(sys.argv[1]).read()))" native/examples/finance_wide.crust "$out/bin/rootbit/full.so"
awk -F, '$2==1 || $2==2' "$FULL_CSV" > "$out/full.csv"
(cd "$out" && "$DECISIONS" --full rootbit > native.csv)
python3 -m native.finance_wide_score score "$BASELINE_CSV" "$out/native.csv" "$out/full.csv" "$out/bin/rootbit/full.so"
python3 -m native.finance_wide_score fresh "$out/bin/rootbit/full.so" --seed 20261221 --count 30000
python3 -m unittest -v tests.test_native_finance_wide
```
