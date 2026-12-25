# Rescue refund: the refund rules in native Crust

MB-01 submission for #418. The deliverable is a native Crust program,
`examples/programs/rescue_refund.crust`, proved by `crust program`.
Broken variants live in `examples/rescue-refund/`, and
`docs/rescue-refund-check.py` runs the whole scoped check.

Question: can the refund rules be written and proved in Crust itself?
Answer: yes, for a synthetic refund, with one honest limit. Crust has
no clock, so the deadline rule is proved against a Clock account that
only the named scheduler can move, and only forwards. That the
scheduler's time is true, that it ticks on time, and that anyone calls
the refund are assumptions, not proofs. Everything is offline with
made-up accounts and values: no real wallets, keys, funds, live
markets or deployment.

## Background and what was mirrored

Lever at revision `18d3d8dfddd5ce41c7e147033d9b953b9cdd6132`, including
`rescue_position` (still under review, not deployed), and the Lever x
Crust report at `verification/crust/REPORT.md` in that revision. In
Lever, anyone may refund a position from `expires_at +
RESCUE_DELAY_SECONDS` (60 seconds); the exact collateral goes only to
the user's own payout escrow, never to an account the caller picks;
and refunding removes the position, so a second refund finds nothing
to refund. The Crust program keeps those four rules and that shape:

- **Not before the deadline.** `open_position` records
  `deadline = expires_at + 60` once. `refund` requires
  `clock.now >= position.deadline`, and the Clock only moves forwards
  (`always now >= old(now)`), only when the named scheduler signs
  `tick`.
- **Exact collateral.** `open_position` moves exactly `collateral`
  from the owner into the position's vault. `refund` sends exactly
  `position.collateral` out of that vault, and
  `always paid == refunded * collateral` ties total paid to the one
  refund.
- **Only to the owner's escrow.** The escrow address and its owner are
  recorded at open and never change. `refund` requires the
  destination to be exactly that account, with that owner and the
  recorded mint. The caller picks nothing.
- **At most once.** `refund` requires `refunded == 0` and sets it to
  1; `always refunded <= 1` and `always refunded >= old(refunded)`
  mean no later call can refund the same position again. This is the
  Crust form of Lever removing the position.

Anyone can call `refund`; it takes no signer, as in Lever.

## Evidence, labelled

- **Compiled-program test:** `crust program` compiles the source to
  sBPF and proves every stated rule on the compiled bytes, for all
  inputs. Result: `rescue_refund: PROVED. 24 of 24 rules, 7744
  bytes`. The compiled program SHA-256 is
  `9e6f1b17bdebe5baaf51278afa5dbb441fb5ef162ae4c36e3b6b84a936cf6a77`
  (receipt: schema `crust/program-proof/v1`, network `both`, crust
  0.1.0, z3 5.5.0). The four refund rules proved include
  `refund: ensure clock.now >= old(position.deadline)`,
  `refund: ensure to.amount == old(to.amount) + old(position.collateral)`,
  `refund: ensure to.address == old(position.escrow)` and
  `refund: ensure old(position.refunded) == 0`, with
  `always paid == refunded * collateral`.
- **Native test:** `docs/rescue-refund-check.py` runs the checker on
  the good program and on four broken variants, and fails unless the
  good one proves and every broken one is refused with a BROKEN rule.
- **Model proof:** none claimed. There is no separate Lean or other
  model in this submission; the native program and its checker
  receipts are the deliverable.

Four broken variants keep exactly the same stated rules and break one
mechanism each. The prover refuses every one:

| Variant | Broken mechanism | Rules the prover shows broken |
| --- | --- | --- |
| `broken_early_refund.crust` | refund does not wait for the deadline | 1, first `refund: ensure clock.now >= old(position.deadline)` |
| `broken_wrong_amount.crust` | refund pays one unit less than the collateral | 2, first `refund: ensure to.amount == old(to.amount) + old(position.collateral)` |
| `broken_wrong_destination.crust` | refund pays whatever account the caller passes | 2, first `refund: ensure to.address == old(position.escrow)` |
| `broken_double_refund.crust` | refund never checks it was not already refunded | 3, first `refund: ensure old(position.refunded) == 0` |

## Assumptions and what was not checked

Assumptions, stated plainly: the oracle, token custody, the delegated
runtime and the scheduler are outside every proof here. In
particular, the Clock is only as honest as the scheduler that ticks
it; nothing shows its time is true or that it ticks on time, and
nothing shows anyone calls `refund`, so at-least-once is not proved,
only at-most-once. The escrow address and owner recorded at open are
assumed to be the owner's payout escrow, the way Lever derives that
account from the user; this program pins the refund to the recorded
account but does not derive or verify that derivation. Token
transfers are assumed to move exactly the amount asked, as in
`docs/write-a-program.md`.

Not checked: Lever's Anchor program itself (read only, at the pinned
revision above; nothing here proves the compiled Lever program
follows these rules), settlement, the oracle, escrow claims after the
refund, share pricing, solvency, compute limits, the loader and the
Solana runtime, and any deployment. This is a synthetic native Crust
program, not an audit and not a proof about real funds.

## Reproduce

Crust base revision `088da74e1e8291b9271053477fc74c01b2880463` (the same
check also passed 3 of 3 runs at
`f4fbad1c1eea61e5773880d469eea06cd5a45b16`, with the same compiled
hash).
Python 3.12.3, z3-solver 5.5.0. The check takes about three minutes.

```sh
python3 -m pip install z3-solver==5.5.0
python3 docs/rescue-refund-check.py
./crust program examples/programs/rescue_refund.crust --out-dir build
sha256sum build/rescue_refund.so examples/programs/rescue_refund.crust \
  examples/rescue-refund/broken_*.crust docs/rescue-refund-check.py
```

Expected check output:

```text
good examples/programs/rescue_refund.crust: rescue_refund: PROVED. 24 of 24 rules, 7744 bytes
broken broken_double_refund.crust: refused, 3 rule(s) broken, first: refund: ensure old(position.refunded) == 0
broken broken_early_refund.crust: refused, 1 rule(s) broken, first: refund: ensure clock.now >= old(position.deadline)
broken broken_wrong_amount.crust: refused, 2 rule(s) broken, first: refund: ensure to.amount == old(to.amount) + old(position.collateral)
broken broken_wrong_destination.crust: refused, 2 rule(s) broken, first: refund: ensure to.address == old(position.escrow)
OK
```

Expected hashes:

```text
9e6f1b17bdebe5baaf51278afa5dbb441fb5ef162ae4c36e3b6b84a936cf6a77  build/rescue_refund.so
3dd7f098cca4c223cb35ac1cda7c1c4034b612d73a633114b590ed8ba790a4a5  examples/programs/rescue_refund.crust
cbf1eda2a277b317c76e7fbd5b58256847a79386f32d33b7dc9405d5140c455a  examples/rescue-refund/broken_double_refund.crust
92526df4b912ac294de94b6382d723ee7c71cf923bc3fc9774021d9a539045e1  examples/rescue-refund/broken_early_refund.crust
4a2d2a6d6e263d8895337dbc0900a152176a79497e42a642032e3fd7034ef9af  examples/rescue-refund/broken_wrong_amount.crust
ed5b8b84c63b0741089fc533ab5fc089c3685616f9724f8edbf5687e880e7944  examples/rescue-refund/broken_wrong_destination.crust
a0364bcca88fd8d8b57b56298909d70d0a411b3acb6f098b79137ccbf2d498b5  docs/rescue-refund-check.py
```
