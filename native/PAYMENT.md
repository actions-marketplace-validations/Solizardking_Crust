# Crust Token payment vault

**Local fixture only. Do not deploy or fund either program.** The new
`sbpf-payment` profile uses the unchanged 880-byte CTC1 transfer program.
The [original rollback fixture](CTC1-VAULT.md) remains independently
replayable. Its forced-failure field is absent from the new instruction.

## Reproduce

From the repository root with Python 3.12, Node 24 and a fresh virtual environment:

```sh
python -m pip install --only-binary=:all: -r native/requirements-replay.txt
python sdk/ctc1/generate.py --check
out=$(mktemp -d)
python -m crustcli compile native/examples/vault.crust --target sbpf-payment --out "$out/vault.so"
python -m native.payment_preflight "$out/vault.so" --cluster local > "$out/payment.json"
cmp native/receipts/payment.json "$out/payment.json"
python -m studio
```

Open http://127.0.0.1:8040 and choose **Run vault fixture**. Select
`child-overdraft` to inspect the inner failure and `payout` to see the
successful transfer. The download includes the entire run. All quantities
in balance snapshots use decimal strings. Every run starts a fresh VM.
No endpoint accepts keys, programs, addresses or instruction data.

## What executes

The source literal sets the PDA namespace. The compiler supplies the fixed
policy and ABI. State is preloaded in LiteSVM. The vault owns 128 bytes
with controller at 0, recipient at 32, remaining allowance at 64, nonce at
72, mint at 80, epoch at 112 and version 1 at 120. Keys occupy 32 bytes
and integers are little-endian u64. The source is the canonical PDA of
the seed literal and state address under the vault program.

The generated TypeScript payoutInstruction emits three writable nonsigners
(source, recipient, state), a readonly controller signer with zero data,
and the fixed readonly executable token program. Use a separate fee payer.
Only the inner source signs via invoke_signed. The exact 24-byte amount,
nonce and epoch instruction goes to CTC1. The vault stages allowance and
nonce before invoking CTC1. Rejections compare complete state, source and
recipient accounts including metadata. Fee payer charges are excluded.

The [19-case receipt](receipts/payment.json) records a 2,424-byte caller
and 2,827 CU for the successful local payout, including CPI. Three child
rejections exercise rollback. The separate #63 fixture exercises outer
failure after a successful child. These are runtime observations.

Run `lean -DwarningAsError=true native/PaymentPolicy.lean` separately.
The [model](PaymentPolicy.lean) treats authorization and CPI success as
Boolean inputs and states conditional conservation, nonincreasing allowance
and failure identity. It assumes atomic failure. It does not verify the
PDA syscall, account parsing, ELF, runtime or deployment.

## Release decision

The preflight accepts only local replay, checks a fresh receipt against
the repository and compares the provided ELF digest. It cannot prevent
an external CLI from submitting arbitrary bytes. Keep network releases
blocked until reviewed evidence covers these items.

1. Implement authenticated, single-use initialization and funding of real
   CTC1 cells and vault state, including canonical address checks, rent,
   lifecycle and recovery. Remove synthetic accounts and fixture IDs.
2. Bind production IDs, allowed mint, controller rotation, spend limits,
   emergency pause and upgrade authority to a reviewed deployment manifest.
   Review both programs and their upgrade policies together.
3. Reproduce binaries independently, review the policy and check executable
   refinement separately. Rehearse initialization, payouts, rejection,
   rollback and recovery on a test cluster. Compare deployed program bytes
   to the reviewed builds and record finalized transaction receipts.
4. Require explicit mainnet approval for that manifest and a separate
   governed signing step. Monitor balances, authority changes and failures.

EdgeNet compatibility and PQ authorization need separate tests and review.
CTC1 is a custom token format. This fixture makes no SPL compatibility claim.

## Rootbit reproduction invitation

Rootbit maintainers are invited to run `python sdk/ctc1/replay.py` first
and compare the [shared transfer receipt](receipts/ctc1-quickstart.json).
Start at 100 and 50 with nonce 0 and epoch 1. Transfer 30, then replay
the stale nonce. Share accounts, checks, binary hashes and runtime version.
Compare vault CU only after matching the account permissions, policy,
both nonces, nested call and exact rollback results. Keep the separate
[14-operation finance port](FINANCE-PORT.md) on its own scoreboard.
