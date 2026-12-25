# Beat this curve, round 2

Round 1 lasted less than a day. [@0sumTX](https://github.com/0sumTX) beat Crust on every instruction, in plain Rust
([#308](https://github.com/Solizardking/Crust/pull/308)). Their entry showed us where our compiler wasted compute, so we
fixed the compiler and went ahead again. **Then @0sumTX came back and took every column of round 2, with a proof.** Round 2 is
still open. **Your turn.**

The scoreboard is also at [crust.trade/competition](https://crust.trade/competition).

![Five programs climb one bonding curve; Crust gets the furthest on the same compute, then the round 1 winner](../../marketing/crust-curve-race.png)

*The race at the start of round 2, before @0sumTX's second entry.*

## Numbers to beat

Compute units per instruction. Buys and sells are medians over the accepted trades, then the worst case.

| | Buy | Sell | Claim fees |
| --- | --- | --- | --- |
| **@0sumTX, round 2 leader** | **120** / 153 | **142** / 142 | **79** |
| **Crust, round 2** | **142** / 206 | **156** / 156 | **88** |
| @0sumTX, round 1 winner | 166 / 390 | 246 / 271 | 92 |
| Crust, round 1 | 230 / 454 | 317 / 336 | 129 |

## Two boards

- **Speed.** Any language, any tricks. Beat the median in any one column and you lead that column.
- **Proved.** The same numbers, plus a machine-checked proof about the compiled bytes: for every input, the program gives the
  same answer as [`launchpad.crust`](launchpad.crust), or an equally strong statement. Use any prover. The lowest
  buy + sell + claim leads. @0sumTX stands at 341. Crust stands at 386 and is second.

A faster Crust compiler counts on both boards, as long as `launchpad.crust` is still proved.

## Write an entry

Implement `buy`, `sell` and `claim_fees` from [`launchpad.crust`](launchpad.crust). [Our Rust version](rust/src/lib.rs) and
[@0sumTX's](entries/0sumTX) are working starts: same accounts, instruction data, checks and results.

Score it on the same calls as ours. It takes about a minute and needs no key, network or SOL:

```sh
pip install z3-solver==5.5.0 solders==0.29.0
python3 -m native.launchpad_replay --cases 20000 --rust path/to/your_program.so --out my-result.json
```

Your numbers appear under `rust`, whatever language you used. The run stops at the first trade where your program and the
mainnet curve disagree. **New in round 2:** it also sends 52 bad calls, such as a stranger's position or a trader who did
not sign, and stops if your program accepts one.

## Rules

1. **Same answers.** All 20,000 trades match, with the default seed.
2. **Same checks.** All 52 bad calls are refused, and every check the Crust version makes is there. 52 calls can't cover
   everything, so we still read each entry. A missing check means it doesn't count.
3. **General code.** No special cases for the test's seed, keys or amounts.
4. **Anyone can rebuild it.** Include the source, a lock file, the build command with tool versions, and the program's SHA-256.

## Send it in

Open a pull request that adds `examples/launchpad/entries/<your-name>/` with your source and `my-result.json`. You keep the
credit, and your code stays under the license you choose, as long as it lets us publish and run it.

We rebuild it, run it again, and list it here, win or lose. If you think the test itself is unfair, open an issue.

## Entries

| Round | Entry | Buy | Sell | Claim fees | ELF bytes | Result |
| --- | --- | --- | --- | --- | --- | --- |
| 2 | [@0sumTX](https://github.com/0sumTX) ([#346](https://github.com/Solizardking/Crust/pull/346), [`entries/0sumTX-round2`](entries/0sumTX-round2)) | 120 / 153 | 142 / 142 | 79 | 7,240 | **Leads both boards** |
| 2 | **Crust** (target, proved) | 142 / 206 | 156 / 156 | 88 | 37,504 | |
| 1 | [@0sumTX](https://github.com/0sumTX) ([#308](https://github.com/Solizardking/Crust/pull/308), [`entries/0sumTX`](entries/0sumTX)) | 166 / 390 | 246 / 271 | 92 | 9,096 | **Won all three columns of round 1** |

**@0sumTX, round 2.** Hand-written sBPF v3, emitted by a Python script with no dependencies, licensed Apache-2.0. We read it and
rebuilt it to SHA-256 `014f162b9ba38573db71e74510cf3373788702dc5f9ba1ec2d838bcb075b0b2a`. It gives the same answer on all
20,000 trades, on 20,000 more with another seed, and refuses all 52 bad calls. Its Z3 proof covers every input to the three
instructions. We ran it again with the same result, and it refused two faults that we planted. The program returns an error for
the launchpad's other instructions, which the challenge does not ask for, so its size is not comparable with Crust's.

**@0sumTX, round 1.** Zero-dependency `#![no_std]` Rust, licensed MIT OR Apache-2.0. It rebuilds to SHA-256
`ea548e2791b2d73bd36fc7cd429a782f4a0188db80741c1432015c6ec7ae4254` with
`cargo-build-sbf --arch v3 --tools-version v1.57 -- --locked`, gives the same answer on all 20,000 trades, and refuses all 52
bad calls that round 2 added.

## How Crust got faster

`fast instruction` with [`--optimize`](../../docs/write-a-program.md#fast-instructions) is a general feature, not code for this curve:

- Fast instructions share their layout checks, and an account's flags are read once.
- Values stay in registers, and a check that an earlier one settled is dropped.
- `muldiv` guesses the quotient from the top bits and corrects it with one exact 64-bit remainder. Numbers outside that range
  use the old routine.

## What this does and doesn't show

- It covers three instructions of one program in a local VM. A win here, ours or yours, says nothing about every program.
- The fast code is a second copy, so the program grew from 34,048 to 37,504 bytes. A call that the fast copy hands over
  to the ordinary code costs more than before.
- On [two small programs written by other people](../../benchmarks/program-examples/README.md), Crust and Pinocchio are about even,
  and hand-written assembly beats Crust on the SOL transfer.
- There is no prize. The launchpad is experimental and unaudited, so do not fund it.
