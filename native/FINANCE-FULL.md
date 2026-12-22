# Native finance: all 14 Rootbit operations in one Crust ELF

`crust compile native/examples/finance_amm.crust --target sbpf-finance-full`
emits one 9,952 B sBPF v3 ELF that runs all 14 operations of
[Rootbit's](https://github.com/SrMessiSOL/rootbit) finance benchmark. Rootbit's
reference build of the same 14 operations is 10,248 B.

## Result

Rootbit's own unmodified Rust harness (`decisions --full rootbit`, Rust
1.97.1, LiteSVM 0.18.1) ran the full official corpus: 140,000 accepted
cases, 10,000 per operation. The harness asserts the full 48-byte output
account on every case. Crust used fewer compute units than Rootbit v2.5.0
(e582f7d8) on **every one of the 140,000 paired cases**: 140,000 wins, 0
ties, 0 losses.

| Operation (opcode) | Crust mean CU | Rootbit mean CU | Lower by | Crust max | Rootbit max |
| --- | ---: | ---: | ---: | ---: | ---: |
| Wallet (1) | 56.14 | 112.27 | 50% | 58 | 122 |
| Claim (2) | 118.07 | 233.63 | 49% | 170 | 271 |
| Swap (input fee) (3) | 176.70 | 416.42 | 58% | 187 | 449 |
| Swap (output fee) (4) | 172.69 | 418.77 | 59% | 183 | 455 |
| Add Liquidity (5) | 273.06 | 471.80 | 42% | 417 | 515 |
| Remove Liquidity (6) | 156.61 | 251.88 | 38% | 179 | 278 |
| Pump Curve (7) | 94.61 | 465.69 | 80% | 108 | 478 |
| Fee Schedule (8) | 125.69 | 468.68 | 73% | 500 | 2,367 |
| Vesting (9) | 52.57 | 68.01 | 23% | 57 | 77 |
| Vault Coverage (10) | 50.00 | 53.00 | 6% | 50 | 53 |
| Rent Transition (11) | 60.63 | 73.72 | 18% | 66 | 76 |
| Compute Budget (12) | 66.38 | 95.21 | 30% | 71 | 111 |
| Priority Cost (13) | 88.00 | 120.50 | 27% | 89 | 122 |
| Block Fit (14) | 54.40 | 71.85 | 24% | 56 | 74 |
| **All 140,000** | **110.40** | **237.24** | **53.5%** | 500 | 2,367 |

Receipts: [paired harness score](receipts/finance-full-14-op.json) and the
[fresh lane](receipts/finance-full-14-op-fresh.json). The fresh lane has
28,000 seeded cases across all 14 opcodes plus unknown opcodes, with 13,000+
rejections and boundary values. It found 0 mismatches against the
big-integer reference, and every rejection failed with the account
unchanged.

## Against Rootbit 3.5

Rootbit v2.5.0 is not its best build. Against the 3.5 range build
(8,392 B) on a seed drawn after both binaries were frozen, Crust averages
110.41 CU and Rootbit 139.86 over 140,000 accepted inputs, with equal weight per
operation. Rootbit is lower on five operations by 0.2 to 1.5 CU. The per-operation
table is in [BENCHMARK.md](../BENCHMARK.md#all-14-finance-operations).

```sh
python3 -m native.finance_rematch CRUST_ELF ROOTBIT_ELF CORPUS_CSV --seed SEED
```

## Head to head on fresh inputs, v2.5.0

The corpus is Rootbit's own. To check the claim off the corpus too, the
fresh lane can run Rootbit's pinned reference ELF (sha256 `f30f6284…`, not
distributed here) next to Crust's in one LiteSVM, on the same seeded inputs
(`--rootbit PATH`). Receipt:
[finance-full-14-op-vs-rootbit.json](receipts/finance-full-14-op-vs-rootbit.json)
(seed 20261220, 28,000 cases).

- **0 disagreements.** Both binaries return the same output and the same
  accept/reject on every case.
- **Crust is cheaper on every paired case:** all 15,455 accepted cases and
  all 11,985 rejections, with 0 ties and 0 losses.
- **Five-seed sweep** (`finance_full_score sweep`; seeds 20261220, 1, 777,
  424242 and 99991 at 56,000 cases each): of 274,400 paired cases in the 14
  operations, Crust is cheaper on all of them (154,691 accepted, 119,709
  rejected), with 0 ties, 0 losses and 0 output disagreements. Receipt:
  [finance-full-14-op-sweep.json](receipts/finance-full-14-op-sweep.json).

The sweep needs Rootbit's pinned ELF, which is not redistributed, so CI
cannot rerun it. CI instead checks the saved receipt (same Crust image,
no tie or loss, 0 disagreements) through `test_native_finance_full`.

This is sampling, not a proof. It supports "cheaper on every case tried",
across the official corpus and about 300,000 fresh cases. It does not
prove "cheaper on every possible input". The narrowest observed margin
in the sweep is 2 CU (an Add Liquidity rejection); on the official corpus
it is 3 CU (Vault Coverage).

Small operands need care: a product that fits u64 is one multiply and one
division, so Claim, Remove and Add Liquidity test for a narrow operand before the
128-bit path. Without that test about 2% of fresh cases cost more than v2.5.0.

## How it is built

- **Opcodes 9-14** are the receipted six-op image
  ([FINANCE-PORT.md](FINANCE-PORT.md)), byte-for-byte, except for one
  retargeted jump: the "opcode != 10" dispatch branch now enters the
  appended code. That code dispatches Add Liquidity and Claim, then sends
  opcode 13 straight to its six-op body and opcodes 9, 11, 12 and 14 back
  to the six-op chain (four extra instructions for those four).
  `test_native_finance_full` checks that exactly one instruction differs
  and that its opcode, registers and immediate are unchanged.
