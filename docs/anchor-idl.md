# Anchor IDL to a Crust target skeleton

Rust and Anchor teams can keep an existing client and replace a hot
instruction with a Crust-lowered image only when the replacement still
speaks the original wire ABI:

- instruction data starts with `sha256("global:<snake_name>")[:8]`
- account data starts with `sha256("account:<Name>")[:8]`
- arguments and fields stay Borsh, little-endian
- custom errors stay at Anchor's 6000+ codes (plus any framework codes
  the original program already returned)

`crust idl-import` reads a standard Anchor IDL and writes a starting
point for that replacement. It does not compile sBPF, deploy, or prove
the filled-in kernels.

## Commands

From the repository root:

```sh
python3 -m crustcli idl-import fixtures/anchor/draft_amm.idl.json --check
python3 -m crustcli idl-import fixtures/anchor/draft_amm.idl.json --json
python3 -m crustcli anchor-skeleton fixtures/anchor/draft_amm.idl.json --out-dir /tmp/amm-skel
```

`anchor-skeleton` is an alias of `idl-import`. `--check` validates
discriminators and layouts without writing. `--json` prints the
`crust/anchor-abi/v1` manifest. `--out-dir` writes:

| File | Contents |
| --- | --- |
| `<program>.crust` | Discriminator and error constants, plus stub kernels |
| `abi.json` | Recovered layouts, tags, accounts, and errors |
| `replay.py` | Encodes instructions from the original names |
| `README.md` | What the skeleton is and is not |

Existing files are kept unless `--force` is set.

## IDL shapes

The importer accepts:

- **Anchor 0.30+** IDLs with `address`, `metadata.spec`, explicit
  8-byte `discriminator` arrays, and account layouts in `types`
- **Legacy** IDLs with camelCase instruction names (`swapXForY`),
  `isMut` / `isSigner`, and inline account structs

If the IDL already carries discriminator bytes, they must match the
SHA-256 prefix. A mismatch is a hard error. Legacy names are converted
to snake_case before hashing, because Anchor hashes the Rust function
name.

Supported field types include the integer widths, `bool`, `pubkey`,
fixed arrays, `option`, `vec`, `bytes`, `string`, and `defined` structs
or enums. Variable-length layouts are recorded as variable; the client
encoder currently packs the fixed scalar types used by the draft AMM.

## Draft AMM fixture

`fixtures/anchor/draft_amm.idl.json` is the virtual-reserve AMM from the
0tx replay spec: `init`, `swap_x_for_y`, `swap_y_for_x`, a 24-byte
`Pool`, and errors 6000/6001/6002. The recovered tags match
`native/draft_amm_reference.py`:

| Preimage | u64 |
| --- | ---: |
| `global:init` | 7219264073434610652 |
| `global:swap_x_for_y` | 17307000065081790255 |
| `global:swap_y_for_x` | 1376161705249209404 |
| `account:Pool` | 13577703138238765809 |

The generated `.crust` file type-checks. It is not accepted by
`--target sbpf-draft-amm` until the kernels match that target's audited
shape (`native/examples/draft_amm.crust`).

## Unchanged Anchor-client harness

The independent check referenced for the draft AMM revision
is 0sumTX's Draft Compare replay: LiteSVM 0.13.1, tags derived from the
original Anchor names, the same signed transactions, and a full-pool
check after every trade. That Rust harness is not vendored here.

This repository reconstructs the **client contract** of that check:

```sh
pip install --only-binary=:all: -r native/requirements-replay.txt
python3 -m native.draft_amm_anchor_client --receipt /tmp/draft-amm-anchor-client.json
python3 -m unittest test_anchor_idl test_native_draft_amm_anchor_client -v
```

The harness:

1. Recomputes tags from the names. It does not read a candidate IDL.
2. Encodes the seven boundary cases, including exact-minimum 995 / 996 / 994.
3. Initializes a fresh pool through `init`, then runs the 100-swap
   xorshift64 sequence (seed 42).
4. Refuses an unknown discriminator and leaves the pool unchanged.

It runs in solders LiteSVM 0.29.0. A local run of this harness on the
current source-driven ELF recorded:

- 7/7 controls, unknown discriminator refused, 100/100 swaps
- ELF 5,216 bytes, SHA-256 `84a104f9d3c280663248ad50f1b1323b0369049238468597965ee2dbaa5cde7a`
- mean **78.0 CU**/swap (min 77, p95 79, max 79)
- receipt: `native/receipts/draft-amm-anchor-client.json`

Those figures are from this in-repo solders 0.29.0 harness only. They
are not a rerun of 0sumTX's LiteSVM 0.13.1 Draft Compare, and they are
not a chart, audit, or deployment.

## Limits

- Skeleton emission is not a general Anchor-to-sBPF compiler.
- Nested account groups are flattened; PDA seeds are copied as metadata
  and not derived.
- The client encoder packs fixed scalar arguments. Variable-length
  instruction data is rejected rather than guessed.
- Framework errors such as `ConstraintZero` (2013) stay the original
  program's responsibility; the importer records custom 6000+ codes
  from the IDL.
