# Draft AMM: 802-swap comparison with Rootbit 3.5

Local LiteSVM measurement of the source-compiled `sbpf-draft-amm` image on
the 0tx / 0sumTX draft AMM ABI. One binary is used for every case.

This is a development measurement on synthetic reserves. It is not a
leaderboard result, an audit, or a live-fee statement.

## What was measured

- Build: `python3 -m crustcli compile native/examples/draft_amm.crust --target sbpf-draft-amm --out draft_amm.so`
- Current `main` ELF: 5,216 bytes, SHA-256 `84a104f9d3c280663248ad50f1b1323b0369049238468597965ee2dbaa5cde7a`
- VM: solders 0.29.0 LiteSVM
- Inputs: pinned [0sumTX `pool-sizes.csv`](https://github.com/0sumTX/rootbit-amm-replay/blob/443a66affb037ba8a357e188c9227373f999d4f2/results/pool-sizes.csv), SHA-256 `40485a1682336b670f146a7f7a2799d0cbf75b9a9ea56c514036e21c8bc1c869`. The replay downloads that file and refuses any other digest.
- Rootbit figures: `rootbit_cu` from that CSV (Rootbit v3.5 candidate, default build, measured by 0sumTX on LiteSVM 0.13.1). This replay does not load a Rootbit ELF.
- Crust #112 figures: `crust_cu` from the same CSV, matching the PR #112 image.

802 swaps = 2 one-unit boundary swaps + 8 pool sizes × 100 swaps.

## Reproduce

```sh
python3 -m pip install --only-binary=:all: -r native/requirements-replay.txt
python3 -m pip install pillow
python3 benchmarks/draft-amm-802/replay.py /tmp/draft-amm-802
python3 benchmarks/graphics/draft-amm/render.py
```

The replay fetches the pinned CSV over HTTPS, then runs entirely in local
LiteSVM. It does not use a wallet, RPC, or deployment. Chart rendering needs
Pillow. `render.py` discovers Inter / JetBrains Mono or falls back to other
installed sans and mono fonts.

The committed summary is [`native/receipts/draft-amm-802.json`](../../native/receipts/draft-amm-802.json).
