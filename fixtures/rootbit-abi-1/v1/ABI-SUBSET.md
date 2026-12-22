# `rootbit-abi-1` v1 fixture

Comparison fixture for one Rootbit program. Crust reads
`manifest.rootbit-abi-1.json`, exports an Anchor 0.30+ IDL and a Codama
root node, and generates Rust, `no_std` CPI, and TypeScript clients.
`expected-vectors.json` is the byte-level contract for the native
instruction, the ordered account metas, and the custom error table.

This directory is fixture version `v1`. That is not a field of
`rootbit-abi-1`. The adapter writes manifest `version` `"0.1.0"` itself.

## Supported subset

`crust idl-import`, `crust idl-export`, and `crust client-gen` accept a
JSON object with `"format": "rootbit-abi-1"`.

Wire:

- One instruction. Its name is the `program` string. A file cannot
  declare a second instruction.
- Arguments are little-endian and written at the `offset` on each input.
  `instructionBytes` is the buffer length. Gaps between inputs stay
  zero. This fixture is packed with no gaps: 41 bytes.
- The native instruction does not start with an Anchor discriminator.
  `sha256("global:vault")[:8]` is recorded on the Anchor IDL and in
  `expected-vectors.json` under `wire.discriminator` with `"onWire": false`.
- Account bytes are the declared fields. They do not start with
  `sha256("account:<Name>")[:8]`. The clients do not pack account data.
  Field offsets are exported as layout only.

Argument types the adapter size-checks:

| Type | Width |
| --- | ---: |
| `bool` | 1 |
| `u8`, `i8` | 1 |
| `u16`, `i16` | 2 |
| `u32`, `i32` | 4 |
| `u64`, `i64` | 8 |
| `u128`, `i128` | 16 |
| `pubkey`, `publicKey` | 32 |

`publicKey` is stored as `pubkey`. `client-gen` packs `bool`, every
integer width through 64 bits, and `pubkey`. It rejects `u128` and
`i128`. The Rust client uses `to_le_bytes`. The TypeScript client
writes `u64` and `i64` as little-endian `bigint`, `pubkey` as 32 bytes,
and narrower integers through an unsigned byte loop. This fixture uses
`u64`, `u8`, and `pubkey` so both encoders share one layout.

Accounts, in array order:

- `signer: true` or a `flags` entry `"signer"` sets `is_signer`.
- `writable: true` or a `flags` entry `"mut"` or `"writable"` sets
  `is_writable`.
- When `signer` or `writable` is present, that boolean is the meta flag.
- Other flag strings, such as `"owned"`, are kept on the Crust manifest
  and are not account metas.
- All four `(is_signer, is_writable)` pairs are expressible. This
  fixture uses each pair once: `authority` `(true, true)`, `delegate`
  `(true, false)`, `vault` `(false, true)`, `mint` `(false, false)`.

Errors:

- A map of name to code uses the name as the message.
- A list of `{name, code, msg}` keeps `msg`. This fixture uses the list.
- Codes are copied. Anchor's 6000 offset is not added.
  `customErrorOffset` on the converted manifest is `0`.
- Generated clients map a code to a name. Messages are on the manifest,
  the Anchor IDL, and the Codama error nodes.

Anchor and Codama:

- `idl-import` of this file validates it and prints or writes the
  `crust/anchor-abi/v1` manifest. It does not write a `.crust` skeleton.
- `idl-export --format anchor` writes an Anchor 0.30+ IDL. Discriminator
  arrays in that file are the mapping above. `metadata.origin` is
  `rootbit-abi-1` and `rootbit.instructionDiscriminator` is false.
- `idl-export --format codama` writes a Codama `rootNode`. Instruction
  and account discriminators are size discriminators, not 8-byte field
  discriminators. Error names are camelCased (`insufficient_funds`
  becomes `insufficientFunds`); `code` and `message` stay as declared.
- The exported IDL `address` is the placeholder
  `11111111111111111111111111111111`. `rootbit-abi-1` has no program
  address field. The deterministic program id lives only in
  `expected-vectors.json`.
- `idl-import` of `idl.anchor.json` reads that file as an Anchor IDL.
  A client generated from that import prepends the Anchor discriminator.
  That encoding is not the Rootbit wire.

