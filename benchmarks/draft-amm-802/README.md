# Draft AMM: 802-swap comparison with Rootbit 3.5

Local LiteSVM measurement of the source-compiled `sbpf-draft-amm` image on
the 0tx / 0sumTX draft AMM ABI. One binary is used for every case.

This is a development measurement on synthetic reserves. It is not a
leaderboard result, an audit, or a live-fee statement.

## What was measured

- Build: `python3 -m crustcli compile native/examples/draft_amm.crust --target sbpf-draft-amm --out draft_amm.so`
- Current `main` ELF: 4,744 bytes, SHA-256 `c30498e7d726846a1e931466e968a7621089cec0ffe44e4b5df8890a5612f56c`
- VM: solders 0.29.0 LiteSVM
- Inputs: pinned [0sumTX `pool-sizes.csv`](https://github.com/0sumTX/rootbit-amm-replay/blob/443a66affb037ba8a357e188c9227373f999d4f2/results/pool-sizes.csv), SHA-256 `40485a1682336b670f146a7f7a2799d0cbf75b9a9ea56c514036e21c8bc1c869`. The replay downloads that file and refuses any other digest.
- Rootbit figures: `rootbit_cu` from that CSV (Rootbit v3.5 candidate, default build, measured by 0sumTX on LiteSVM 0.13.1). This replay does not load a Rootbit ELF.
- Crust #112 figures: `crust_cu` from the same CSV, matching the PR #112 image.

802 swaps = 2 one-unit boundary swaps + 8 pool sizes × 100 swaps.

## Reproduce

```sh
python3 -m pip install --only-binary=:all: -r native/requirements-replay.txt
python3 benchmarks/draft-amm-802/replay.py /tmp/draft-amm-802
```

The replay fetches the pinned CSV over HTTPS, then runs entirely in local
LiteSVM. It does not use a wallet, RPC, or deployment. The
[AMM card](../../marketing/crust-amm.png) is drawn by
[`render.py`](../graphics/README.md#native-solana).

The committed summary is [`native/receipts/draft-amm-802.json`](../../native/receipts/draft-amm-802.json).

## Check against Rootbit and Rattle

```sh
python3 benchmarks/draft-amm-802/rivals.py /tmp/draft-amm-802
```

This joins the local run to two pinned 0sumTX CSVs. It stops if any trade
differs, or if local Crust CU differs from 0sumTX's own Crust measurement on
LiteSVM 0.13.1. All 802 readings match, so the VM version did not change
Crust's CU on these swaps.

| 800 pool-size swaps | Mean CU | Max CU | Crust lower / equal / higher |
| --- | ---: | ---: | ---: |
| Crust | 109.17 | 185 | |
| Rootbit v3.5 candidate | 142.60 | 189 | 771 / 29 / 0 |
| Rattle v0.4.0 | 235.32 | 308 | 800 / 0 / 0 |

This script loads no rival ELF. Receipt:
[`native/receipts/draft-amm-rivals.json`](../../native/receipts/draft-amm-rivals.json).

## All three binaries on one VM

We also rebuilt the Rootbit and Rattle AMMs and ran them with Crust through
0sumTX's runner on LiteSVM 0.13.1. Both rebuilt binaries match the published
SHA-256. All 802 readings match the published CU wherever one exists. The
two boundary swaps had no published Rattle reading; it used 201 CU on each.

| 802 swaps | ELF bytes | Crust lower / equal / higher |
| --- | ---: | ---: |
| Crust | 4,744 | |
| Rootbit v3.5 candidate | 2,392 | 773 / 29 / 0 |
| Rattle v0.4.0 | 6,904 | 802 / 0 / 0 |

Rootbit `ec5fd4d5` and Rattle `eee9c6d`, the latest commits on December 21,
2026, emit the same bytes as the pinned versions for this source. Rootbit
used its default build.

To repeat it, build both AMMs as in 0sumTX's
[`demo.sh`](https://github.com/0sumTX/rootbit-amm-replay/blob/e3e333b/demo.sh),
then run `draft-compare` with `results/pool-size.patch` for the eight pools
and `results/crust-124/one-unit.patch` for the two boundary pools. We used
the Rattle AMM as the reference program instead of building Anchor. Save the
CSVs as `RUN/csv/NAME-RESERVE.csv` and the binaries as `RUN/elf/NAME.so`, then:

```sh
python3 benchmarks/draft-amm-802/same_vm.py /path/to/rootbit-amm-replay RUN
```

The two AMM sources and the patches belong to their authors and are not
copied here. Receipt:
[`native/receipts/draft-amm-same-vm.json`](../../native/receipts/draft-amm-same-vm.json).

## Results by pool size

Each size has 100 swaps. Two extra boundary swaps, at 2^32 − 1 and 2^32, bring the receipt to 802. They cost 72 and 80 CU, against 118 for Rootbit and 201 for Rattle on both.

| Pool, each side | Crust mean CU | Rootbit mean CU | Rattle mean CU | Crust vs Rootbit: lower / equal / higher |
| --- | ---: | ---: | ---: | ---: |
| 500K | 73.00 | 121.00 | 202.50 | 100 / 0 / 0 |
| 5M | 73.00 | 121.00 | 202.50 | 100 / 0 / 0 |
| 50M | 73.00 | 121.00 | 202.50 | 100 / 0 / 0 |
| 500M | 73.00 | 121.00 | 202.50 | 100 / 0 / 0 |
| 5B | 78.04 | 121.00 | 202.50 | 100 / 0 / 0 |
| 50B | 158.35 | 176.25 | 286.58 | 100 / 0 / 0 |
| 500B | 171.01 | 179.37 | 290.56 | 91 / 9 / 0 |
| 5T | 173.95 | 180.16 | 292.95 | 80 / 20 / 0 |

Crust ELF SHA-256: `c30498e7d726846a1e931466e968a7621089cec0ffe44e4b5df8890a5612f56c`.
