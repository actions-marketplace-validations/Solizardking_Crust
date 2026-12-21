# CTC1 Rust developer preview

This path is for a Solana developer who has not used Crust. One command
builds the 880-byte CTC1 transfer program, runs a typed Rust client against
that binary in LiteSVM, and writes a JSON receipt. It needs no wallet, no
RPC, and no rewrite of an existing Anchor or native client.

A passing receipt is runtime evidence for the fixtures that ran. It is not
a Lean bytecode proof, an audit, or a deployment.

## Prerequisites

- Python 3.10+
- Rust 1.97.1 (`rustup toolchain install 1.97.1`)
- Git checkout of this repository
- Network access on the first run so Cargo can fetch LiteSVM

Optional:

- `solana-test-validator` for the Agave localnet replay
- Lean 4.36.0 only if you later run the separate exact-ELF certificate

## The single command

From the repository root:

```sh
python3 -m crustcli ctc1-preview --out-dir /tmp/ctc1-preview
```

The same entry point is `./crust ctc1-preview --out-dir /tmp/ctc1-preview`.
The command exits non-zero if the build, client tests, or any fixture fails.

It will:

1. Compile `stdlib/token.crust` to the CTC1 sBPF `.so`.
2. Run the typed Rust client unit tests.
3. Run the LiteSVM transfer fixtures (success and rejection).
4. Write `/tmp/ctc1-preview/receipt.json`.

## What the Rust client does

[`sdk/ctc1-rs/client`](../sdk/ctc1-rs/client) is a small crate you can drop
into an existing Rust/Solana project. It matches the
[TypeScript CTC1 ABI](../sdk/ctc1/abi.json):

- `encode_transfer` / `decode_transfer` — 24-byte little-endian
  `amount`, `nonce`, `epoch`
- `transfer_instruction` — program id, source signer+writable,
  destination writable
- `decode_cell` / `inspect_balances` — 96-byte classical `CTC1` cells
- `decode_instruction_error` — maps on-chain `Custom(1)` to
  `ProgramError::Rejected`
- `classify_transfer` — names the rejection reason (stale nonce,
  insufficient balance, unauthorized accounts, malformed instruction)

The program itself returns one custom error for every reject. The client
keeps that on-chain code and adds a typed reason from the ABI and accounts.

```rust
use ctc1_client::{transfer_instruction, Transfer};

let ix = transfer_instruction(program_id, source, destination, &Transfer {
    amount: 30,
    nonce: 0,
    epoch: 1,
})?;
```

## How to read the receipt

Open `/tmp/ctc1-preview/receipt.json`.

| Field | Meaning |
| --- | --- |
| `source_revision` | Git SHA and whether the tree was dirty |
| `binary.path` / `size_bytes` / `sha256` | The CTC1 ELF that the fixtures loaded |
| `runtime_tests` | LiteSVM runner, overall pass/fail, and every case |
| `runtime_coverage` | What the fixtures actually checked |
| `lean_proof` | Separate Lean status for that exact binary |

On a success case, `accepted` is true and the source nonce advances.
On a rejection case, `decoded_error` is `Rejected`, `reject_reason` names
the cause, and `balances_unchanged` must be true.

Read `lean_proof` on its own:

- `binary_matches_certificate_hash` only says the ELF SHA-256 equals the
  pinned certificate image.
- `kernel_checked` is true only if `native/check_ctc1_certificate.sh` ran
  and the Lean kernel accepted it.
- If Lean is missing, `status` is `unverified`. If Lean is present but the
  checker was not run, `status` is `not_run`.

Do not treat `runtime_tests.passed` as a bytecode proof.

## Optional Agave localnet replay

LiteSVM is the deterministic CI path. When Agave is installed:

```sh
python3 -m crustcli ctc1-preview --out-dir /tmp/ctc1-preview-agave --agave
```

That starts a loopback `solana-test-validator`, loads the same ELF, and
replays the same fixtures with ephemeral test keys. It still uses no user
wallet and no public RPC. If the validator is missing, the command fails
instead of silently skipping.

## What this preview does not do

CTC1 transfer cannot create token cells, mint, or burn. Nothing here is
deployed. SPL token accounts are a different layout. The Lean certificate
remains a separate command:

```sh
bash native/check_ctc1_certificate.sh stdlib/token.crust /tmp/ctc1-preview/ctc1-transfer.so /tmp/ctc1-lean
```
