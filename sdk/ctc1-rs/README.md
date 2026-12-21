# CTC1 Rust client

Typed Rust client and fixture runner for the classical CTC1 transfer.
The wire ABI is the same as [`../ctc1/abi.json`](../ctc1/abi.json).

```rust
use ctc1_client::{inspect_balances, transfer_instruction, Transfer};

let ix = transfer_instruction(program_id, source, destination, &Transfer {
    amount: 30,
    nonce: 0,
    epoch: 1,
})?;
```

- `client/` — encoding, account metas, cell inspection, error decoding
- `fixtures/` — LiteSVM runner, optional Agave localnet replay

From the repository root, the supported entry point is:

```sh
python3 -m crustcli ctc1-preview --out-dir /tmp/ctc1-preview
```

See [the Solana developer quickstart](../../docs/ctc1-rust-quickstart.md).
This crate does not sign with a user wallet, talk to a public RPC, mint,
burn, or deploy.
