# Native draft-AMM target (`sbpf-draft-amm`)

A Crust-emitted sBPF v3 program that implements the **0tx draft-proof AMM
replay spec** exactly: a constant-product swap with a 0.3% input fee rounded
down, over a 24-byte pool account and 24-byte instruction data, callable from
an Anchor-style client by discriminator. It exists so Crust can be measured on
0tx's own 100-swap LiteSVM benchmark on a true like-for-like workload, rather
than comparing CU across different swap kernels.

This is a **local fixture**. Building it does not deploy, fund, sign, or
publish anything; any hand-off or deployment is a separate, owner-authorized
step.

## ABI (little-endian, 1:1 with the harness)

| Region | Bytes | Layout |
| --- | --- | --- |
| Pool account (writable, program-owned) | 24 | `[kind: u64, x: u64, y: u64]` |
| Instruction data | 24 | `[tag: u64, arg1: u64, arg2: u64]` |

`tag` is an Anchor sha256-prefix discriminator; dispatch is on the full 64-bit
value. The program makes no syscalls, so there is **no `Program log:` or
`Program data:` output** on any path. Errors are returned as
`InstructionError::Custom(code)` (the program exits with `r0 = code`); success
exits with `r0 = 0` and writes the 24-byte pool back.

| Name | Discriminator (`u64`) |
| --- | --- |
| `init` (`global:init`) | 7219264073434610652 |
| `swap_x_for_y` (`global:swap_x_for_y`) | 17307000065081790255 |
| `swap_y_for_x` (`global:swap_y_for_x`) | 1376161705249209404 |
| Pool header (`account:Pool`) | 13577703138238765809 |

| Custom error | Code | Condition |
| --- | ---: | --- |
| already initialized | 2013 | `init` when `kind != 0` |
| slippage | 6000 | `quote < minimum` |
| zero input | 6001 | `amount == 0`, or `init` with a zero reserve |
| no liquidity | 6002 | `quote == 0`, `quote >= reserve_out`, or `kind` mismatch / unknown tag |

## Swap kernel

```
net   = amount - amount * 3 / 1000          # 0.3% fee, floored
quote = floor(net * reserve_out / (reserve_in + net))   # exact 128-bit
require quote > 0 and quote < reserve_out       else 6002
require quote >= minimum                        else 6000
reserve_in  += amount
reserve_out -= quote
```

`quote` uses the draft-AMM exact 128-bit floor division in
`compiler/sbpf_draft_amm.py`, so there is no precision loss. When exactly
one factor is below `2^32`, the 128-bit product is formed from two 32×64
multiplies before the shared divider. When the first Knuth quotient digit
is zero, the divider skips the high-digit correction and finishes with the
low digit only.

## Files

- `native/examples/draft_amm.crust` — the source the target lowers.
- `compiler/sbpf_draft_amm.py` — source-driven sBPF v3 kernels with a fixed
  Solana ABI adapter. Swap semantics come from the Crust source; the ABI,
  discriminators and error codes stay fixed.
- `native/draft_amm_reference.py` — the pure-Python oracle (swap/init math,
  the seven controls, the xorshift64 amount stream).
- `native/draft_amm_replay.py` — in-process LiteSVM replay and receipt writer.
- `native/receipts/draft-amm-replay.json` — the current local LiteSVM receipt
  for the PR #112 source-driven build (below).
- `tests/test_native_draft_amm.py` — controls, ELF shape, and the LiteSVM run.
- `tests/test_draft_amm_source.py` — source-sensitivity checks, including a
  fee-rate edit that must change both swap directions.
- `native/draft_amm_anchor_client.py` — in-repo unchanged Anchor-client
  encoding (tags from instruction names) against the same ELF. See
  [docs/anchor-idl.md](../docs/anchor-idl.md).
- `native/receipts/draft-amm-anchor-client.json` — receipt for that in-repo
  client harness.
- `native/DraftAmm.lean` — machine-checked swap-model proofs (below).

## Proof

`native/DraftAmm.lean` models the swap over `Nat` (matching the floored u64
arithmetic) and proves, with the repository Lean toolchain, the safety
invariants the native image relies on:

