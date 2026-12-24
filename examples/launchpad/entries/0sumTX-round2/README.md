# 0sumTX — "Beat this curve, round 2" Entry (Speed + Proved)

Hand-crafted sBPF v3 entry implementing `buy`, `sell`, and `claim_fees` from [`../../launchpad.crust`](../../launchpad.crust) with a machine-checked Z3 proof directly on the compiled ELF bytes.

- **Zero external build dependencies**: `build.py` uses only the Python 3 standard library and deterministically emits a 7,240-byte sBPF v3 ELF (`e_flags = 3`).
- **Machine-checked Z3 proof (`prove.py`, `proof.json`)**: proves over **all possible serialized Solana inputs** (using Crust's own `verify.exact` symbolic sBPF interpreter and `verify.program.Meaning`) that the compiled `.so` bytes terminate without fault, return the exact same code (`0`, `1`, `2`, `3`, `4`, or `6005`–`6019`), and produce the exact same account mutations as `launchpad.crust` on `buy`, `sell`, and `claim_fees` (returning `ERR_NO_MATCH = 3` on all other inputs), and that all 24 `ensure` and `always` rules on those three instructions hold.

License: Apache-2.0 (same license as Crust; the fallback 128-by-64 Knuth D divider and 11/13-CU short-division core in `build.py` are adapted from Crust's Apache-2.0 `compiler/sbpf_draft_amm.py` and `compiler/program_fast.py`).

## 20,000-Trade Results (`my-result.json`)

Measured with `python3 -m native.launchpad_replay --cases 20000` (default seed `20261223`, `disagreements: 0`, `bad_calls_refused: 52/52`, `filled_the_curve: 427`, `buy: 7121 accepted / 2948 refused`, `sell: 3948 accepted / 5983 refused`):

| Program | Buy (median / worst) | Sell (median / worst) | Claim fees | Proved sum | ELF bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Mainnet Anchor | 1,457 / 2,600 | 1,425 / 1,511 | 262 | — | 43,384 |
| Crust, round 1 (proved) | 230 / 454 | 317 / 336 | 129 | 676 | 34,048 |
| @0sumTX, round 1 | 166 / 390 | 246 / 271 | 92 | — | 9,096 |
| **Crust, round 2 (target, proved)** | **142 / 206** | **156 / 156** | **88** | **386** | **37,504** |
| **@0sumTX, round 2 (this entry, proved)** | **120 / 153** | **142 / 142** | **79** | **341** | **7,240** |

Beats Crust round 2 on every column (and both worst cases) on both boards:
- **Buy**: `120` vs `142` CU median (**-22 CU / -15.5%**); `153` vs `206` CU worst (**-53 CU / -25.7%**). Even on wide buys (`net >= 2^14`), every non-graduating buy takes `130` CU (**-12 CU** vs Crust).
- **Sell**: `142` vs `156` CU median & worst (**-14 CU / -9.0%**).
- **Claim fees**: `79` vs `88` CU (**-9 CU / -10.2%**).
- **Proved sum (`buy + sell + claim`)**: `341` vs `386` CU (**-45 CU / -11.7%**).
- **ELF size**: `7,240` B vs `37,504` B (**5.18× smaller** than Crust round 2, **20.4% smaller** than round 1).

## Reproducible Build, Replay & Proof

### Tool Versions

- Build: Python `3.11.11` stdlib only (verified byte-identical on Python `3.9.6` and `3.11.11`)
- Replay & proof dependencies (pinned in [`requirements.lock`](requirements.lock)):
  - `z3-solver==5.5.0`
  - `solders==0.29.0` (`LiteSVM`)

### Build & Verify SHA-256

From the repository root:

```sh
python3 examples/launchpad/entries/0sumTX-round2/build.py \
  --out examples/launchpad/entries/0sumTX-round2/launchpad_sbpf.so
shasum -a 256 examples/launchpad/entries/0sumTX-round2/launchpad_sbpf.so
```

Expected binary:
- **ELF size**: `7,240` bytes
- **SHA-256**: `014f162b9ba38573db71e74510cf3373788702dc5f9ba1ec2d838bcb075b0b2a`

### Run the 20,000-Trade Replay

```sh
python3 -m pip install -r examples/launchpad/entries/0sumTX-round2/requirements.lock
python3 -m native.launchpad_replay \
  --cases 20000 \
  --rust examples/launchpad/entries/0sumTX-round2/launchpad_sbpf.so \
  --out examples/launchpad/entries/0sumTX-round2/my-result.json
```

### Run the Z3 Machine-Checked Proof

```sh
python3 examples/launchpad/entries/0sumTX-round2/prove.py \
  --elf examples/launchpad/entries/0sumTX-round2/launchpad_sbpf.so \
  --out examples/launchpad/entries/0sumTX-round2/proof.json
```

Summary from [`proof.json`](proof.json) (`status: PROVED`, `200.6s`, `z3 5.5.0`):
- **Bytecode equivalence**: `856` symbolic paths, `27,182` Z3 queries — proves exact return-code and post-state equality with `launchpad.crust` (`buy`, `sell`, `claim_fees`, plus `ERR_NO_MATCH` for all other inputs) across all serialized inputs.
- **Bytecode lemmas proved directly on the ELF**:
  - `normalized division` (98 paths, 4,925 queries), `128/64 division` (35 paths, 1,258 queries), `128-bit product` (1 path, 53 queries)
  - `short division 1` (1 path, 31 queries), `short division 2` (1 path, 47 queries), `short division 3` (1 path, 31 queries)
  - `acc0 flags` (8 paths, 98 queries), `acc1 flags` (8 paths, 98 queries), `claim acc2 flags` (23 paths, 264 queries), `trade dispatch` (37 paths, 269 queries)
- **Specification rules**: `24/24` `ensure` and `always` rules for `buy`, `sell`, and `claim_fees` proved.

## Why It's Faster (Without Dropping Any Check)

Every optimization below is 100% general (no special cases for any seed, key, or specific amount) and proved sound by Z3 over all inputs:

1. **Speculative full-word header flag checks (`-3 CU` claim, `-2 CU` buy, `-4 CU` sell)**: Normal writable accounts have the 64-bit flags word `0x0001_00ff` (`dup=0xff, signer=0, writable=1, exec=0, pad=0`), and normal traders in both `sell` and transfer-preceded `buy` transactions have `0x0001_01ff` (`dup=0xff, signer=1, writable=1, exec=0, pad=0`). Comparing the 64-bit word directly saves `and64i` on every account and merges `sell`'s writable check into dispatch; any non-default combination (`signer=1` on curve, non-writable buyer, `exec=1`, non-zero padding, or errors) branches to cold byte-level fallbacks preserving exact `ERR_NO_MATCH` vs `ERR_ACCOUNT` precedence.
2. **Single-pass reserve arithmetic (`-5 CU` claim, `-2 CU` sell)**: Uses the exact unsigned identity `L >= A && L - A >= RESERVE <=> L >= RESERVE && L - RESERVE >= A` so `L - A` is already the final `curve.lamports` with no `-RESERVE` / `+RESERVE` round-trip.
3. **Zero-`mov64` `claim_fees` (`79 CU`)**: Speculatively updates `fee_wallet.lamports` and `protocol.lamports` before summing `creator_due + protocol_due` in place (Solana reverts writes on error), uses `jle` to merge the sum-overflow and zero-total checks into 1 instruction, and uses cold error-precedence stubs for overflow edge cases.
4. **Algebraic simplification in `sell` (`142 CU`)**: Computes `new_coins = coins + amount` once and checks `new_coins <= TOTAL_SUPPLY` (falling back to `sell.slow` if wrapped or above `TOTAL_SUPPLY`), simultaneously settling `amount <= TOTAL_SUPPLY - coins` (`6015`), proving `denom = new_coins + VT < 2^50` with zero extra overflow checks, and avoiding recomputation of `coins + amount`.
5. **Merged bounds, in-place `owed`, register-allocated graduation, and 64-bit product fast path in `buy` (`120` median / `130` wide / `153` worst)**:
   - Checks `coins < 2^50 - VT` once (proving both `coins + VT` non-overflow and `< 2^50`).
   - Uses `old_sol + paid == new_sol + fee` and `curve.lamports < owed + RESERVE` (with a cold disambiguator if `owed + RESERVE` wraps) to compute `new_sol` once, avoid reloading `paid` or `protocol_fees`, and skip `mov64` on non-graduating buys by checking `new_sol >= target` early.
   - Takes the general 64-bit `mul64 + div64` fast path when `net < 2^14` (since `b < 2^50` implies `net * b < 2^64` exactly), and runs the 11-CU short-division core for `net >= 2^14` (`130 CU`).
   - Keeps `r0` untouched across all hot paths (saving `mov64i r0, 0` before `exit`) and runs `can_graduate` entirely in registers (`23 CU`, cutting worst-case `buy` from `206` to `153` CU).
