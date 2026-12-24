# Launchpad: what comes after the EdgeNet run

Planning only. Nothing here is built, deployed or signed. The launchpad is experimental and unaudited.

## Where it stands

- The launchpad and its ML-DSA-44 verifier ran on EdgeNet only ([README](README.md)).
- When the curve graduates it opens its own pool. That pool has no withdraw instruction, and swap routers
  such as Jupiter do not know it, so a graduated token is hard to trade anywhere else.
- The verifier is built for one network: `GENESIS` in [`pq-verifier/src/lib.rs`](pq-verifier/src/lib.rs) is
  EdgeNet's genesis hash. The launchpad reads verdicts from one verifier address,
  `J39TqsyUvqPXnT717c9D2hxh1mezXqk6v1DStcUTsct3` (`account Verdict from ...` in [`launchpad.crust`](launchpad.crust)).
  That program's deploy key was thrown away, so it cannot be deployed again anywhere.

## Devnet readiness

1. Pick the devnet genesis hash from `GENESIS["devnet"]` in `crustcli/solana_ops.py` and build the verifier
   with that value in `GENESIS`. Keep the EdgeNet build and its hash (`pq-verifier/program.so.sha256`) as they are.
2. Deploy the verifier to devnet under a new program key that the owner keeps. This is a devnet transaction and
   needs the owner's approval and signature.
3. Point `account Verdict from` at the new verifier address and rebuild the launchpad. The compiled bytes change,
   so every receipt in `results/` has to be made again: the proof, the replay, the walk and a new devnet run.
4. Run `tests/test_launchpad.py`, which checks that the verifier source, the launchpad and the receipts agree on
   the network and the verifier.
5. Deploy the launchpad to devnet. Again the owner approves and signs.

A small improvement that would make step 1 less error-prone: pass the genesis hash to the verifier build as a
feature or build-time constant, and record which network each build is for in its hash file.

## Reach for graduated tokens

Three ways, from least to most change:

1. **List the graduated pool with a router (no program change to trading).** Jupiter can route a custom AMM if
   someone writes and maintains an adapter for it. The pool's missing withdraw instruction and its account layout
   would have to be described exactly. This depends on Jupiter accepting the adapter, which is outside this repository.
2. **Graduate into a Raydium CPMM pool.** This is what the mainnet lean.trading curve does. At graduation the
   program would create a Raydium pool through a CPI, seed it with the curve's SOL and remaining tokens, and
   decide who holds or burns the LP tokens. Jupiter routes Raydium CPMM pools. It is a program change: new
   instructions or a changed graduation step, new accounts, a new proof, and a review of who controls the LP tokens.
   The repository already checks Crust's quote math against Raydium's own curve code offline
   (`native/raydium_quote.py`), which helps with pricing but is not a migration.
3. **Graduate into a Meteora pool (DAMM v2 or DLMM).** Same shape as option 2, through Meteora's pool programs.
   The repository compares DLMM quotes with Meteora's client offline (`native/meteora_compare.py`).

Draft PR #229 proposes option 2 as a separate, opt-in mode and adds an offline accounting model. It does not
integrate with Raydium.

Before any of these, the owner decides the LP token policy (burn or lock), the fee recipients, and whether the
current internal pool stays as an option. Each path needs a local VM test against the real DEX program bytes,
then a devnet run that the owner signs. Nothing goes to mainnet without an audit and the owner's approval.
