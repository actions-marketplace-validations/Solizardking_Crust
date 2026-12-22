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
