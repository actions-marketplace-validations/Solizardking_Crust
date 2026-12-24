# 0sumTX — "Beat this curve" Entry

Zero-dependency, pure `#![no_std]` Rust (no inline assembly, no framework crate) implementing `buy`, `sell`, and `claim_fees` from [`../../launchpad.crust`](../../launchpad.crust) with every account, balance, reserve, and checked-arithmetic guard preserved.

License: MIT OR Apache-2.0 (at your option).

## 20,000-Trade Results (`my-result.json`)

Measured with `python3 -m native.launchpad_replay --cases 20000` (default seed `20261223`, `disagreements: 0`, `filled_the_curve: 427`, `buy: 7121 accepted / 2948 refused`, `sell: 3948 accepted / 5983 refused`):

| Program | Buy (median / worst) | Sell (median / worst) | Claim fees | ELF bytes |
| --- | --- | --- | --- | --- |
| Mainnet Anchor | 1,457 / 2,600 | 1,425 / 1,511 | 262 | 43,384 |
| Crust's tuned Rust | 404 / 700 | 497 / 509 | 264 | 10,984 |
| **Crust** | **230 / 454** | **317 / 336** | **129** | **34,048** |
| **0sumTX (this entry)** | **166 / 390** | **246 / 271** | **92** | **9,096** |

Wins all three columns (and both worst cases):
- **Buy**: `-64 CU` (`-27.8%` vs Crust; `2.43x` faster than Crust's tuned Rust)
- **Sell**: `-71 CU` (`-22.4%` vs Crust; `2.02x` faster than Crust's tuned Rust)
- **Claim fees**: `-37 CU` (`-28.7%` vs Crust; `2.87x` faster than Crust's tuned Rust)

## Reproducible Build

### Tool Versions

- `cargo-build-sbf`: `4.5.0`
- Solana platform-tools: `v1.57`
- Platform-tools `rustc`: `1.95.0-dev (ae660768a 2026-08-17)`
- Replay runtime: `LiteSVM (solders 0.29.0)`

### Build & Verify Commands

```sh
cd examples/launchpad/entries/0sumTX
cargo-build-sbf --arch v3 --tools-version v1.57 -- --locked
shasum -a 256 target/deploy/launchpad_fast.so
```

Expected binary:
- **ELF size**: `9,096` bytes
- **SHA-256**: `ea548e2791b2d73bd36fc7cd429a782f4a0188db80741c1432015c6ec7ae4254`

Run the official 20,000-trade replay from the repo root:

```sh
python3 -m native.launchpad_replay \
  --cases 20000 \
  --rust examples/launchpad/entries/0sumTX/target/deploy/launchpad_fast.so \
  --out examples/launchpad/entries/0sumTX/my-result.json
```

## Rule #2 Check Audit

Every check performed by `compiler/program_sbpf.py` on `launchpad.crust` is explicitly enforced in `src/lib.rs`:

- **Account count**: `n_accounts == 3` (`ERR_NO_MATCH = 3`).
- **No duplicate accounts**: every account's `dup` byte checked `== 0xff` before reading past its header (`ERR_NO_MATCH = 3`).
- **Account sizes**: `Curve == 296`, `Position == 80`, `buyer` / `seller` / `fee_wallet` / `protocol == 0` (`ERR_NO_MATCH = 3`), checked strictly before advancing to later account offsets.
- **Writable & signer**: `Curve` writable; `Position` / `fee_wallet` / `protocol` writable; `buyer` signer; `seller` signer + writable (`ERR_ACCOUNT = 1`).
- **Owners**: `Curve` and `Position` owned by `program_id`; `seller` owned by System Program `[0; 32]` (`ERR_ACCOUNT = 1`).
- **Type tags**: `Curve` tag (`0xb633_47b4_42f9_b4bf`) and `Position` tag (`0xd0f7_407a_e48f_bcaa`) (`ERR_ACCOUNT = 1`).
- **Instruction framing**: exact `ix_len` (`24` for `buy`/`sell`, `8` for `claim_fees`) and exact 8-byte Anchor discriminator (`ERR_NO_MATCH = 3`).
- **Business guards**: `stage == 0` (`6000`), `position.curve == curve.key` (`6001`), `position.owner == trader.key` (`6002`), `0 < out < curve.coins && out >= minimum` (`6003`), `curve.available >= owed` (`6004`), `can_graduate` (`6005`), `gross <= curve.sol` (`6006`), `amount <= TOTAL_SUPPLY - curve.coins` (`6007`), `pays > 0 && pays >= minimum` (`6008`), `fee_wallet == curve.fee_wallet` (`6009`), `protocol == curve.protocol` (`6010`), `creator_due + protocol_due > 0` (`6011`).
- **Balances, rent reserve & overflow**: explicit `RESERVE = (128 + 296) * 6960` checks (`6004` on `buy`, `ERR_FUNDS = 4` on `sell` and `claim_fees`); checked `u64` add/sub on every arithmetic operation that is not mathematically bounded by a prior check (`ERR_ARITHMETIC = 2`); exact 128-by-64 `muldiv` with Knuth Algorithm D (base `2^32`, Theorem B at-most-2 correction, `c == 0` and quotient `>= 2^64` rejected with `ERR_ARITHMETIC = 2`).

## Why It's Fast (Without Dropping Any Check)

1. **Direct sBPF input layout**: All 3 accounts, instruction data, and `program_id` sit at compile-time constant offsets `< 32768`, eliminating `AccountInfo` slice deserialization and bounds/aliasing loops while validating every `dup` byte and length before touching subsequent offsets.
2. **Inline pure-`u64` 128-bit product + Knuth Algorithm D**: `black_box` on `a0 * b0 >> 32` prevents LLVM from lowering `mul_hi` into a software `__multi3` call; a shared 256-byte `CLZ8` table normalizes the divisor in ~8 CU instead of LLVM's 37-CU SWAR `ctlz`; `n32 < d1` skips the high-digit divide when `q1 == 0`; cold `cap_trial_q` keeps the `q_hat == 2^32` cap off the hot path.
3. **Zero-spill register allocation**: Re-reading account fields post-`muldiv`, updating account fields in place (Solana reverts writes on error), cold `fail(code)` error sinks (keeping error-code `mov`s off the hot path), and an out-of-line `#[cold] #[inline(never)] check_graduate` keep `buy`, `sell`, and `claim_fees` completely free of hot-path stack spills.
