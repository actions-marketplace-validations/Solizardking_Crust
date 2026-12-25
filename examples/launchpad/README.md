# Launchpad: the lean.trading bonding curve in Crust

**Experimental and unaudited. It has only run on EdgeNet, a test network that gets wiped. Do not fund it.**

[`launchpad.crust`](launchpad.crust) is one file with a token launchpad and the rules it must keep: a
bonding curve, a pool it graduates into, a spending limit for AI agents, and creator fees that a
post-quantum key can protect. Prices, fees and rounding match the curve program on Solana mainnet,
[`Ce7VhHqg…kHvxn`](https://explorer.solana.com/address/Ce7VhHqg6URfPTLqQHafQuZ2GVjE7mbys2Tq2H8kHvxn).

## Three separate things

Keep these three apart:

- **The live site, [launch.crust.trade](https://launch.crust.trade),** lets people launch and trade test tokens. It is devnet only.
- **The research program in this folder** has only run on EdgeNet, a test network that gets wiped. It is prepared for devnet but not deployed there ([steps](DEVNET.md)).
- **The earlier mainnet curve** ([`Ce7VhHqg…kHvxn`](https://explorer.solana.com/address/Ce7VhHqg6URfPTLqQHafQuZ2GVjE7mbys2Tq2H8kHvxn)) is a separate program. The research program replays its prices, fees and rounding, but its accounts, graduation and fee rules differ, so existing curves and clients do not carry over.

`lock_fee_wallet` stores only the SHA-256 of an ML-DSA-44 key. That commitment limits who can move the fee wallet later. It is not post-quantum-secure custody, and trades, claims and fees still rely on Ed25519.

## Results

| Check | Kind | Result |
| --- | --- | --- |
| [`proof.json`](results/proof.json) | Z3, on the compiled bytes | The program does what the source says, and 103 of 103 rules hold |
| [`replay.json`](results/replay.json) | Executed in LiteSVM | 20,000 random trades against the exact mainnet bytes: 0 differences |
| [`walk.json`](results/walk.json) | Executed in LiteSVM | Mint to graduation: 18 steps pass and 29 attacks are refused |
| [`edgenet.json`](results/edgenet.json) | Read from Solana EdgeNet | The cluster has what the launchpad needs |
| [`live.json`](results/live.json) | Executed on Solana EdgeNet | The same walk as 127 real transactions: 18 steps pass and 28 attacks are refused |

Compute units for one instruction. Buys and sells are medians over the accepted trades:

| | Buy | Sell | Claim fees |
| --- | --- | --- | --- |
| Mainnet curve, in Lean | 1,457 | 1,425 | 262 |
| Rust with Pinocchio, idiomatic | 527 | 696 | 263 |
| Rust with Pinocchio, hand-written division | 404 | 497 | 264 |
| Rust without a framework, by [@0sumTX](CHALLENGE.md) | 166 | 246 | 92 |
| Hand-written sBPF with a proof, by [@0sumTX](CHALLENGE.md); these three instructions only | 120 | 142 | 79 |
| **Crust, with `--optimize`** | **117** | **138** | **78** |

How to read this:

- The [Rust versions](rust/src/lib.rs) use the same design, accounts and checks as the Crust one, so they show what
  the compiler adds. @0sumTX's two versions are entries to our [challenge](CHALLENGE.md). Each beat the Crust of its day. We wrote the other two.
- `buy`, `sell` and `claim_fees` are [`fast`](../../docs/write-a-program.md#fast-instructions). Without `--optimize` they take 230, 317 and 129.
- Crust's lead over the hand-written version is small. On buys of 0.001 SOL or more, the medians are 128 and 130, and a refused trade costs
  more in Crust ([`round-3.json`](results/round-3.json)).
- The mainnet program does more per call: it accepts three account layouts and reads its fee rate from the
  account. Part of its gap is that design, not its language.
- This is one program in a local VM. It does not show that Crust is faster for every program.
  On [two programs written by other people](../../benchmarks/program-examples/README.md), Crust and Pinocchio are about even.

## What differs from the mainnet curve

| | Mainnet | Here |
| --- | --- | --- |
| Graduation | Settles into a Raydium pool and burns the LP tokens | Opens its own pool, which has no withdraw instruction |
| Unsold tokens | Burned | Stay in the curve's vault, where no instruction can reach them |
| Token supply | Minted by the program | The creator deposits all of it. Launch is refused unless minting and freezing are switched off for good |
| Fee rate | Saved in each curve | Fixed in the program: 1%, half to the creator |
| Accounts | Its own layout | Anchor's layout, so existing curves and clients do not carry over |
| Moving the fee wallet | Fixed at launch, or bound once | The creator can move it, until a post-quantum key is locked in |
| AI agents | A fee-free first buy | A balance the agent can only spend on one curve, for its owner |

Swap routers do not know this pool, so a token that graduates here has less reach than one on Raydium.

## Limits at launch, and who can claim

- The graduation target must be between 6.1 and 95 SOL. Above about 95.99 SOL raised, too few tokens are left to
  open the pool at the curve's last price, so a curve with a higher target could never fill up.
- The creator's fee wallet and the protocol's wallet must differ. `launch`, `set_fee_wallet` and `set_fee_wallet_pq` check it.
- `claim_fees` pays both sides at once. `claim_protocol_fees` pays the protocol alone, so it works even when the
  creator's fee wallet can't receive SOL.

## Post-quantum creator fees

`lock_fee_wallet` stores the SHA-256 of an ML-DSA-44 key, and cannot be undone. After that, moving the fee wallet
or replacing the key takes the creator's Ed25519 signature **and** a verdict from the [verifier](pq-verifier/src/lib.rs).
The signed message names the cluster, the verifier, the curve, the new value, its purpose and a request number that
`once` proves can never be used twice.

- Trades, claims and transaction fees still rely on Ed25519. This protects where the fees go, nothing more.
- Losing either key freezes the fee wallet where it is.
- A signed request has no expiry. It stays usable until the curve's request number moves on.
- The verifier uses the `solana-ml-dsa` 0.1.0 crate, which has no independent audit. Crust proves how the launchpad
  uses a verdict, not the verifier. Checking a signature takes about 1,335,000 of the 1,400,000 units a transaction can have.
- The verifier's address in `launchpad.crust` is the one deployed to EdgeNet on 2026-12-23. Its key was thrown away, so nobody
  can deploy there on another network. Any other deployment needs its own verifier address, a verifier built for that
  network's genesis hash, and a new proof.

## The run on EdgeNet

On 2026-12-23 one token went from mint to graduation on Solana's post-quantum test network, with a throwaway key and
free test SOL. It ran the ordinary build; the one with `--optimize` has only run locally. Both programs were read back from the network first and matched this repository byte for byte.

| | Address on EdgeNet |
| --- | --- |
| Launchpad | `FY1WvCaHgM9ZJTcJkh2C2s5x1h1WWnU9Tk2y2QtbaQMa` |
| Verifier | `J39TqsyUvqPXnT717c9D2hxh1mezXqk6v1DStcUTsct3` |

[`live.json`](results/live.json) has the transaction for every step. EdgeNet was started again that same day with a
14-day life, so expect these links to die around 2027-01-06. The walk's 29th attack needs an account planted by
hand, which only a local VM allows. [`native/launchpad_live.py`](../../native/launchpad_live.py) is the runner.

This used EdgeNet as a place to run. The signature check is this repository's own program, not a feature of that network.

## Reproduce it

```sh
pip install -r requirements-pq.txt z3-solver==5.5.0 solders==0.29.0
./crust program examples/launchpad/launchpad.crust --optimize --jobs 4 --out-dir build  # several minutes
python3 -m native.launchpad_replay                                              # against the mainnet bytes
python3 -m native.launchpad_walk                                                # without the PQ steps
python3 -m native.launchpad_edgenet                                             # read-only, needs a network
python3 -m native.launchpad_edgenet --network devnet                            # the same for devnet
```

`examples/launchpad/check.sh` also builds the verifier and both Rust programs with pinned tools, and compares their
hashes. It needs Linux x86-64 and `python3 scripts/pq_registry_gate_tools.py` first.

`mainnet/lean-curve.so.gz` is the program as read from mainnet at slot 484881992 (last changed in slot 482699154),
SHA-256 `822da131…ceaec`. To compare it yourself, run
`solana program dump -u m Ce7VhHqg6URfPTLqQHafQuZ2GVjE7mbys2Tq2H8kHvxn out.so`. The program can be upgraded, so a
later dump may differ.

## What the proof does not cover

- Rules nobody wrote. One worth knowing: the proof covers one position at a time. That all positions together
  never exceed the vault follows from every trade moving equal amounts, and is checked by the walk, not by Z3.
- The verifier, the SPL Token program, the Solana runtime, and future upgrades of this program.
- Whether a token is worth anything. Bonding-curve tokens are high risk.