- **Opcodes 1-8** are appended after it, with a dispatcher that tests the
  tightest-margin operations first.
- **Exact wide arithmetic, cheapest form first:**
  - `x*r/10^9` with `r < 10^9` (swap fees) splits `x` at 10^9, so every
    term fits in u64.
  - `x*y/10^18` with `x, y <= 10^18` (the schedule's binary-exponentiation
    decay) splits both factors at 10^9.
  - `a*x/d` with `a <= d` (Claim, both swaps, Add and Remove Liquidity) scales
    `a` and `d` by `floor((2^64-1)/d)`. That puts the divisor's top bit in place
    with one division and two multiplies, and the quotient always fits u64. Two
    base-2^32 digits follow, each corrected at most twice. Claim and Remove share
    the scaling between their two quotients, and use three u64 divisions each when
    `d < 2^42`.
  - Add Liquidity has cheaper paths for a narrow operand, and a general
    128-bit `muldiv` when both operands exceed the divisor.
  - The ceiling is recovered from low words: `a*b - q*d < d`, so it is nonzero
    exactly when `lo64(a*b) != lo64(q*d)`.
- **Pump Curve** needs no 128-bit arithmetic. The curve is constant-product, so
  the amount bought is `VT - 1 - floor(VT*VS / (VS+q))`, two u64 divisions, and
  buying it back costs exactly `q` again.
- [`FinanceFast.lean`](FinanceFast.lean) proves these identities, the correction
  bound, and that each omitted kernel check cannot fail. It is about natural
  numbers, not the emitted bytes.
- **Add Liquidity** does not divide again on the side that sets
  `delta = min(shares)`. With `share*res = dep*liq - rem`, its cost is
  exactly `dep - floor(rem/liq)`.
- **The decay loop exits early** once the factor or the accumulator
  reaches zero (both exact).
- **sBPF v3 internal calls** (`call` with src = 1, pc-relative) share the ratio
  code across operations. Each call gets its own frame, and the caller's r6-r9
  survive.

`emit_muldiv` rejects a quotient of 2^64 or more where the kernels truncate.
At every call site the quotient is bounded by an operand, so that branch is
unreachable on inputs the kernels accept. The fresh lane covers rejections
as well as accepts.

## Source profile and semantics

[`examples/finance_amm.crust`](examples/finance_amm.crust) states opcodes
3-8 in Crust, with `muldiv` and `ceildiv` as target intrinsics. The target
type-checks it and requires its exact shape, as `sbpf-finance` and
`sbpf-finance-wide` do for theirs. This is a fixed lowering of a fixed
profile, not a general compiler. Compiled with Crust's Python backend
(with exact intrinsics), the profile's functions agree with the reference
on 20,000 random samples per function family.

[`finance_reference.py`](finance_reference.py) is an independent
big-integer transcription of all 14 upstream kernels (Lean-Rattle
`kernels.rt` at d9db0597). It reproduces every row of the 140,000-case
official corpus.

## Scope

- Development measurement on the pinned harness, not a leaderboard
  submission.
- Differential testing, not a formal proof. No exact-ELF refinement proof
  exists for this image.
- Local LiteSVM only: no deployment, keys or network.
- Opcode 10 is the narrowest margin: 50 vs 53 CU, unchanged from the
  six-op port.

## Reproduce

Build the pinned baseline as in
[the baseline runbook](../benchmarks/rootbit-vault-coverage/README.md), and
set `FULL_CSV`, `DECISIONS` and `BASELINE_CSV` to absolute paths.

```sh
out=$(mktemp -d)
mkdir -p "$out/bin/rootbit"
python3 -m crustcli compile native/examples/finance_amm.crust --target sbpf-finance-full --out "$out/bin/rootbit/full.so"
cp "$FULL_CSV" "$out/full.csv"
(cd "$out" && "$DECISIONS" --full rootbit > native.csv)
python3 -m native.finance_full_score score "$BASELINE_CSV" "$out/native.csv" "$out/full.csv" "$out/bin/rootbit/full.so"
python3 -m native.finance_full_score fresh "$out/bin/rootbit/full.so" --seed 20261220 --count 28000
# optional head to head, with the pinned Rootbit reference ELF:
python3 -m native.finance_full_score fresh "$out/bin/rootbit/full.so" --seed 20261220 --count 28000 --rootbit "$ROOTBIT_ELF"
python3 -m native.finance_full_score sweep "$out/bin/rootbit/full.so" --rootbit "$ROOTBIT_ELF" --seeds 20261220 1 777 424242 99991 --count 56000
python3 -m unittest -v tests.test_native_finance_full
```

## Automated reference rebuild

CI can rebuild Rootbit's pinned 2.5 reference from source without redistributing
its ELF. It verifies the resulting ELF hash and replays three fixed seeds on
pull requests. The separate nightly corpus uses four seeds and 448,000 inputs.
Its [baseline receipt](receipts/finance-full-14-op-nightly.json) records 439,040
paired results, with no ties, no losses and no output disagreements. The gate
compares the exact receipt, retains the 3-CU accepted Vault Coverage floor,
and rejects any loss.
The five-seed sweep above remains a separate receipt.

```sh
python3 -m native.finance_regression "$out/bin/rootbit/full.so" --rootbit "$ROOTBIT_ELF"
python3 -m native.finance_regression "$out/bin/rootbit/full.so" --rootbit "$ROOTBIT_ELF" --suite nightly
```
