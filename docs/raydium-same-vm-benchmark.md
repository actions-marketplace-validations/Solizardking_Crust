# Raydium exact-in quote: same-VM LiteSVM CU comparison

This page compares Crust's native exact-in quote program ([`raydium_exact_in.crust`](../native/examples/raydium_exact_in.crust))
against Raydium's own `CurveCalculator::swap_base_input` ([`raydium-cp-swap` at `3d69122`](https://github.com/raydium-io/raydium-cp-swap/tree/3d69122790e97cd6aff24e8ba95940793773f58c))
compiled to sBPF v3 and executed inside the exact same LiteSVM instance on the exact same 44,636-case corpus
from [`docs/raydium-quote.md`](./raydium-quote.md).

```sh
python3 -m pip install solders==0.29.0
python3 -m native.raydium_same_vm_bench --out-dir /tmp/raydium-same-vm
```

Committed receipt: [`native/receipts/raydium-cp-swap-same-vm.json`](../native/receipts/raydium-cp-swap-same-vm.json).

[Independent replay report](../conformance/raydium-234-replay.md) for PR #234, including the input digest, build versions and measurement scope.

## Fair-comparison methodology

Every program in this benchmark:

- Targets **sBPF v3** and runs in the same **LiteSVM (`solders 0.29.0`)** instance.
- Uses the exact same minimal raw-entrypoint ABI: one writable, program-owned 48-byte output account and an
  80-byte instruction payload. There is **no Anchor, no `solana-program`, no heap allocator, and no token-account
  deserialization** on either side.
- Runs the full **44,136 in-domain swaps** (31,752 accepted: 22,755 everyday + 8,997 wide; 12,384 refused) plus
  **500 out-of-domain cases** (44,636 total) and is verified for **0 output or refusal mismatches** against
  Raydium's host crate (`sdk/raydium-cpmm-reference`).

Because `CurveCalculator::swap_base_input` also computes `protocol_fee`, `fund_fee`, `split_creator_fee`, and
post-swap vault balances whereas `raydium_exact_in.crust` computes only `output_amount`, we measure **three**
minimal `#![no_std]` Rust sBPF v3 builds from [`sdk/raydium-cpmm-sbf-bench`](../sdk/raydium-cpmm-sbf-bench):

1. **`raydium_cp_swap_verbatim_release`**: verbatim `CurveCalculator::swap_base_input` + `Fees` +
   `ConstantProductCurve::swap_base_input_without_fees` from `3d69122`, built with Raydium's own `Cargo.toml`
   release profile (`opt-level=3`, `overflow-checks=true`, `lto=fat`, `codegen-units=1`).
2. **`raydium_cp_swap_verbatim_opt_z`**: the same verbatim code with the lowest-CU Rust flags found in our
   sweep (`opt-level=z`, `overflow-checks=false`, `lto=fat`, `codegen-units=1`).
3. **`rust_quote_only`**: a stripped Rust `u128` quote computing only `output_amount` (no protocol/fund/creator
   split or vault accounting), built with `opt-level=3`, `overflow-checks=false`, `lto=fat`, so the comparison
   matches Crust's exact quote-only scope.

Toolchain: `cargo-build-sbf 4.0.0`, `platform-tools v1.53`, `rustc 1.89.0`, `--arch v3`.

## Results (44,636 cases, 0 mismatches)

| Program (all sBPF v3) | ELF bytes | Everyday mean / p95 / max CU (n=22,755) | Wide mean / p95 / max CU (n=8,997) | All accepted mean / median / p95 / max CU (n=31,752) |
| --- | ---: | ---: | ---: | ---: |
| **Crust (`raydium_exact_in.so`)** | **2,576** | **167.33 / 179 / 231** | **279.01 / 348 / 374** | **198.97 / 179 / 331 / 374** |
| `rust_quote_only` (quote-only Rust `u128`) | 8,256 | 570.92 / 704 / 733 | 808.40 / 1,157 / 1,224 | 638.21 / 704 / 979 / 1,224 |
| `raydium_cp_swap_verbatim_opt_z` (`opt-level=z`) | 9,328 | 929.76 / 974 / 1,003 | 1,163.41 / 1,427 / 1,525 | 995.97 / 974 / 1,338 / 1,525 |
| `raydium_cp_swap_verbatim_release` (Raydium profile) | 10,824 | 1,299.19 / 1,302 / 1,331 | 1,553.00 / 1,813 / 1,994 | 1,371.11 / 1,302 / 1,699 / 1,994 |

### Head-to-head summary

| Baseline | Accepted wins / ties / losses | Everyday CU reduction | Wide CU reduction | All accepted CU reduction | ELF size ratio |
| --- | ---: | ---: | ---: | ---: | ---: |
| vs `raydium_cp_swap_verbatim_release` | 31,752 / 0 / 0 | **-87.12%** (7.76x lower) | **-82.03%** (5.57x lower) | **-85.49%** (6.89x lower) | 4.20x smaller |
| vs `raydium_cp_swap_verbatim_opt_z` | 31,752 / 0 / 0 | **-82.00%** (5.56x lower) | **-76.02%** (4.17x lower) | **-80.02%** (5.01x lower) | 3.62x smaller |
| vs `rust_quote_only` | 31,752 / 0 / 0 | **-70.69%** (3.41x lower) | **-65.49%** (2.90x lower) | **-68.82%** (3.21x lower) | 3.20x smaller |

Across all 44,136 in-domain swaps (accepted and refused), Crust uses strictly fewer CU on every case. The only
300 cases where Rust exits earlier are out-of-domain rejections (mean 31.4–33.4 CU vs Crust's 48.35 CU), where
Rust checks `x == 0 || y == 0` before rate arithmetic.

## Why the gap exists

- **Inline `u64` fast path:** Crust's `muldiv` and `ceildiv` lowerings multiply and divide inline with native
  64-bit sBPF instructions when the product fits in `u64` (all everyday swaps), branching to a compact Knuth-D
  128-bit helper only for wide products.
- **`u128` division overhead in Rust sBPF:** Idiomatic Rust `u128` division lowers to `compiler-rt`'s
  `__udivti3` call even when the runtime numerator fits in `u64`, which dominates both CU and ELF size.

## Scope and caveats

- **Not a whole-instruction comparison:** This isolates the pricing kernel only. In Raydium's full deployed
  Anchor program, account deserialization, pool-state checks, and SPL/Token-2022 CPI transfers add significant
  fixed overhead on top of the curve math.
- **Not a comparison against hand-tuned Rust assembly:** A custom Rust implementation with manual `u64` fast
  paths and a hand-written 128-bit division routine could narrow the gap with Crust, though without Crust's
  automated Z3 binary proof (`verify/wide_expr.py`).
- **Not an audit or endorsement:** Nothing here is a security audit or claims review or endorsement by Raydium.
