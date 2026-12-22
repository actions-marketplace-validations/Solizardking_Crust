# Son of Anton × Crust: native accounting canary

**Status: experimental port, offline-only validation pending independent
runtime and kernel replay. This is not a replacement vault.**

Source reference:
[Son of Anton canonical program](https://github.com/Solizardking/son_of_anton_program/tree/673908081512a4f844587b101f645d7e99925d96)
as identified by the [app repository](https://github.com/Solizardking/son-of-anton).
Do not use the app's embedded copy as the reference. The native Rust
execute_trade instruction updates accounting and records a token address;
its exchange CPI is a future integration, not a completed swap.

## What this slice does

Crust source: `native/examples/anton_trade.crust`.

The new `sbpf-anton` target checks the typed IR of one explicit ten-operand
accounting predicate. It emits an sBPF v3 image with zero-account input
serialization, no account data writes, no lamport transfers and no syscalls
or CPI. The argument declaration order determines input loads. Unsupported
source is rejected, not compiled into a different policy.

For example, 100 balance, 30 debit, nonce 0/expected 0, volume/count 0
must lead to balance 70, volume 30, count 1 and nonce 1. A zero amount,
overdraft, wrong nonce, wrong proposed state or unsigned overflow is rejected.

The ABI is ten little-endian u64 operands (80 bytes):

| Index | Operand |
| ---: | --- |
| 0 | balance |
| 1 | amount |
| 2 | nonce |
| 3 | expected_nonce |
| 4 | volume |
| 5 | count |
| 6 | next_balance |
| 7 | next_volume |
| 8 | next_count |
| 9 | next_nonce |

Return code 0 accepts the arithmetic relation; 1 rejects. Invocation must
supply zero accounts. This predicate is deliberately stateless: a valid
tuple can be submitted more than once. It cannot authenticate an agent,
consume a nonce, prove a vault balance, establish a token identity, make a
trade, or authorize any movement of assets. Treat all operands as ordinary
data. A verifier success is not a signed trade receipt.

## Reproduce on a local Crust checkout

Use the existing Python environment with the pinned replay dependency.
From the repository root:

```bash
dir=$(mktemp -d)
python3 -m unittest -v tests.test_native_anton
python3 -m crustcli compile native/examples/anton_trade.crust \
  --target sbpf-anton --out "$dir/anton-trade.so"
python3 -m native.anton_replay "$dir/anton-trade.so"
lean native/AntonTrade.lean
```

The runtime dependency is pinned in native/requirements-replay.txt; use a
compatible supported Python environment, not a silently changed dependency.
The invocation uses ephemeral in-process LiteSVM keys and local fixture
lamports only. The Lean source states the natural-number accounting model,
not a proof of the loader, runtime, compiler or emitted machine code.

Local candidate size is 384 bytes, 33 instructions.
SHA-256: `60d801d42861d411efcea01271786a8a6ec5a2961f443ebe66532edea31e62fb`.
The local modeled tests cover 776 tuples per layout (1552 total) against
Crust interpretation, generated Python and bounded instruction execution.
A separate LiteSVM replay checks 782 cases including malformed payload
lengths and an extra account. That replay and the Lean kernel check must
actually pass before any devnet deployment is considered. No CI success,
compute-unit measurement, kernel result or network execution is asserted.

## Complete port milestones

| Anchor instruction | Required full-port implementation | This branch |
| --- | --- | --- |
| initialize | PDA derivation, allocation, rent, typed state/discriminator | Not implemented |
| add_agent | Trusted signer/owner and membership; bounded registry mutation | Not implemented |
| remove_agent | Trusted signer/owner and membership; bounded registry mutation | Not implemented |
| deposit | Verified System Program CPI, atomic balance and accounting | Not implemented |
| execute_trade | Owner, signer, registry, state/nonce, atomic checked mutation and timestamps | Arithmetic relation only |
| purge | Verified authority and account closure | Not implemented |

The original trade instruction does not execute a DEX swap. DEX settlement,
PQ chain-native signing and authorization, key rotation, and durable replay
protection are separate later work. Detached PQ Shield checks must never
stand in for a Solana signer or account owner check.

## Devnet release gate

1. Replay the candidate in independent LiteSVM and kernel-check the model.
2. Independently review the sBPF instruction table and prove correspondence
   to the source/ABI as a separate milestone. Confirm reproducible artifact
   hashes and report the exact runtime/feature configuration.
3. Only the no-account canary may be considered for a fresh devnet program
   ID, clearly labeled as such. Use an isolated funded devnet-only payer
   and an independently generated devnet program keypair; never reuse the
   original vault program identifier, its authority or mainnet credentials.
4. After a user-authorized deployment, inspect program metadata, dump
   deployed bytes, check the exact image (and document any loader padding),
   and exercise known positive and negative canary cases on devnet.
5. A full vault rewrite requires its own account-state semantics, compiler
   support, independent runtime checks, state-machine and executable proofs,
   and review before custody or an upgrade is even considered.

No deployment, networking, user-key signing or real asset transfers are
included in this branch.
