# `rootbit-abi-1` v2 fixture

Compiler-exported companion to [`../v1/`](../v1/ABI-SUBSET.md). v1 is
hand-written adapter coverage and is unchanged. v2 starts from Rootbit
source, so it checks source -> manifest -> client without renumbering
errors. The adapter subset is the one documented for v1.

`manifest.rootbit-abi-1.json` is the unedited output of Rootbit 3.5.0 at
`ec5fd4d5fce63b28d5b73841d6b2885266edd277`:

```sh
python3 "$ROOTBIT/rootbit.py" fixtures/rootbit-abi-1/v2/vault.root \
  --emit idl -o /tmp/vault.rootbit.json
cmp /tmp/vault.rootbit.json fixtures/rootbit-abi-1/v2/manifest.rootbit-abi-1.json
```

Use `--emit idl`. `--emit json` is a different Rootbit output.

## Differences from v1

| | v1 | v2 |
| --- | --- | --- |
| Manifest | hand-written | compiler output |
| Errors | list with `msg`, codes 1, 2, 3 | name-to-code map, codes 16, 17, 18 |
| Error message | declared text | the error name |
| `vault` account field at offset 9 | `owner` | `holder` |
| `size` of accounts without fields | `0` | `null` |
| `address` on accounts | absent | `null` |
| Flag order | as written | sorted |

Rootbit rejects custom error codes below 16. It also rejects an account
field named `owner`, because that shadows account metadata; the
instruction input `owner` is accepted. The 41 instruction bytes and the
four ordered account metas are the same as v1.

## Verify

```sh
python3 -m unittest tests.test_rootbit_abi_v2_fixture
cargo test --manifest-path fixtures/rootbit-abi-1/v2/examples/rust/Cargo.toml
node --experimental-strip-types fixtures/rootbit-abi-1/v2/examples/ts/check.ts
```

Set `ROOTBIT` to a Rootbit checkout to also recompile `vault.root` and
compare the manifest. That test is skipped when `ROOTBIT` is unset.

## Peer receipts

`peer-receipt-ts.json` and `peer-receipt-rust.json` are the generated
clients' answers to Rootbit's 32 input-only cases. They follow Rootbit's
`PEER-REPLAY.md`, which allows no extra fields, so provenance is here:

| | |
| --- | --- |
| Inputs | [`peer-inputs.json`](https://github.com/SrMessiSOL/rootbit-dev/blob/689eaa5754409e560cdfce53517d835b8b3c326a/protocols/rootbit-abi-1/peer-inputs.json) at `689eaa5`, SHA-256 `dd55f0dc247f850d844df9c3e41c340a61fa948a83307f10c39b551d92a1e825` |
| Crust revision of the clients | `59d7e23ff6a6531e5564eb65a6ed68963682684c` |
| TypeScript client | `client.ts`, SHA-256 `ff9c6d0c965ffa8acfdcdb46cd6b2a91bf0e65a63ee1990f303a1690a2dc9538`, Node 22.24.0 |
| Rust client | `lib.rs`, SHA-256 `5adc73a17d672c9b8a5c9b0460b6be918af07dc98ea88d729581886941312675`; `cpi.rs`, SHA-256 `a3c65223f5274a9964a5f3564cf645535e7b77583fa347e64485b453876ecb3a`; rustc 1.97.0 |

From this directory, with the inputs saved as `peer-inputs.json`:

```sh
node --experimental-strip-types examples/ts/peer-replay.ts peer-inputs.json | cmp - peer-receipt-ts.json
cargo run -q --locked --manifest-path examples/rust/Cargo.toml --example peer_replay -- peer-inputs.json | cmp - peer-receipt-rust.json
```

Scope: encoding only. No signing, RPC or program execution. Both receipts
hold the same data as Rootbit's published `receipt.json`. That was compared
on the Crust side; Rootbit's own check of these files is still open.
