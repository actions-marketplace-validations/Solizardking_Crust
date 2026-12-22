# x402 A2A settlement specification

This page documents the model-level x402 agent-to-agent settlement
package in this repository. It is a Crust spec, a Lean 4 model, an
Anchor/Codama ABI, and generated clients. It is not a deployed program,
a facilitator, or evidence that a live payment settled.

The admission predicates follow the hardened escrow shape
(`create_escrow`, `release_escrow`, `refund_escrow`, `record_payment`)
and the exact-scheme payment checks used by the x402.wtf facilitator:
paid amount equals the required amount, bound to the exact mint and
`payTo`, with a single-use nonce.

## What is checked

| Invariant | Model rule |
| --- | --- |
| Conservation | `recipient_amount + fee_amount == escrow_amount`. Fee arithmetic is checked; overflow fails closed. |
| Authorization | Only `escrow.sender` or `escrow.arbiter` can release. `recipient_token_account.owner` must equal `escrow.recipient`. |
| Replay | Each `payment_nonce` / `signature_hash` settles at most once. Released or refunded escrows cannot transition again. |
| Timeout refund | Refunds are admitted only when `now >= expires_at`, and only to `escrow.sender`. |
| Exact binding | `record_payment` requires `paid == required`, matching `mint`, and matching `pay_to`. |

`chains/demos/x402_settlement.crust` states those rules as helper
predicates and Lean obligations. `native/X402Settlement.lean` is the
standalone state-machine model. Both are **model-level**. Helper
functions in the `.crust` spec are translated over Lean `Nat`; Crust
checked-`u64` traps are a documented gap of that translation
(see [crust-toolchain.md](crust-toolchain.md)). The standalone Lean
file models the `u64` bound explicitly.

## Reproduce

From the repository root, with Python 3.10+ and Lean 4.36.0:

```sh
python3 -m crustcli check chains/demos/x402_settlement.crust
python3 -m crustcli prove chains/demos/x402_settlement.crust --out /tmp/x402_settlement.receipt.json
python3 -m crustcli verify /tmp/x402_settlement.receipt.json
python3 -m crustcli verify chains/demos/receipts/x402_settlement.receipt.json
lean -DwarningAsError=true native/X402Settlement.lean
```

The committed receipt is
[`chains/demos/receipts/x402_settlement.receipt.json`](../chains/demos/receipts/x402_settlement.receipt.json).
`crust verify` recompiles the embedded source and re-runs the kernel.

## ABI and clients

The fixture IDL uses the system-program address as a placeholder. It is
not a deployment.

```sh
python3 -m crustcli idl-import fixtures/anchor/x402_settlement.idl.json --check
python3 -m crustcli idl-export sdk/x402-settlement/abi.json --format anchor --out /tmp/x402_settlement.idl.json
python3 -m crustcli idl-export sdk/x402-settlement/abi.json --format codama --out /tmp/x402_settlement.codama.json
python3 -m crustcli client-gen sdk/x402-settlement/abi.json --out-dir /tmp/x402-clients
```

Committed artifacts live under [`sdk/x402-settlement/`](../sdk/x402-settlement/):

| Path | Contents |
| --- | --- |
| `abi.json` | `crust/anchor-abi/v1` manifest |
| `x402_settlement.idl.json` | Anchor 0.30+ IDL |
| `x402_settlement.codama.json` | Codama `rootNode` |
| `clients/rust/` | Typed Rust client |
| `clients/cpi/` | `#![no_std]` CPI helper |
| `clients/ts/` | TypeScript encoder |

Instruction arguments are fixed scalars so `client-gen` can pack them:
`u16` / `u64` / `pubkey`. `signature_hash` is a 32-byte `pubkey` field.

These clients pack instruction bytes and account metas. They do not
sign, open RPC, or submit transactions.

## Limits

- Only `release_escrow` has an sBPF program. It has its own spec, binary proof
  and replay: see [x402-release.md](x402-release.md). The other four instructions
  have no program.
- The Lean theorems do not prove signature verification, token-program
  CPI, clock sysvars, or facilitator HTTP behavior.
- Account owners, mints, and nonces in a real application must come from
  trusted chain evidence, not from client-supplied flags.
