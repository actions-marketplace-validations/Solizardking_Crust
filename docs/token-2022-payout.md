# Checked Token-2022 payout splitter

Pay three recipients from one token account, in one transaction. Crust does the math, Rust makes the Token-2022
calls, and either everyone is paid exactly or nothing moves.

```sh
python3 -m pip install z3-solver==5.5.0
python3 -m native.token2022_payout --out-dir /tmp/payout
```

You also need `cargo` and `lean`. The first build takes a few minutes. If `solana-test-validator` is on your PATH,
the same payouts also run on a local Agave validator. No wallet or public RPC is used.

## How a payout works

1. The Rust app reads the mint. It accepts one setup: a Token-2022 mint whose only extension is a transfer fee.
2. It computes the shares and fees with `math.rs`, which is generated from
   [`payout_rules.crust`](../native/examples/payout_rules.crust).
3. It builds one transaction: the Crust check program, then three `TransferCheckedWithFee` instructions.
4. The check program recomputes every share and refuses any other split. Token-2022 recomputes every fee.
5. If any instruction fails, Solana undoes all of them.

Rates are in hundredths of a percent and must add up to 100%. The first two shares round down and the last
recipient gets the rest, which is less than two units more than its exact share.

## What is checked

| Claim | How |
| --- | --- |
| The check accepts exactly the right split, and refuses every other | Proved in Lean, `check_accepts_iff` |
| Received amounts plus withheld fees equal the total | Proved in Lean, `payout_accounts_for_every_unit` |
| The compiled check equals its Crust source for every input | Proved by Z3 on all 86 paths, except the 128-bit division |
| The Rust math equals the Crust source | Tested on 50,002 calls |
| The fee rule equals Token-2022's own fee code | Tested on 256 amounts |
| Real payouts and refusals | 20 cases on LiteSVM 0.18.4 and on local Agave 4.3.2 |

Six payouts are accepted, from one unit to the whole u64 range. Each one also collects the withheld fees afterwards,
so every unit ends in a named account.

Fourteen are refused. In five of them earlier transfers in the same transaction had already gone through: for
example, the payer is one unit short, or the third recipient is frozen. After every refusal the mint, the check
account and all four token accounts are identical, byte for byte.

A successful payout costs 8,249 to 9,236 CU across the two runtimes, almost all of it in the three Token-2022 transfers.

## Limits

- **The check does not see the transfers.** It checks the amounts in its own instruction. The app's `audit` compares
  them with the transfers before signing. Nothing on chain ties the two together, so a payer using different software
  could send a correct check beside different transfers from its own account.
- **Paying twice pays twice.** Nothing here remembers an earlier payout.
- **A very small share can be all fee.** The fee rounds up, so a recipient sent one unit receives nothing.
- **The payer signs.** There is no program that holds the funds.
- Mints with any other extension are refused, including hooks, permanent delegates and pauses.
- This is not a security audit.
