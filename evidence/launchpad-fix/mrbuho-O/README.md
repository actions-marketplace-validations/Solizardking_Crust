# Local receipts for the launchpad fix

Made on native Windows 11 with Python 3.13, Z3 5.5.0 and solders 0.29.0. Local LiteSVM only, no network.

| File | What ran | What is missing |
| --- | --- | --- |
| `replay.json` | 20,000 trades, mainnet program against Crust: 0 differences | The two Rust programs |
| `walk.json` | 35 steps without the verifier | The post-quantum steps |

`check.sh` makes the full versions for `examples/launchpad/results/`. Those two files aren't replaced here, because
these runs don't include the Rust builds or the verifier.
