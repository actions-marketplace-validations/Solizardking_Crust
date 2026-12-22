# Native CTC1 token lifecycle

One sBPF v3 ELF creates and operates a capped CTC1 asset. This is a
custom token, not an SPL Token or Token-2022 mint. System Program
transactions allocate the accounts; the token program initializes its
own zero-filled data. Every mint is identified by its account address.
The mint and balance-cell keypairs are their respective authorities.
This slice does not add metadata, a registry, mint authority rotation,
PDA cell provisioning, or a deployed payout vault.

## Wire format

All amounts, caps, epochs, and nonces are little-endian u64. Mint and
balance accounts are 96 bytes, nonexecutable and owned by the lifecycle
program. Allocate rent-exempt space with System Program create-account,
and initialize atomically in the same transaction. The program never
accepts a nonzero existing record as blank.

| Operation | Ordered accounts | Data |
| --- | --- | --- |
| Init mint | New mint, writable signer | cap, nonzero |
| Init cell | New cell, writable signer; initialized mint, readonly | empty |
| Mint | Mint, writable signer; destination, writable | amount, mint nonce, 1 |
| Transfer | Source cell, writable signer; destination, writable | amount, source nonce, epoch (1 here) |
| Burn | Source cell, writable signer; mint, writable | amount, source nonce, 2 |

The first two instructions write no supply or balance. Mint increases
supply and balance together under the cap. Transfer preserves mint
supply; burn decreases supply and balance together. This compiler
validates the Crust transfer and supply source profiles and embeds their
existing instruction bodies in a new dispatcher. The 880-byte standalone
transfer artifact is unchanged, but its certificate does not extend to the
combined binary.

## Reproduce before devnet

From the repository root with the pinned dependencies in
`native/requirements-replay.txt` installed:

```sh
work="$(mktemp -d)"
python -m native.token_lifecycle --out "$work/ctc1-lifecycle.so"
python -O -m native.token_lifecycle > "$work/replay.json"
cmp native/receipts/ctc1-lifecycle-litesvm.json "$work/replay.json"
lean -DwarningAsError=true native/TokenLifecycle.lean
```

15 cases are replayed in LiteSVM with actual account allocation and
initialization instructions and no injected token account state. The
accepted sequence mints 75, transfers 30, burns 10, and ends with supply
65 and balances 45/20. Failed instructions preserve the tracked accounts;
the zero-cap create+init rejection also rolls back account creation.
Lean separately checks an abstract two-cell supply invariant across
initialization, mint, transfer, and burn. It does not prove emitted
bytecode, authorization, or SVM serialization and execution.

**Do not fund the deterministic replay keys or confuse them with the
devnet signers.** The replay command has no network path.

## Randomized walk and general supply model

[`lifecycle_walk.py`](lifecycle_walk.py) drives the same ELF through a seeded
random walk on top of the fixed replay. It creates every account with
System Program `CreateAccount`, sets up two mints and six cells, and then
runs these:

- **Init rejections:**
  - re-initializing a mint or a cell
  - using a cell as a mint
  - a zero cap
  - a wrong instruction length or a short account
  - an account owned by a foreign program
  - a cell for an uninitialized mint
  - instruction data on InitCell
- **Late init without a signature:** an account is created in one
  transaction, and a later InitMint or InitCell that lacks its key's
  signature is rejected. An uninitialized account cannot be claimed by
  anyone else.
- **Random walk:** 600 mint, transfer and burn steps.

After every transaction it compares each full 96-byte mint and cell with an
independent model and checks on chain that each mint's supply equals the
sum of its cells' balances.

[Receipt](receipts/ctc1-lifecycle-walk.json): 539 transactions, 165 accepted,
374 rejected, 0 mismatches, 0 invariant failures. Measured here: transfer
118 CU; mint and burn 117 CU; InitMint 73 CU alone; InitCell 259 CU together
with its `CreateAccount`. `tests/test_ctc1_lifecycle_walk.py` also checks that the
two embedded bodies equal the text of the 880-byte transfer ELF (`3dcd429c…`)
and the 1,064-byte mint/burn ELF (`8e776bfc…`), byte for byte.

[`LifecycleSupply.lean`](LifecycleSupply.lean) generalizes the two-cell model
to any number of mints and cells and to whole runs (`step_preserves`,
`run_preserves`). Any accepted init, mint, burn or transfer keeps three
properties:

- each mint's supply equals the sum of its cells' balances;
- every cell names an initialized mint;
- supply stays within the cap.

It is kernel-checked with only the `propext` and `Quot.sound` axioms. Like
the two-cell model, it leaves out signatures, ownership, nonces, epochs, the
byte layout and the sBPF code; it is not a proof about the emitted ELF.

```sh
python -m native.lifecycle_walk --steps 600 > "$work/walk.json"
cmp native/receipts/ctc1-lifecycle-walk.json "$work/walk.json"
lean -DwarningAsError=true native/LifecycleSupply.lean
```

## Devnet gate

1. Merge/review the candidate and pass native CI on Linux and macOS.
   Independently run the exact ELF under a stock local validator; record
   runtime version, SHA-256, and the successful and rejected transaction
   results. Review the combined dispatch and initialization paths.
2. Create fresh, disposable devnet keys locally: deployer, program,
   mint, Alice, and Bob. Keep private material out of the repo and chat.
   Use a devnet-only payer and explicitly select
   `https://api.devnet.solana.com` for each CLI/RPC call. This is not a
   request to upgrade the old arithmetic canary.
3. Rehearse from empty state using the table above. Use test denomination
   and a cap of 100; allocate and initialize atomically; mint 75, transfer
   30, reject stale replay, burn 10. No user deposits or custody.
4. Require finalized account readback: mint identity, program owner, cap
   100, supply 65, mint nonce 1, and balances 45/20 with nonce 1 each.
   Keep transaction signatures, program ID, mint address, slot, and
   upgrade authority. Dump the executable and compare its local bytes,
   accounting explicitly for any loader padding. Do not call a local
   assertion or a program-deploy signature an initialized-token receipt.

No stock-validator or public devnet execution is claimed by this PR.

### Stock local validator replay

With Agave test-validator 4.3.2 from the
[official release](https://github.com/anza-xyz/agave/releases/tag/v4.3.2),
run the following from the repo root in the replay environment:

```sh
work="$(mktemp -d)"
python -m native.agave_lifecycle --validator "$(command -v solana-test-validator)" \
  --log-dir "$work/logs" > "$work/receipt.json"
```

The runner starts a fresh loopback-only ledger, requires the pinned lifecycle
ELF and verifies its ProgramData bytes, then submits the same 15 cases using
local-only signers and finalized reads. It closes the validator on exit. The
GitHub workflow checks the official Apple Silicon archive digest and uploads
the receipt or diagnostics. This workflow is not a public-network deploy
and does not run a bytecode proof.
