# Launchpad accounting in Lean

This is the numeric part of [launchpad.crust](../examples/launchpad/launchpad.crust)
at `81843905c8e375709a5eb621da1b59fd3a9b5450`. Start with a funded buy of 199
lamports. The fee is 1 and the protocol receives all of it. At 200 the fee
is 2 and each beneficiary gets 1. `split_boundary` checks the actual state
updates. One negative control moves a single unit to the creator without
changing the total. That change must be detected.

## Reproduce

Run in the repository root with Python 3.10+ and Lean 4.36.0 on PATH.

```sh
python3 -m native.launchpad_check
```

No Python packages, RPC, keys or VM are required. The command checks the
toolchain and LF-normalized input hashes, builds in a temporary directory,
audits the axioms of all 37 theorems, and checks 45,202 rows including 82
named cases. Expect zero mismatches and eight caught mutations.

## What to read in [Launchpad.lean](Launchpad.lean)

* `buy_iff`, `sell_iff`, `claim_iff` and `graduate_iff` characterize both
  success and the result from input conditions alone. Words are naturals
  in the u64 domain. Arithmetic returns `none` on a trap. Only the product
  inside `muldiv` is wide. The virtual reserve product and cumulative flows
  in the proofs are mathematical quantities.
* `buy` reads the balance **after** prepayment. `step` adds the deposit
  once before a buy. There is no next state on failure. `run_invariants`
  covers arbitrary successful sequences starting in a `Healthy` state,
  with a fixed position and fixed destinations. It preserves the excess
  over liabilities and rent, total SOL including deposits, the sum of
  curve, position and pool tokens, and the separate vault inventory.
  Other positions are unchanged. The virtual reserve product cannot fall
  during trading.
* `no_overclaim` accounts separately for each party's opening liability,
  accruals, credits and remaining debt. The migration cut is recorded
  separately from protocol fees. `claim_exact` rules out a second payout
  without new accruals. `claim_enabled` applies even after graduation.
* `buy_gate` proves that a successful buy reaching the target passes the
  source graduation test. `full_can_graduate` requires funded rent, vault
  backing, correct accounts and room at each destination. It does not say
  every target is reachable. `claim_graduate_commute` proves the same
  final state in both orders given sufficient **combined** treasury room.
  The checker exercises the exact limit and a one-lamport shortfall.

## Independent checks and limits

[The checker](launchpad_check.py) parses the source with `compiler.program`.
It lowers account reads to variables and uses `compiler.interp` for the
expressions and function calls. A small local walker handles instruction
statements, rent floors and numeric transfers. It compares rejection or
all 17 projected state fields against [the Lean driver](LaunchpadReplay.lean).
The walker does not execute the source's proof annotations.

It draws all 20,000 trades with the repository's `draw_state` and
`draw_trade` and tests a fee claim from each opening state. The independent
cross-check against [the stored replay](../examples/launchpad/results/replay.json)
is aggregate only. It checks 7,121 accepted and 2,948 refused buys, 3,948
accepted and 5,983 refused sells, and 427 fills. It does not rerun LiteSVM.
Negative controls modify a copy of the source in memory.

This is a hand-written source model. The differential check samples the
connection to the source. It does not prove parser, compiler, bytecode,
runtime or on-chain equivalence. The two key comparisons are booleans.
The model assumes distinct accounts and abstracts account loading, signer
and token validation, creation and funding of the new pool. Other instructions
such as `claim_protocol_fees`, allowance trades, wallet changes, redemption and
pool swaps are outside the four-instruction model.
