# Client generation from `abi.json`

`crust client-gen` reads a `crust/anchor-abi/v1` manifest, an Anchor
IDL, or a Rootbit `rootbit-abi-1` file and writes typed clients.
Anchor inputs pack discriminators and Borsh arguments. Rootbit inputs
pack the declared `inputs` at their offsets with no leading
discriminator.

```sh
python3 -m crustcli idl-import fixtures/anchor/draft_amm.idl.json --json > /tmp/draft_amm.abi.json
python3 -m crustcli client-gen /tmp/draft_amm.abi.json --out-dir /tmp/amm-clients
cargo test --manifest-path /tmp/amm-clients/rust/Cargo.toml
cargo check --manifest-path /tmp/amm-clients/cpi/Cargo.toml
node --experimental-strip-types /tmp/amm-clients/ts/client.test.ts
```

| Path | Contents |
| --- | --- |
| `rust/` | Std client: instruction bytes, account metas, `cargo test` |
| `cpi/` | `#![no_std]` CPI helpers for Rust / Anchor programs |
| `ts/` | TypeScript encoder; `u64` values are `bigint`, `pubkey` values are 32-byte `Uint8Array` |

The CPI crate only packs bytes and metas. It does not sign, open RPC,
or deploy. Variable-length arguments are rejected rather than guessed.
In TypeScript, an account inside a nested group is named by its path, so
`vault` in `pool` is `poolVault`.
Existing files are kept unless `--force` is set.

The Schedule B fixture uses the same path after
`python3 -m crustcli idl-import fixtures/anchor/schedule_b.idl.json --json`.

The Rootbit finance fixture is already `rootbit-abi-1`:

```sh
python3 -m crustcli client-gen fixtures/rootbit/decisions.abi.json --out-dir /tmp/decisions-clients
```

Rootbit inputs of type `pubkey` are copied as 32 bytes. `u128` and
`i128` are accepted by the `rootbit-abi-1` size check and rejected by
`client-gen`. The pinned vault comparison is
[../fixtures/rootbit-abi-1/v1/ABI-SUBSET.md](../fixtures/rootbit-abi-1/v1/ABI-SUBSET.md):

```sh
cargo test --manifest-path fixtures/rootbit-abi-1/v1/examples/rust/Cargo.toml
node --experimental-strip-types fixtures/rootbit-abi-1/v1/examples/ts/check.ts
```
