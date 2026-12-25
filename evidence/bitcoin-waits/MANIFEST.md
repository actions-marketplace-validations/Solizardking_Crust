# How to repeat this

The second run was on the same machine as the first runs. It was a fresh checkout on that same WSL2 computer.

## Pinned versions

| Piece | Value |
| --- | --- |
| Code | PR #436, kevkaseeker-source/Crust, branch bitcoin-wait-check, commit 933a861754b1531ca309d50cd07c5ec9cdc9e412 |
| Bitcoin Core | 32.1, official Linux build |
| bitcoind SHA-256 | 580ac61190154da31aac3f82d13c4254ef453d70e1bf2c39d338dac5129c92ac |
| Lean | 4.36.0, commit 611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9 |
| Python | 3.12.3 |
| System | Ubuntu 24.04.3 LTS, Linux 6.6.87.2-microsoft-standard-WSL2, x86_64, glibc 2.39 |

## Commands

The coins are worthless. The keys are made from a fixed text. Do not use them for anything else.

You need Lean 4.36.0 and the Bitcoin Core 32.1 binary. Start from a fresh clone:

```
git clone -b bitcoin-wait-check https://github.com/kevkaseeker-source/Crust
cd Crust
git checkout 933a861754b1531ca309d50cd07c5ec9cdc9e412
git status --porcelain    # must print nothing
python3 -m bitcoin.wait_check --bitcoind /path/to/bitcoind --out ../wait-run2.json
cmp bitcoin/wait-comparison.json ../wait-run2.json    # must print nothing
```

The recorded session also ran:

```
python3 -m unittest tests.test_bitcoin_policy
```

The quick check of the receipt needs only Python. Run it from the root of a checkout that contains this folder:

```
python3 evidence/bitcoin-waits/check_receipt.py bitcoin/wait-comparison.json
```

## Expected result

The wait command exited 0. That recorded run took 19 seconds. The files were byte-identical.
SHA-256: 85139f7d6286b2d6288234fde9feb8ecf33c6296a4a734278d4fe36686eeccde
Receipt: 14 policies, 83 spends, 65,646 blocks, regtest.
Unit tests: 14 tests, OK, 49.5 seconds.

## Second run

2026-12-25, on the same machine. The new file had the same hash as bitcoin/wait-comparison.json.

## SHA-256

| File | Hash |
| --- | --- |
| bitcoind | 580ac61190154da31aac3f82d13c4254ef453d70e1bf2c39d338dac5129c92ac |
| bitcoin/wait-comparison.json and the second run | 85139f7d6286b2d6288234fde9feb8ecf33c6296a4a734278d4fe36686eeccde |
| bitcoin/wait_check.py | 02d4ed6cb371b8abb1369584e40176436935d0369f3508af04913a2b5e7750c7 |
| bitcoin/core_check.py | 255d2b2f15f4fb2acccadde793aaf2366725f3c454f27998005a6a201e85fe37 |
| bitcoin/policy.py | 4b6c1c62af8eabe6c3a04d8f3ddf47eafbfab613b06ff7f3075b024fa7312893 |
| bitcoin/prove.py | eb11b83a8add27e85014c218a104626bbf0b3db4ca7cc494bf609297e57fac6d |
| bitcoin/BitcoinPolicy.lean | 63bfaa5453f6db090ecb6668fb63b9877b48f314794d3c579d1b19ecbea93224 |
| examples/bitcoin/family.crust | 8f48fd763b219c3f79d5a900d745ade0f95988dbfbd683138c23bd290188917b |

## What was not run

- `core_check` was not rerun. The earlier result is 4,650 spends over three seeds. The receipt covers seed 1 only. Seeds 2 and 3 have no receipt. Slot #348 is SimonIsAG's.
- The correspondence gates were not run. G-CSV is still NOT YET RUN.
- No other machine, no real network, and no real coins. The maintainer has reviewed receipt metadata only. CI has not produced a test verdict.

AI use: Claude ran the commands and checked the facts. Grok drafted and reviewed the text and wrote `check_receipt.py`.
