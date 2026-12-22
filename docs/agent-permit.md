# Agent permissions: who may act, and until when

A Metaplex agent can have a delegate: a wallet that acts for it. This demo asks one question on chain. May this
delegate act for this agent right now? A read-only Crust program answers it from Metaplex's own delegate record, plus a
small note that says when the grant ends.

```sh
python3 -m pip install solders==0.29.0 z3-solver==5.5.0
python3 -m native.agent_permit --out-dir /tmp/agent-permit
```

You also need `git`, `cargo` and `lean`. The first run builds Metaplex's crates, which takes a few minutes. After that
it takes about 15 seconds. If `solana-test-validator` is on your PATH, the cases also run on a local Agave validator.
There is no wallet, RPC, custody or real agent.

## Why add an expiry

Metaplex's `ExecutionDelegateRecordV1` has no expiry field, and
[Metaplex documents](https://www.metaplex.com/docs/smart-contracts/mpl-agent/tools) that selling an agent does not end
its delegations: the new owner has to revoke them. The check adds both limits.

| Case | Metaplex Core's delegate rule | Crust check |
| --- | --- | --- |
| Granted by the owner, not expired | approves | **allows** |
| Grant expired | approves | refuses, 6006 |
| Delegate revoked | does not approve | refuses, 6000 |
| Agent sold after the grant | approves | refuses, 6005 |
| A stranger uses someone else's grant | does not approve | refuses, 6002 |
| Grant is for a different agent | does not approve | refuses, 6001 |

The other six cases cover a delegate that was never granted, a missing signature, a forged record and three wrong
notes. Core checks signatures before it reaches its delegate rule, so a missing signature is refused there too.

## What is Metaplex's and what is ours

- **Metaplex's:** the 104-byte delegate record, the agent account, and the rule that a live record must name this agent
  and this delegate.
- **Ours:** the 112-byte note (tag, agent, delegate, owner, expiry), and the rules that a grant ends at its expiry or
  when the agent changes owner. Nothing in Metaplex reads or writes the note, and this demo does not include an
  instruction to write it.

## What is checked

| Claim | How |
| --- | --- |
| A request is allowed exactly when all seven checks pass | Proved in Lean |
| The program matches the Crust rules for every input, and changes no account | Proved by Z3 on all 21 paths |
| The delegate part agrees with Metaplex Core's own function | Tested on 4,000 random records |
| The records are ones Metaplex writes | Its register, grant and revoke code runs on this machine |
| 12 cases, with exact error codes | LiteSVM and local Agave 4.3.2 |
| One grant over time: used, expired, extended, revoked | LiteSVM, by moving the clock |

The Metaplex code is pinned to [mpl-agent `a46fba6`](https://github.com/metaplex-foundation/mpl-agent/tree/a46fba6a13f079c0bc5d4abd983fe12a95905bd6)
and [mpl-core `c85a8f2`](https://github.com/metaplex-foundation/mpl-core/tree/c85a8f2749db92dba69111b79916df1cf523fded).
It is compiled for this machine, not for Solana. The harness supplies the rent sysvar and the System Program calls the
registry makes.

An allowed request costs 405 CU. A revoked one costs 35.

In a one-time test, 410 single-instruction edits were made to the program. The checker refused 399. The other 11 gave the
right answer on 276 cases, so they appear to be harmless edits.

## Limits

- **This does not stop a delegate on its own.** Metaplex Core never calls this check. A delegate who leaves it out can
  still act until the record is revoked. To enforce an expiry today, the owner must revoke the record.
- Metaplex's deployed programs and Core's full `execute` instruction were not run.
- Compressed agents are not covered.
- This is not a security audit, and Metaplex has not reviewed or endorsed it.
