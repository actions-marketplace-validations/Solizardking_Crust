# Solana protocols in Crust

Four small ports of real Solana operations. Each takes one operation, writes its rules in Crust, and replays them on
your machine beside the protocol's own code. Each run leaves a receipt that says what was proved, what was only
tested, and what was left out.

| Port | Question | Compared with | Command |
| --- | --- | --- | --- |
| [Percolator](#percolator-withdrawals) | Does a vault withdrawal pay the right amount, or change nothing? | The compiled Percolator programs | `replay_lifecycle.py`, in another repository |
| [Raydium](#raydium-swap-quote) | How much does this swap pay, and is it at least the minimum? | Raydium's source code | `python3 -m native.raydium_quote` |
| [Token-2022](#token-2022-payout) | Are three people paid exactly, or nobody? | The Token-2022 program | `python3 -m native.token2022_payout` |
| [Metaplex](#metaplex-agent-permissions) | May this delegate act for this agent now? | Metaplex's source code | `python3 -m native.agent_permit` |

There is no wallet, public RPC or real money in any of them, and nothing was deployed. None of the four teams has
reviewed or endorsed this work, and none of it is a security audit.

For a separate [token and launchpad metadata exercise](../examples/lib05-metadata/README.md),
replay two same-symbol tokens with different mint labels and distinguish
an unknown decimal scale from zero. It uses fictional data throughout.

> [!IMPORTANT]
> These are open source under [Apache 2.0](../LICENSING.md). They are unaudited, so do not use them with real funds. The percolator-rattle repository has its own license.

## Run them

You need Python 3.10 or newer, `git`, `cargo` and Lean 4.36.0. From the repository root:

```sh
python3 -m pip install solders==0.29.0 z3-solver==5.5.0
python3 -m native.raydium_quote    --out-dir /tmp/raydium
python3 -m native.token2022_payout --out-dir /tmp/payout
python3 -m native.agent_permit     --out-dir /tmp/permit
```

The first run of each builds Rust code, which takes a few minutes. After that, Raydium takes a minute or two
and the others a few seconds. If `solana-test-validator` is on your PATH, the Token-2022 and Metaplex cases also run on a local Agave validator.
Percolator has its own steps, [below](#percolator-withdrawals).

## What is proved, and what is tested

"Proved" covers every input to the thing named. "Tested" covers only the inputs that ran.

| Port | Rules, in Lean | Compiled Crust program, by Z3 | Against the protocol's code |
| --- | --- | --- | --- |
| Percolator | Not proved | None: Crust supplies the rules only | Tested, 5,037 instructions |
| Raydium | Proved equal to a hand-written Lean copy of Raydium's math | Proved, 293 paths, except the 128-bit division | Tested, 44,136 swaps |
| Token-2022 | Proved: only the right split is accepted, and every unit is accounted for | Proved, 86 paths, except the 128-bit division | Tested, 20 payout cases on two runtimes |
| Metaplex | Proved: a request is allowed exactly when all seven checks pass | Proved, all 21 paths | Tested, 4,000 random records and 12 cases |

The 128-bit division is one shared routine. It was tested on 21,872 cases, not proved. The Z3 proofs also assume the
sBPF rules written in [`verify/`](../verify/) and Solana's program loader.

## Percolator withdrawals

A withdrawal is requested, waits, and is then paid or cancelled. The replay runs each step through the Crust rules and
through the two compiled Percolator programs, then compares every account byte.

- When a step succeeds, every account matches. When it fails, no account changes.
- Error codes match except in two cases, both on a cut-short account. Both sides still refuse.
- As a check on the replay itself, 11 rules were broken on purpose. It caught all 11.

**Limits:** vaults with an open position are not covered. The reference programs are built from
[percolator-lean](https://github.com/Solizardking/percolator-lean/tree/94ea245b6ca28b074512984b4f02ab97d70f58c2),
which belongs to the same owner as Crust, not from a deployed program.

It lives in [percolator-rattle](https://github.com/Solizardking/percolator-rattle/tree/crust/crust), on the `crust`
branch. The first build takes about an hour. The replay accepts only a clean Crust checkout at commit `2345bcd`, so make
a separate one. From the percolator-rattle folder:

```sh
git clone https://github.com/Solizardking/Crust /tmp/crust-pin
git -C /tmp/crust-pin checkout 2345bcda58620082a3b9cd96cdd43a7cbfd4ac36
crust/build_percolator_elfs.sh /tmp/percolator
python3 crust/replay_lifecycle.py --crust-home /tmp/crust-pin --elf-dir /tmp/percolator/build
```

[Details](https://github.com/Solizardking/percolator-rattle/blob/crust/crust/README.md) ·
[Receipt](https://github.com/Solizardking/percolator-rattle/blob/crust/crust/lifecycle-replay-receipt.json)

## Raydium swap quote

A 2,576-byte program prices an exact-in swap and refuses it if the output is below the minimum. It gave the same answer
as Raydium's own pricing function on all 44,136 swaps. The test harness repeats Raydium's zero-output and minimum-output
checks, because they are private to its instruction. For everyday amounts it uses 167 CU on average.

**Limits:** it prices a swap and moves no tokens. No pool was forked. Exact-out swaps and Token-2022 transfer fees are not
covered. Raydium's deployed program was not run, so the CU figure is not a comparison.

[Details](raydium-quote.md) · [Rules](../native/examples/raydium_exact_in.crust) ·
[Receipt](../native/receipts/raydium-exact-in.json)

## Token-2022 payout

One transaction pays three recipients in a token that charges a transfer fee. A 2,136-byte Crust program checks the
split, then Token-2022 makes the transfers. If any step fails, Solana undoes all of it.

- Six payouts are accepted and 14 are refused. After every refusal, all six watched accounts are unchanged.
- In five of those refusals, earlier transfers had already gone through before the failure.

**Limits:** nothing on chain ties the check to the transfers. The app compares them before the payer signs. Paying twice
pays twice.

[Details](token-2022-payout.md) · [Rules](../native/examples/payout_check.crust) ·
[Receipt](../native/receipts/token-2022-payout.json)

## Metaplex agent permissions

A 2,440-byte read-only program checks whether a delegate may act for an agent. It reads Metaplex's delegate record, plus
a small note that sets an end time.

| Case | Metaplex Core's delegate rule | Crust check |
| --- | --- | --- |
| Granted, not expired | approves | allows |
| Grant expired | approves | refuses |
| Delegate revoked | does not approve | refuses |
| Agent sold after the grant | approves | refuses |

**Limits:** this does not stop a delegate on its own, because Metaplex Core never calls the check. The note is this
demo's own format, not Metaplex's.

[Details](agent-permit.md) · [Rules](../chains/demos/agent_permit.crust) ·
[Receipt](../native/receipts/agent-permit.json)

## Reading a receipt

All four receipts use the `crust/protocol-replay/v1` format. Start with these fields:

- `reference`: the exact commit of the protocol's code, where one was built.
- `binary`: the size and SHA-256 of each program that ran.
- `runtimes`: where it ran, and every named case.
- `not_covered` and `not_claimed`: what the result does not tell you.

Found a mistake, or a case that should be here? Open an [issue](https://github.com/Solizardking/Crust/issues).
