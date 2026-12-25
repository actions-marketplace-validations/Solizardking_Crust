# Curve benchmark v3: round 3, frozen

Commit `26d152bd2d567aff0de93e4d538669686bcfae7f`. GitHub would not let this session create a release or a tag, so the notes live here and the commit hash stands in for the tag.

Round 3 of [Beat this curve](https://crust.trade/competition), frozen. This release does not change. A new round gets a new version.

| Compute units, median / worst | Buy | Sell | Claim fees | Program |
| --- | --- | --- | --- | --- |
| **Crust, round 3**, compiled from `launchpad.crust` | **117** / 147 | **138** / 140 | **78** | 37,608 bytes |
| @0sumTX, round 2, sBPF by hand | 120 / 153 | 142 / 142 | 79 | 7,240 bytes |
| Crust, round 2, same source | 142 / 206 | 156 / 156 | 88 | 37,504 bytes |

Measured in LiteSVM (solders 0.29.0) over 20,000 random trades, seed 20261223. Every program gave the same answers as the mainnet curve and refused all 52 bad calls.

## Reproduce it

On Linux or a Mac with Python 3.10 or later. It needs no key and no SOL:

```sh
git clone https://github.com/Solizardking/Crust && cd Crust && git checkout 26d152bd2d567aff0de93e4d538669686bcfae7f
python3 -m venv .venv && . .venv/bin/activate
pip install z3-solver==5.5.0 solders==0.29.0
./crust program examples/launchpad/launchpad.crust --optimize --no-proof --out-dir out
python3 examples/launchpad/entries/0sumTX-round2/build.py --out entry.so
python3 -m native.launchpad_replay --cases 20000 --rust entry.so --out mine.json > /dev/null
shasum -a 256 -c examples/launchpad/results/round-3.sha256
```

Four lines of `OK` mean that you got the same programs and the same numbers. We ran these exact lines on a fresh clone: the build took 6 seconds, the replay 47, and all four said `OK`.

- **The proof:** put `--jobs 2` in place of `--no-proof`. We measured 25 minutes on one busy core; more cores shorten it.
- **@0sumTX's own proof:** `examples/launchpad/entries/0sumTX-round2/prove.py`, about 4 minutes.
- **Everything**, including both Rust versions and the post-quantum verifier: `examples/launchpad/check.sh`, on Linux x86-64.

**[Tell us what you got](https://github.com/Solizardking/Crust/issues/463)**, above all if it differs.

## Exact files

| File | SHA-256 |
| --- | --- |
| `examples/launchpad/launchpad.crust` | `373ea9e40ce4b67a521769716c3b74494953ae331712ce0abd355c54e13c3b15` |
| `out/launchpad.so` | `68620429657a35b72690c367733e3d878a7fce9237e57a2b3607c2e1ab3ea46a` |
| `entry.so` | `014f162b9ba38573db71e74510cf3373788702dc5f9ba1ec2d838bcb075b0b2a` |
| `mine.json` | `01fa2bcc1ec23a55902f776c379bcad96ddb2cb2e32229d46ed5d22e8abc52b8` |
| `examples/launchpad/results/proof.json` | `c8ad9595c56aa5630d4eec9d565e20b60ebc8f2d92568010dbccea33057c844b` |

## What the proof covers

Z3 checked the compiled 37,608 bytes, not only the source, for every input the model allows: 103 rules proved over 9,545 paths ([`proof.json`](https://github.com/Solizardking/Crust/blob/26d152bd2d567aff0de93e4d538669686bcfae7f/examples/launchpad/results/proof.json)).

- **It shows** that all 16 instructions do what `launchpad.crust` says, and that every `ensure`, `always` and `once` rule in it holds.
- **It trusts** Z3, Crust's model of sBPF, Solana's input layout, and Solana undoing a failed call. The compiler is not trusted.
- **It leaves out** rules nobody wrote, compute limits, the loader, the post-quantum verifier, and the programs it calls.
- Round 3 changed the prover itself. **Nobody outside the project has reviewed those changes yet.**

## Limits

- One program in a local VM. It says nothing about Solana programs in general.
- Most of the test's buys are tiny. On buys of 0.001 SOL or more, the medians are 128 for Crust and 130 for @0sumTX.
- A refused trade costs Crust more: 270 against 97 for a buy, and 329 against 117 for a sell.
- GitHub's checks did not run on this version, because the account's billing is locked. The results above come from our own machine, which is why we ask for yours.
- The launchpad is experimental and unaudited. Do not fund it.

## Next goal: a buy under 100

Same curve, same trades. The rules and a map of where our 117 go are in [`CHALLENGE.md`](https://github.com/Solizardking/Crust/blob/26d152bd2d567aff0de93e4d538669686bcfae7f/examples/launchpad/CHALLENGE.md#2-get-a-buy-under-100).
