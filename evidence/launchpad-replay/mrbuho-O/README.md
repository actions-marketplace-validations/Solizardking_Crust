# Launchpad check on native Windows 11: 20,000-case replay matches, and some curves can never graduate

Pinned commit `06263af48d13fd6f039760dfb5ad749e8a5d3564`, synthetic keys, no network. Script and raw output: [launchpad_check.py](launchpad_check.py) and [output.json](output.json).

**Main finding:** `launch` accepts any target of 6.1 SOL or more, but `can_graduate` can't hold above **95.994129021 SOL**. A curve with a higher target trades normally, then stops one lamport short of the target and never fills. A one-line limit fixes it, and all 83 rules still prove.

## What matches

| Check | Result |
| --- | --- |
| `launchpad_replay`, 20,000 cases | Parity counts, source and ELF hashes, and compute units equal `replay.json` for the mainnet and Crust programs. 25.6 s |
| `tests/test_launchpad.py` | 17 of 17 pass |
| `launchpad_walk` without the verifier | 35 steps, 15 accepted and 20 refused. Results and compute units equal `walk.json`. Its other 12 steps need the verifier |
| Proof at the pinned source, Z3 5.5.0 | 83 of 83 rules and the bytes proved. 268 s with 10 jobs |
| 8 source and ELF hashes in `proof`, `replay`, `walk` and `edgenet.json` | All equal my recomputed values. Crust ELF: `21ebe333846e1dbcee601a9e680f62a82e87586e533fd346deb4d5160d798b49` |
| My own Python model against the compiled program | 400 random histories, 32,000 `buy`, `sell` and `claim_fees` steps, 0 differences. 9,698 accepted, 22,302 refused, 219 curves filled |

**One stale receipt:** `proof.json` wasn't made with the compiler at this commit. It records `compiler_sha256` `8c03eb89…` and I get `2e4bbfec…`. Query counts (44,751 against my 44,643) and the `never_twice` theorem hash differ too. The verdicts, rules and ELF are the same. #255 has my query count and theorem hash, but a third compiler hash, `56b8c0e5…`, so check which commit it was made from.

## Targets that can never graduate

Each curve was launched and traded with real transactions in LiteSVM, up to one lamport below its target.

| Target | Launch | Buys that cross the target |
| ---: | --- | --- |
| 85, 95, 95.99 SOL | accepted | 1 lamport fills it |
| 96, 100, 400 SOL | accepted | All refused: 1 and 2 lamports, 0.001, 0.5, 1, 10 and 300 SOL |

Sells still work on the stuck curves, so the SOL isn't trapped. But the curve can't open a pool, and holders can't redeem tokens. The replay and walk miss this because they use a target of 85 SOL.

Proposed fix. I chose 95 SOL as a round number below the limit:

```diff
 fn least_liquidity() -> u64 { 100000000 }
+// Above about 95.994 SOL, can_graduate can never hold and the curve could never fill.
+fn most_target() -> u64 { 95000000000 }
 ...
     require target >= migration_fee() + least_liquidity();
+    require target <= most_target();
```

With it, 85 and 95 SOL still launch and fill, while 95.000000001 and 96 SOL are refused at launch. My model still agrees over 2,400 more steps, and the prover gives 83 of 83. The new ELF is `556f2f58d2335ab5d0e972b756a0ea46c68163c62fd778b2a2f3a7bf8b334dc9`, so the receipts would need regenerating. The script tests the limit.

## Negative controls

**The program refused all of these:**

| Attempt | Error |
| --- | ---: |
| Buy with a deposit one lamport short | 6007 |
| Buy with a minimum one token unit above the quote | 6006 |
| Claim the creator's fees to another wallet | 6015 |
| Claim the protocol's fees to another wallet | 6016 |
| Claim again after a correct claim that paid both exactly | 6017 |
| Verdict from another program, or with a changed tag | 1 |
| Verdict one byte short | 3 |
| Verdict with one bit changed in the key, or in the curve | 6024, 6025 |
| Verdict with the wrong kind, or the wrong epoch | 6026, 6027 |
| Valid verdict, but another wallet signs | 6022 |
| Fee-wallet verdict used to replace the key | 6032 |
| The same verdict used twice | 6027 |

The untampered verdict was accepted once and moved the fee wallet.

**My comparison caught all of these program changes:** creator part 1/199 (step 1), fee 1/101 (step 1), sell quote one lamport too high (step 8), sell without the held-amount subtraction (step 14), and the creator paid one lamport too much (step 2). In direct tests, a program that allowed a one-unit slippage breach or a one-lamport short deposit accepted the trade that the original refuses. Changing one digit in each of the 8 receipt hashes was noticed every time.

## Setup and limits

Windows 11 Pro 10.0.26200 x86-64, 24 logical cores (the sandbox wouldn't show the CPU model), Python 3.13.7, solders 0.29.0, z3-solver 5.5.0, Node 22.20.0.

- **Not run:** `check.sh` as a whole. It needs Linux and the Solana build tools, so I didn't build or hash the two Rust programs or the ML-DSA verifier, and I used no Rust toolchain.
- **Signatures not covered:** I planted verdict accounts directly in the local VM. That tests the launchpad's checks, not the verifier's signature check. The launchpad doesn't check a verdict's `value` field, so that field relies on the verifier.
- **Not an audit.** The model covers `buy`, `sell` and `claim_fees` with separate, funded fee wallets.
- **AI use:** an AI agent, Claude, working on this account, wrote the script and this report and ran the checks.