- `fee_le_input` — the 0.3% fee never makes the effective input exceed the input.
- `accepted` — an accepted swap has exactly the expected shape
  (`in' = in + amount`, `out' + out = reserveOut`, `minOut ≤ out`,
  `out = quote …`, `0 < out < reserveOut`).
- `pool_not_drained` — the output reserve stays strictly positive.
- `input_strictly_grows` — a nonzero-input swap strictly increases the input reserve.
- `slippage_rejected` / `zero_input_rejected` — below-minimum and zero-input swaps are rejected.

Each theorem depends only on `propext` / `Quot.sound` — no `sorry`, no
`native_decide`. CI checks it with `lean -DwarningAsError=true native/DraftAmm.lean`.

## Reproduce

```sh
python3 -m crustcli compile native/examples/draft_amm.crust \
    --target sbpf-draft-amm --out draft_amm.so
# equivalent unified entry point:
python3 -m crustcli build native/examples/draft_amm.crust \
    --target sbpf --kernel draft-amm --out draft_amm.so
python3 -m native.draft_amm_replay \
    --receipt native/receipts/draft-amm-replay.json --csv draft-amm-swaps.csv
python3 -m native.draft_amm_anchor_client \
    --receipt native/receipts/draft-amm-anchor-client.json
```

The replay checks all seven control cases and 100 alternating xorshift swaps
against the oracle (exact `Custom` codes and the full 24-byte pool every swap),
and reports compute units. The in-repo Anchor-client harness derives tags
from the original instruction names and never reads a candidate IDL.

## Result (local, solders 0.29.0 LiteSVM)

Current source-driven build, replayed locally against this checkout:

- 7/7 controls pass; 100/100 swaps match the oracle.
- ELF: **4,744 bytes**, sBPF v3.
- SHA-256: `c30498e7d726846a1e931466e968a7621089cec0ffe44e4b5df8890a5612f56c`.
- Compute units per swap: **mean 73.0** (min 72, p95 74, max 74).

The committed receipt `native/receipts/draft-amm-replay.json` records that
local replay. The in-repo Anchor-client harness
(`native/receipts/draft-amm-anchor-client.json`) reports the same 4,744 B
ELF and **mean 73.0 CU** on solders LiteSVM 0.29.0.

The previous [PR #123](https://github.com/Solizardking/Crust/pull/123) image
was 5,936 bytes, SHA-256
`7b335bc3ed31adaa714c5503b46ad2d2f3bc80a98bcc3f5908a809f0262f2f8a`, mean
**78.0 CU**. The earlier [PR #112](https://github.com/Solizardking/Crust/pull/112)
image was 3,160 bytes, SHA-256
`6ce56fe1ad3f5771582eb540aa8e7c1b80e4b84ca9744852a8aa74f60ef66fe2`, mean
**109.5 CU**.

Earlier fixed-emitter receipt, kept for comparison:

- ELF: 2,176 bytes, sBPF v3.
- Compute units per swap: **mean 122.0** (min 119, p95 125, max 125).

This is on 0tx's exact 0.3% constant-product swap and ABI — a like-for-like
workload, measured here in local LiteSVM. The 73.0 CU figure is below the
quoted Rootbit reference of 121 CU on the original 500K comparison. The
**independent 0sumTX Draft Compare harness (LiteSVM 0.13.1) is still
pending**: that check needs the original Anchor `.so` and `cargo-build-sbf`.
The CU model is consensus-level, so a later independent harness run should
land near these figures; until that rerun exists, treat 73.0 CU as a local
LiteSVM measurement only. This is not a chart result, a formal proof of the
emitted bytes, or a deployment. Do not compare this number against Crust's
Rootbit-finance swap op (a different, heavier kernel) or any other workload.

The separate 802-swap comparison against the pinned 0sumTX Rootbit 3.5
CSV is in [benchmarks/draft-amm-802](../benchmarks/draft-amm-802/README.md)
([receipt](receipts/draft-amm-802.json)).
