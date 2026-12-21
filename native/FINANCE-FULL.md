# Native finance: all 14 Rootbit operations in one Crust ELF

`crust compile native/examples/finance_amm.crust --target sbpf-finance-full`
emits one 10,184 B sBPF v3 ELF that runs all 14 operations of
[Rootbit's](https://github.com/SrMessiSOL/rootbit) finance benchmark. Rootbit's
reference build of the same 14 operations is 10,248 B.

## Result

Rootbit's own unmodified Rust harness (`decisions --full rootbit`, Rust
1.100.1, LiteSVM 0.18.1) ran the full official corpus: 140,000 accepted
cases, 10,000 per operation. The harness asserts the full 48-byte output
account on every case. Crust used fewer compute units than Rootbit v2.5.0
(e582f7d8) on **every one of the 140,000 paired cases**: 140,000 wins, 0
ties, 0 losses.

| Operation (opcode) | Crust mean CU | Rootbit mean CU | Lower by | Crust max | Rootbit max |
| --- | ---: | ---: | ---: | ---: | ---: |
| Wallet (1) | 57.14 | 112.27 | 49% | 59 | 122 |
| Claim (2) | 142.32 | 233.63 | 39% | 240 | 271 |
| Swap, input fee (3) | 218.79 | 416.42 | 47% | 253 | 449 |
| Swap, output fee (4) | 214.37 | 418.77 | 49% | 258 | 455 |
| Add Liquidity (5) | 371.55 | 471.80 | 21% | 446 | 515 |
| Remove Liquidity (6) | 206.03 | 251.88 | 18% | 256 | 278 |
| Pump Curve (7) | 397 | 465.69 | 15% | 415 | 478 |
| Fee Schedule (8) | 182.55 | 468.68 | 61% | 746 | 2,367 |
| Vesting (9) | 52.57 | 68.01 | 23% | 57 | 77 |
| Vault Coverage (10) | 50 | 53 | 6% | 50 | 53 |
| Rent Transition (11) | 60.63 | 73.72 | 18% | 66 | 76 |
| Compute Budget (12) | 66.38 | 95.21 | 30% | 71 | 111 |
| Priority Cost (13) | 88 | 120.50 | 27% | 89 | 122 |
| Block Fit (14) | 54.40 | 71.85 | 24% | 56 | 74 |
| **All 140,000** | **154.41** | **237.24** | **34.9%** | 746 | 2,367 |

Receipts: [paired harness score](receipts/finance-full-14-op.json) and the
[fresh lane](receipts/finance-full-14-op-fresh.json). The fresh lane has
28,000 seeded cases across all 14 opcodes plus unknown opcodes, with 13,000+
rejections and boundary values. It found 0 mismatches against the
big-integer reference, and every rejection failed with the account
unchanged.

## Head to head on fresh inputs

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
in the sweep is 1 CU (an Add Liquidity rejection); on the official corpus
it is 3 CU (Vault Coverage).

What made fresh inputs win (an earlier build tied or lost on about 4% of
them, on shapes the corpus never has):

- **Claim and Remove Liquidity with a divisor of 2^42 or more:** a share
  whose product fits u64 is now one multiply and one division, and a lone
  wide share goes through the shared `muldiv`.
- **`muldiv` with a divisor below 2^32** uses two u64 divisions (base-2^32
  schoolbook). A divisor with its top bit set skips normalization.
- **Add Liquidity** drops redundant loads and a zero-divisor test that no
  call site can reach, and moves the empty-reserve case out of line.
- **Priority Cost** jumps straight to its body instead of walking the
  six-op chain's five opcode tests.
- A 47-instruction copy of the division loop that nothing called was
  removed, which paid for all of the above in bytes.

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
  - Shares over one divisor with `a <= d` (Claim and Remove Liquidity)
    share one function. It uses three u64 divisions when `d < 2^42`;
    otherwise `a` is shifted along with `d` during normalization, so the
    product is already the normalized dividend.
  - Everything else uses an exact 128-bit `muldiv` (normalized two-digit
    Knuth D). The ceiling is recovered from low words:
    `a*b - q*d < d`, so it is nonzero exactly when
    `lo64(a*b) != lo64(q*d)`.
- **Add Liquidity** does not divide again on the side that sets
  `delta = min(shares)`. With `share*res = dep*liq - rem`, its cost is
  exactly `dep - floor(rem/liq)`.
- **The decay loop exits early** once the factor or the accumulator
  reaches zero (both exact).
- **sBPF v3 internal calls** (`call` with src = 1, pc-relative) share the
  `muldiv`, ceiling, shares and scale-multiply code across operations. Each
  call gets its own frame, and the caller's r6-r9 survive. This is what
  keeps all 14 operations under Rootbit's size.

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
python3 -m unittest -v test_native_finance_full
```

## Automated reference rebuild

CI can rebuild Rootbit's pinned 2.5 reference from source without redistributing
its ELF. It verifies the resulting ELF hash and replays three fixed seeds on
pull requests. The separate nightly corpus uses four seeds and 448,000 inputs.
Its [baseline receipt](receipts/finance-full-14-op-nightly.json) records 439,040
paired results, with one Add Liquidity rejection costing Crust 1 CU more
(seed 257), no ties, no other losses, and no output disagreements. The gate
compares the exact receipt, retains the 3-CU accepted Vault Coverage floor,
and rejects any additional loss; the known loss is not counted as a win.
The five-seed sweep above remains a separate receipt.

```sh
python3 -m native.finance_regression "$out/bin/rootbit/full.so" --rootbit "$ROOTBIT_ELF"
python3 -m native.finance_regression "$out/bin/rootbit/full.so" --rootbit "$ROOTBIT_ELF" --suite nightly
```
