# MB-02: compiled `settle_position` against an independent ledger

**Result type: compiled-program test.** This is not a model proof, not a native
test, and not an audit. No discrepancy was found for the exact artifact listed
below. This slot was activated for @Sa7cez in
[issue #419](https://github.com/Solizardking/Crust/issues/419#issuecomment-8051695913).

The test loads one externally built Lever SBF ELF into LiteSVM, creates only
synthetic accounts, calls the compiled `settle_position` instruction, and
compares every token balance and state counter with a separately written
Rust ledger calculation. It covers a win, a capped win, a loss with no payout,
break-even, the escrow path, and a repeat settlement after each of the five.

## Pinned revisions and artifact

| Item | Value |
| --- | --- |
| Lever source | [`Solizardking/leveraged-prediction`](https://github.com/Solizardking/leveraged-prediction/tree/18d3d8dfddd5ce41c7e147033d9b953b9cdd6132) at `18d3d8dfddd5ce41c7e147033d9b953b9cdd6132` |
| Lever `Cargo.lock` SHA-256 | `a311598b9216c8667348204441a968cda7f9004b1555525c8afe9d340eeda0fe` |
| Program | `leveraged_prediction` (`LnZGGLELewDTyeGU2QiyrB7sZ3VJ4P9QpMQW85NAqhz`) |
| Crust base | `5ef9d6f9d9cd0db4c66f9e980de133cc48fca2b1` (`upstream/main` when the branch `mb-02-settle-position-litesvm` was created) |
| Test crate `Cargo.lock` SHA-256 | `4a2a1786177bcec3a9d9113fae87ec924562e2e2e4d64cfcf93fed6526ff52ab` |
| Compiled `.so` | `leveraged_prediction.so`, 715,920 bytes |
| Compiled `.so` SHA-256 | `21d4368d2d3681c87f83d00b506da2067c2a36f156806cec623b38dc0be2ac5c` |
| Tested runtime | LiteSVM 0.18.4 (built-in SPL Token program), signature verification disabled |

The hash is for the one local build made in this run. Byte-for-byte
reproducibility across machines and toolchains was not checked. The earlier
Crust report at Lever commit `5b8b184` recorded a different ELF hash
(`c25ee3…`); that is a different source revision, so the two are not compared
here.

## Build and test commands

The Lever checkout was pinned at the revision above. `cargo-build-sbf` was
installed from crates.io; no Docker image and no local Solana validator were
used.

```sh
# 1. Build the pinned Lever program to SBF (from the Lever checkout root).
git checkout 18d3d8dfddd5ce41c7e147033d9b953b9cdd6132
cargo install cargo-build-sbf --version '=4.2.0' --locked
mkdir -p /tmp/opencode/lever-build
NO_DNA=1 cargo build-sbf \
  --manifest-path programs/leveraged-prediction/Cargo.toml \
  --sbf-out-dir /tmp/opencode/lever-build \
  --arch v0 --tools-version v1.57 -- --locked
sha256sum /tmp/opencode/lever-build/leveraged_prediction.so
# 21d4368d2d3681c87f83d00b506da2067c2a36f156806cec623b38dc0be2ac5c
# 715920 bytes
```

Build environment: Linux x86_64. Installing `cargo-build-sbf` used host
`rustc 1.100.1 (20ddd0171 2026-11-25)` and
`cargo 1.100.1 (3acc79c0c 2026-11-05)`. The builder reports
`cargo-build-sbf 4.2.0` (its default `--version` banner prints
`platform-tools v1.56`); the build command above passed `--tools-version v1.57`
and `--arch v0`, and the tools were fetched into
`~/.cache/solana/v1.57/platform-tools` (Clang banner at build time:
`clang version 22.1.2-rust-dev`). The builder also wrote a synthetic
`leveraged_prediction-keypair.json` into the output directory; it was not used
and is not committed. The build output and keypair are outside the checkout.

```sh
# 2. Run the compiled-program tests (from this directory in Crust).
cd evidence/mb-02-settle-position-litesvm
LEVER_ELF=/tmp/opencode/lever-build/leveraged_prediction.so cargo test --locked

# 3. Recreate the JSON evidence in this folder (optional).
LEVER_ELF=/tmp/opencode/lever-build/leveraged_prediction.so \
  cargo run --locked --quiet -- --elf /tmp/opencode/lever-build/leveraged_prediction.so \
  > results.json
```

The test crate pins `rust-toolchain.toml` to Rust 1.97.1
(`rustc 1.97.1 (8bab26f4f 2026-07-14)`, `cargo 1.97.1 (c980f4866 2026-06-30)`).
Dependencies are pinned by its `Cargo.lock`: `litesvm = "=0.18.4"`,
`solana-address 2.8.0`, `solana-account 4.7.0`, `solana-transaction 4.3.0`,
`solana-message 4.6.0`, `solana-instruction 3.5.1`, `solana-clock 3.2.1`,
`solana-keypair 3.1.2`, `solana-signer 3.0.1`, `base64 0.22.1`,
`sha2 0.10.9`, and `serde`/`serde_json`.

Observed result: **13 passed, 0 failed** (five compiled-program scenario
tests, one suite-report test, one scenario-list test and six reference-ledger
tests). `results.json` records the same five cases
with `"passed": true` and this ELF hash.

## What the compiled-program test checks

`src/harness.rs` creates a fresh LiteSVM for every scenario. The ELF is loaded
with `add_program(PROGRAM_ID, elf)`. Accounts are encoded by hand from the
pinned state layouts, using only fixed synthetic addresses and values:

- `ProtocolConfig`, `Market` and `UserPositions` PDAs owned by the program,
  with canonical bumps and one open `CompactPosition`.
- An SPL mint (6 decimals), the market's pool ATA, the fee-authority ATA, the
  user-positions payout escrow ATA, and a user-wallet ATA. The escrow scenario
  passes an initialized token account for a different mint as
  `user_token_account`, so the program must take its fallback escrow branch.
- A synthetic Pyth `PriceUpdateV2` account owned by the pinned
  `PriCems5tHihc6UDXDjzjeawomAwBduWMGAi8ZUjppd` oracle program id, with
  `VerificationLevel::Full`, the market's feed id, exponent 8, valid confidence,
  a non-zero posted slot and `publish_time == expires_at`. The sysvar clock is
  set to `expires_at` (1,000,000), inside `[expires_at, refund_at)` and not
  stale.
- The canonical MagicBlock crank signer PDA and the zero-data fee-authority
  PDA. LiteSVM is created with `.with_sigverify(false)` so the crank PDA can be
  marked as a signer without a private key.

The instruction uses the Anchor `global:settle_position` discriminator plus
the nonce and task salt, with exactly the 13 account metas and writability
flags declared by `SettlePosition`. Signature verification being off is what
lets the synthetic test act like the scheduler; it is an assumption, not a
test of the scheduler.

After the first call, the harness asserts:

| Checked item | Exact assertion |
| --- | --- |
| Token balances | Pool, fee, escrow and user/escrow destination amounts equal the independent ledger; all 165 data bytes of every SPL token account are compared against the expected amount-only change; token conservation holds |
| Market state | `open_collateral`, `active_positions`, open positions vector length, `next_position_nonce`, `total_shares`, `risk_epoch_equity`, `market_id`, `mode`; all 116 market account bytes match the expected encoding |
| Position state | Position vector length is zero and no position remains; the expected account bytes (length cleared, trailing bytes preserved) are checked byte-for-byte |
| Untouched accounts | Config, mint, oracle, fee authority, user, crank signer, wrong-mint user token and untouched wallet/escrow bytes are unchanged |
| Lamports and owners | Every account in the settlement's account list keeps its lamports, owner and executable flag |
| Event | Exactly one `PositionClosed` event is decoded from the transaction's `Program data:` log; its market id, position id, outcome (`Won`/`Lost`/`Breakeven`), payout, LP fee and platform fee equal the independent calculation |
| Repeat after each scenario | Sending the identical `settle_position` instruction again succeeds, logs `position already processed or unknown; no-op`, emits no `PositionClosed` event, and produces an exact snapshot equality (lamports, owner, executable, all data bytes) with the post-settlement state |

### Scenario results

All five cases ran against `.so` SHA-256
`21d4368d2d3681c87f83d00b506da2067c2a36f156806cec623b38dc0be2ac5c`.
`entry / exit` are raw oracle price integers (exponent 8).

| Scenario | Direction | Collateral | Entry / exit | Destination | Outcome | Gross profit | User payout | Protocol fee | LP fee | Pool before → after |
| --- | --- | ---: | ---: | --- | --- | ---: | ---: | ---: | ---: | ---: |
| `win` | Up | 1,000,000 | 100,000 / 100,100 | user wallet | Won | 1,000,000 | 1,900,000 | 20,000 | 80,000 | 100,000,000,000 → 99,998,080,000 |
| `capped_win` | Up | 1,000,000 | 100,000 / 101,000 | user wallet | Won | 5,000,000 | 5,500,000 | 100,000 | 400,000 | 100,000,000,000 → 99,994,400,000 |
| `loss_no_payout` | Up | 1,000,000 | 100,000 / 99,900 | user wallet | Lost | 0 (loss 1,000,000) | 0 | 0 | 0 | 100,000,000,000 → 100,000,000,000 |
| `breakeven` | Up | 1,000,000 | 100,000 / 100,000 | user wallet | Breakeven | 0 | 1,000,000 | 0 | 0 | 100,000,000,000 → 99,999,000,000 |
| `escrow_path` | Down | 2,000,000 | 100,000,000 / 99,999,001 | payout escrow | Won | 19,980 | 2,017,982 | 399 | 1,599 | 100,000,000,000 → 99,997,981,619 |

In all five scenarios `open_collateral` goes from `collateral` to `0`,
`active_positions` goes from `1` to `0`, the positions vector length goes from
`1` to `0`, `next_position_nonce` stays `8`, and `total_shares`,
`risk_epoch_equity`, `market_id` and `mode` are unchanged. In `escrow_path` the
escrow ATA increases by `2,017,982`, the fee account increases by `399`, and
the passed wrong-mint user token account and the untouched user-wallet ATA stay
at `0`.

Compute units observed in this run: 32,408 for `win`, 32,497 for
`escrow_path`, and 26,487 for a repeat no-op in those cases. Compute is local
LiteSVM accounting, not a fee or deployment measurement.

## Independent reference calculation

`src/reference.rs` is written from the settlement specification, not copied
from the program's `math.rs`. It uses unsigned magnitude arithmetic plus the
direction flag and literal basis-point denominators:

- `M = floor(C * 1000 * abs(exit - entry) / entry)`
- Favorable (`Up` with `exit >= entry`; `Down` with `exit <= entry`):
  `G = min(M, 5*C)`, `F = floor(G * 1000 / 10000)`,
  `Q = floor(F * 2000 / 10000)`, `LP = F - Q`, `P = C + G - F`, `L = 0`.
- Unfavorable: `G = F = Q = LP = 0`, `L = min(M, C)`, `P = C - L`.

The reference then applies the token movements and state counters to a
`LedgerState`, checks the accounting identity
`P + Q + LP + L = C + G`, checks total token conservation across pool, fees,
escrow and user accounts, and models the repeat call as a no-op. The reference
module also has literal hand-checked unit tests for all five scenarios and for
the rounding in `escrow_path` (`19,980` gross, `1,998` fee floor, `399`
protocol floor, `1,599` LP fee). The compiled-program tests compare the full
`LedgerState` (not only selected fields) and the event values from the program
against this calculation.

## Scope limits and assumptions

**Out of scope; assumed, not tested:**

- **Oracle:** The synthetic `PriceUpdateV2` account is planted directly. This
  tests the program's deserialization and eligibility checks for the chosen
  sample, not Wormhole guardian verification or the Pyth receiver program,
  feed authenticity, real price quality, or attacker-controlled feeds. Invalid
  oracle branches (wrong owner, wrong feed, wrong exponent, stale, unposted,
  partial verification, confidence failure, sample outside the settlement
  interval) were not exercised here.
- **Token custody:** Token accounts and mint exist only as synthetic account
  data. SPL Token 3.5.0 built into LiteSVM performs the transfers. This does not
  test a real token's custody, Token-2022, account closure/rent/authority
  abuse, real validators' CPI atomicity, or `claim_fallback_payout` (the escrow
  claim instruction was not called; the escrow path only checks that settlement
  routes the payout to the escrow ATA when the user destination is unusable).
- **Delegated runtime:** No MagicBlock ephemeral rollup, delegation,
  undelegation, state commit/frequency, account ownership change, or real
  `ScheduleTask`/MagicBlock program CPI ran. State was placed in LiteSVM
  directly.
- **Scheduler:** LiteSVM signature verification is disabled, so the canonical
  crank signer PDA is marked as a signer without holding a key. This tests the
  Anchor signer-address constraint on a synthetic instruction, not crank
  program execution, task ids, scheduler liveness/timing, signer custody,
  missed runs, refunds, or `rescue_position`.
- **Not checked at all:** `open_position`, `rescue_position`,
  `claim_fallback_payout`, initialization/delegation instructions, LP
  deposits/withdrawals/share pricing, multi-position `swap_remove` ordering
  (only one open position is present), refund-window settlement, early or
  wrong-salt no-op branches, arithmetic overflow limits, mainnet/devnet
  deployment identity, build reproducibility across machines, and anything
  involving real wallets, keys, funds, RPC or live markets.

The tests are local and offline with synthetic accounts only; installing the
SBF builder and Cargo dependencies fetched tooling from public package
sources, and no wallet/RPC/deployment was used. No security finding was found;
if one had been found it would have been reported privately per `SECURITY.md`
instead of posted publicly.

## AI assistance disclosure

AI assistance: an `opencode` agent using model `deepseek-v4-pro` wrote the test
crate, the independent reference ledger, the commands and this README, and ran
the local commands. Every hash, balance, counter and test result in this folder
comes from the commands actually run and is recorded in `results.json`.

## Files

| File | Purpose |
| --- | --- |
| `README.md` | This report and reproduction instructions |
| `Cargo.toml`, `Cargo.lock`, `rust-toolchain.toml` | Pinned Rust test crate and dependencies |
| `src/reference.rs` | Independent settlement formula and ledger calculation |
| `src/harness.rs` | Synthetic accounts, LiteSVM execution, assertions and event decoding |
| `src/lib.rs` | Public runner and compiled-program tests selected by `LEVER_ELF` |
| `src/main.rs` | `--elf PATH` JSON report CLI |
| `results.json` | Output captured from the run with the ELF hash above |
