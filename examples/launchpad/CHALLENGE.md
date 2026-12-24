# Beat this curve

Crust used less compute than every version of this bonding curve we tested. We wrote the Rust versions ourselves, so that
is not a fair fight yet. If you know Rust, Pinocchio, assembly, Zig or anything else that compiles to a Solana program,
write a faster one. If it wins, we publish that it won.

![Four programs climb one bonding curve; Crust gets the furthest on the same compute](../../marketing/crust-curve-race.png)

## Numbers to beat

Compute units per instruction. Buys and sells are medians over the accepted trades.

| | Buy | Sell | Claim fees |
| --- | --- | --- | --- |
| **Crust** | **230** | **317** | **129** |
| Our tuned Rust | 404 | 497 | 264 |

Winning any one column counts. Each column is judged on its own.

## Write an entry

Implement `buy`, `sell` and `claim_fees` from [`launchpad.crust`](launchpad.crust). [Our Rust version](rust/src/lib.rs) is a
working start: same accounts, instruction data, checks and results. Any language, framework or `unsafe` code is fine.

Then run your program on the same 20,000 trades as ours. It takes under a minute and needs no key, network or SOL:

```sh
pip install z3-solver==5.5.0 solders==0.29.0
python3 -m native.launchpad_replay --cases 20000 --rust path/to/your_program.so --out my-result.json
```

Your numbers appear under `rust`, whatever language you used. The run stops at the first trade where your program and
the mainnet curve disagree.

## Rules

1. **Same answers.** All 20,000 trades match, with the default seed.
2. **Same checks.** Keep every check the Crust version makes: account owner, size, type tag, signer, writable, no account
   passed twice, balances, and overflow. **The replay does not test all of these**, because it only sends well-formed
   accounts. We read each entry for them, and a missing check means it doesn't count.
3. **General code.** No special cases for the test's seed, keys or amounts.
4. **Anyone can rebuild it.** Include the source, a lock file, the build command with tool versions, and the program's SHA-256.

A proof is welcome but not required. This compares compute only.

## Send it in

Open a pull request that adds `examples/launchpad/entries/<your-name>/` with your source and `my-result.json`. You keep the
credit, and your code stays under the license you choose, as long as it lets us publish and run it.

We rebuild it, run the replay again, and list it here, win or lose. If you think the test itself is unfair, open an issue.

## Entries

Compute units per instruction, median / worst, from the 20,000-trade replay (default seed `20261223`).

| Entry | Buy | Sell | Claim fees | ELF bytes | Disagreements | Result |
| --- | --- | --- | --- | --- | --- | --- |
| **Crust** (target) | **230 / 454** | **317 / 336** | **129** | 34,048 | 0 | |
| [@0sumTX](https://github.com/0sumTX) ([#308](https://github.com/Solizardking/Crust/pull/308), [`entries/0sumTX`](entries/0sumTX)) | 166 / 390 | 246 / 271 | 92 | 9,096 | 0 | Wins all three columns |

**@0sumTX ([#308](https://github.com/Solizardking/Crust/pull/308)).** Zero-dependency `#![no_std]` Rust, licensed MIT OR Apache-2.0. Rebuilt reproducibly
(9,096 bytes, SHA-256 `ea548e2791b2d73bd36fc7cd429a782f4a0188db80741c1432015c6ec7ae4254`) with
`cargo-build-sbf --arch v3 --tools-version v1.57 -- --locked`, and replayed with 0 disagreements on the default seed and on
four extra seeds. The checks from Rule 2 were reviewed against Crust and the reference Rust. No formal proof is included,
which this challenge does not require.

## What this does and doesn't show

- It covers three instructions of one program in a local VM. A win here, ours or yours, says nothing about every program.
- On [two small programs written by other people](../../benchmarks/program-examples/README.md), Crust and Pinocchio are about even,
  and hand-written assembly beats Crust on the SOL transfer.
- There is no prize. The launchpad is experimental and unaudited, so do not fund it.