## Out of scope

- More than one instruction per file, including separate deposit and
  withdraw instructions.
- `string`, `bytes`, `vec`, `option`, fixed arrays, and defined structs
  as instruction arguments.
- `u128` / `i128` in `client-gen`. Floats and 256-bit integers are
  rejected by the adapter.
- Signed arguments narrower than 64 bits in the TypeScript encoder.
  This fixture does not use them.
- PDA derivation, optional accounts, and nested account groups.
- Packing account data in the generated clients.
- Signing, RPC, deployment, and sBPF emission.

## Files

| Path | Role |
| --- | --- |
| `manifest.rootbit-abi-1.json` | Source `rootbit-abi-1` program |
| `expected-vectors.json` | Instruction bytes, metas, and errors |
| `idl.anchor.json` | `idl-export --format anchor` |
| `idl.codama.json` | `idl-export --format codama` |
| `clients/` | `client-gen` output, including `rust/`, `cpi/`, and `ts/` |
| `examples/rust/` | Rust client check (`cargo test`, `cargo run`) |
| `examples/ts/check.ts` | TypeScript client check |

`clients/` is generated. The examples are the harness and are not
rewritten by `client-gen`.

## Deterministic call

| Item | Value |
| --- | --- |
| Program id | 32 bytes of `0x11` |
| `authority` | 32 bytes of `0x01`, signer and writable |
| `delegate` | 32 bytes of `0x02`, signer |
| `vault` | 32 bytes of `0x03`, writable |
| `mint` | 32 bytes of `0x04` |
| `amount` | `u64` `0x1122334455667788`, stored as a decimal string |
| `bump` | `255` as `u8` |
| `owner` | 32 bytes of `0x42` |

These pubkeys are fixture byte strings. The clients do not check that
they are curve points. The TypeScript client takes account addresses as
strings; the example passes the lowercase hex of the 32 bytes. The Rust
client takes `[u8; 32]`. `amount` is a decimal string in
`expected-vectors.json` because a JSON number above `2^53-1` is not
exact when the TypeScript check parses the file. The clients still
take a `u64` / `bigint`.

Errors: `unauthorized` 1, `"authority did not sign"`;
`insufficient_funds` 2, `"vault balance is below the requested amount"`;
`invalid_amount` 3, `"amount must be non-zero"`.

## Regenerate

From the repository root:

```sh
MANIFEST=fixtures/rootbit-abi-1/v1/manifest.rootbit-abi-1.json
python3 -m crustcli idl-import "$MANIFEST" --check
python3 -m crustcli idl-import "$MANIFEST" --json > /tmp/vault.abi.json
python3 -m crustcli idl-export /tmp/vault.abi.json --format anchor > /tmp/vault.idl.json
python3 -m crustcli idl-export /tmp/vault.abi.json --format codama > /tmp/vault.codama.json
python3 -m crustcli client-gen /tmp/vault.abi.json --out-dir /tmp/vault-clients
```

`idl-export` of `$MANIFEST` directly is the same JSON. `client-gen` of
`$MANIFEST` directly is the same tree. `--force` is required to
overwrite an existing output path.

## Verify

```sh
cargo test --manifest-path fixtures/rootbit-abi-1/v1/examples/rust/Cargo.toml
cargo run --manifest-path fixtures/rootbit-abi-1/v1/examples/rust/Cargo.toml --quiet
node --experimental-strip-types fixtures/rootbit-abi-1/v1/examples/ts/check.ts
node --experimental-strip-types fixtures/rootbit-abi-1/v1/clients/ts/client.test.ts
cargo test --manifest-path fixtures/rootbit-abi-1/v1/clients/rust/Cargo.toml
cargo check --manifest-path fixtures/rootbit-abi-1/v1/clients/cpi/Cargo.toml
```

`cargo test` on the example regenerates the IDL and clients, diffs them
against the committed files, builds the generated Rust client, checks
the `no_std` CPI crate, and runs both TypeScript files. The example
`cargo test` and `cargo run` also require the generated `vault_instruction`
bytes, account metas (`is_signer`, `is_writable`), and error codes to
match `expected-vectors.json`.
