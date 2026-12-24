# Building the launchpad pq-verifier for a network

EXPERIMENTAL, UNAUDITED. Local build only: no deploy, key, wallet, or transaction.

`GENESIS` in `src/lib.rs` is selected by exactly one Cargo feature. The values
are the `GENESIS` pins in `crustcli/solana_ops.py` (`mainnet` here is
`mainnet-beta` there):

| Feature   | Genesis hash                                   | Receipt               |
| --------- | ---------------------------------------------- | --------------------- |
| `edgenet` | `AE5oKD8UMTERYvmqBFaUepp6YFXUHzaeZfsxm4swKqFC` | `receipts/edgenet.json` |
| `devnet`  | `EtWTRABZaYq6iMfeYKouRu166VU2xqa1wcaWoxPkrZBG` | `receipts/devnet.json`  |
| `mainnet` | `5eykt4UsFv8P8NJdTREpY1vzqKqZKvdpKuc147dw2N9d` | `receipts/mainnet.json` |

`edgenet` is the default feature, so a plain build is the existing EdgeNet
build and `program.so.sha256` is unchanged. Selecting two networks, or none
(`--no-default-features` with no network feature), is a compile error. The
feature selection sits at the end of `src/lib.rs` on purpose: panic locations
embed line numbers, and keeping the rest of the file on its original lines is
what keeps the EdgeNet output byte-for-byte identical.

## Reproducible build

Toolchain pins (the same pins `../check.sh` uses; install them with
`python3 scripts/pq_registry_gate_tools.py` from the repository root, which
checks each archive against its SHA-256 before unpacking):

- solana-cli 4.4.2 (Agave), cargo-build-sbf 4.5.0
- platform-tools v1.57, sBPF arch v3
- rustc 1.95.0-dev (ae660768a 2026-08-17), cargo 1.95.0 (bbbd3a760 2026-07-09),
  both from platform-tools v1.57
- dependencies exactly as pinned in `Cargo.lock` (`--locked`)

From this directory (`examples/launchpad/pq-verifier`):

```bash
bin="${CRUST_SOLANA_BIN:-$HOME/.cache/solana/agave-4.4.2/solana-release/bin}"
export PATH="$bin:$PATH"
cargo-build-sbf --arch v3 --tools-version v1.57 --sbf-out-dir out-edgenet -- --locked
cargo-build-sbf --arch v3 --tools-version v1.57 --sbf-out-dir out-devnet -- --locked --no-default-features --features devnet
cargo-build-sbf --arch v3 --tools-version v1.57 --sbf-out-dir out-mainnet -- --locked --no-default-features --features mainnet
sha256sum out-edgenet/crust_launch_verifier.so out-devnet/crust_launch_verifier.so out-mainnet/crust_launch_verifier.so
(cd out-edgenet && sha256sum -c ../program.so.sha256)
```

Expected SHA-256 of `crust_launch_verifier.so` per network (also recorded,
with the genesis hash and exact command, in `receipts/<network>.json`):

- edgenet: `4de4383e8e58c055a7d31944d3e21b5b89ab8fde7e3c799c069e2a1f6f4e26cf`
  (identical to `program.so.sha256`, byte-for-byte the previous EdgeNet build)
- devnet: `299abcc936e21c757abf4a84577dd1c53ece375ccd1a4bd7e028852d9c09213b`
- mainnet: `9c76ac075561f10a5b4d5f7cf7c5241bad8d899e872fa3d120f54d894fd0f3ac`

The devnet and mainnet artifacts differ from the EdgeNet artifact in exactly
the 32 genesis-hash bytes. `tests/test_launchpad.py` checks that the verifier
source, `Cargo.toml`, and these receipts agree on every network and genesis
hash, including negative controls for mismatched hashes.
