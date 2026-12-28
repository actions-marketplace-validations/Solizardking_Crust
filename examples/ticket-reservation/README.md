# Ticket reservation allocation: a bounded fictional ledger

This is the BUILD-06 submission (issue #730). It is one original native Crust
program plus the evidence around it: a proof of its rules, four broken variants
the prover must refuse, and an independent integer reference that is compared
against a pinned expected-results file.

Everything here is fictional and local. No funds, wallets, keys, signing,
broadcasts, live APIs or deployment.

## The question this program answers

A reservation ledger is easy to write for the happy path and easy to get wrong
after cancellations. The failure that matters is quiet: a seat freed by a
cancellation gets allocated twice, or the venue shrinks below what it already
sold, and the count still looks plausible.

The program makes the accounting checkable. Seats are either `held` (waiting
for payment) or `confirmed`, and the rule `always held + confirmed <= capacity`
holds for every event after every instruction. That is the same statement as
`allocated + available = capacity` with `available` never negative. A cancelled
seat becomes available again and can be reallocated, and a confirmed seat cannot
be counted twice because nothing can push `held + confirmed` past `capacity`.
These are counts, not seat identities; see "Aggregate counts, not individual
seats" below.

## Files

| Path | What it is |
| --- | --- |
| `examples/programs/ticket_reservation.crust` | the program: `open`, `hold`, `release_hold`, `confirm`, `cancel`, `resize` |
| `examples/ticket-reservation/broken_*.crust` | four variants, each breaking one mechanism and keeping the stated rules |
| `examples/ticket-reservation/reference/ticket_ref.py` | independent integer reference; imports nothing from Crust |
| `examples/ticket-reservation/cases.json` | 12 named synthetic cases |
| `examples/ticket-reservation/expected_results.json` | pinned expected results for those cases and the sweep |
| `examples/ticket-reservation/replay.py` | replays the cases through the reference and compares the parsed values with the pinned file |

The variants are declared in `tools/negative-tests.json` under the case name
`ticket-reservation`, so the repository's own harness runs them.

## Pinned versions

| Item | Value |
| --- | --- |
| Crust | 0.1.0 |
| compiler SHA-256 | `b1eef74c507092b239e5efc691868be360a9d2f5381a7f3ec807530655e41583` |
| z3-solver | 5.5.0 |
| Python | 3.10.12 |
| baseline commit | `70fd5bed31f9faa9b7d02841d9aa6c6352d3132b` |

Install the pinned solver once:

```sh
python3 -m pip install --only-binary=:all: --require-hashes -r native/requirements-install.lock
```

## Reproduce

```sh
./crust check examples/programs/ticket_reservation.crust
./crust program examples/programs/ticket_reservation.crust --out-dir build
python3 tools/negative_tests.py --case ticket-reservation
python3 examples/ticket-reservation/replay.py --check
```

Observed, at the pins above:

- `crust check`: `ok`
- `crust program`: `PROVED. 24 of 24 rules, 2688 bytes`
- `negative_tests.py --case ticket-reservation`: `OK`, all four variants refused
- `replay.py --check`: `all 12 cases and the 125-sequence sweep match the pinned results`

## What is proved

Twenty-four counted rules, plus the tool's own line that the compiled bytes do
what the source says:

- `the compiled bytes do what the source says` (the tool's summary line, not one
  of the 24 counted rules)
- `open`: `held == 0`, `confirmed == 0`, and the capacity rule
- `hold`, `release_hold`, `confirm`, `cancel`: the per-instruction `ensure`
  rules, `always held + confirmed <= capacity`, and `always owner == old(owner)`
- `resize`: `capacity == new_capacity`, `held` and `confirmed` unchanged, the
  capacity rule, and the owner rule

`.so` size 2688 bytes, SHA-256
`ff403ee04a8a55eaebe8f1edda470d28d048658bbe3071b7c93fd6ebca605810`.

## Refusals

`cases.json` lists the steps of each case; `expected_results.json` records the
refusal the reference expects for each step. `replay.py` also checks, for every
step of every case and of the sweep, that a refusal left `capacity`, `held` and
`confirmed` unchanged and that the invariant still held. The named refusals:

| Case | Expected |
| --- | --- |
| zero capacity | `hold:exceeds_available` |
| hold to capacity, then confirm, then hold again | `hold:exceeds_available` |
| hold one over available | `hold:exceeds_available` |
| hold after seats are confirmed | `hold:exceeds_available` |
| cancel then reallocate | accepted, then `hold` accepted again |
| cancel more than confirmed | `cancel:exceeds_confirmed` |
| release more than held | `release_hold:exceeds_held` |
| confirm more than held | `confirm:exceeds_held` |
| zero counts on all four quantity instructions | `*:zero_count` |
| resize by the wrong signer | `resize:not_owner` |
| shrink below allocated | `resize:below_sold`, then a larger capacity accepted |

## Bounded sweep

`replay.py --check` also runs every 3-step sequence over a five-operation
alphabet on a fresh capacity-5 event: 125 sequences, 375 steps, 172 accepted
and 203 refused, with the invariant checked after every step. The totals are
pinned in `expected_results.json`, so a change in behaviour fails the check.

## What this comparison actually is, and is not

- `replay.py` runs the Python reference in `reference/ticket_ref.py` and compares
  the resulting Python data structures with the parsed contents of
  `expected_results.json`. The comparison is between parsed JSON values, not
  between serialized bytes, and the pinned file was itself produced by the same
  reference in `--pin` mode.
- So the check proves that the reference behaves the same way every run and has
  not drifted from the snapshot. It is a determinism and regression check, not
  an independent confirmation that the numbers are right. Independent
  confirmation comes from a separately written implementation, and from the
  small numbers being readable by hand in `cases.json`.
- No compiled artifact is involved. The ELF is not executed, no proof receipt is
  replayed here, and nothing in `replay.py` reads the `.so`, the `.proof.json` or
  the `.idl.json`. The Z3 verdict and the ELF are checked separately by
  `crust program` and by whoever rebuilds the bytes.
- The reference is not a Crust interpreter: it restates the same reading of the
  rules in Python integers. Agreement between the two shows the cases behave as
  both expect; it is not a proof of the rules.

## Negative controls

Each variant keeps the stated rules and breaks one mechanism:

| Variant | Broken mechanism | First rule the prover reports |
| --- | --- | --- |
| `broken_hold_ignores_confirmed.crust` | `hold` counts only held seats | `hold: always held + confirmed <= capacity` |
| `broken_confirm_keeps_hold.crust` | `confirm` never releases the hold | `confirm: ensure event.held == old(event.held) - count` |
| `broken_resize_below_sold.crust` | `resize` may shrink below allocated | `resize: always held + confirmed <= capacity` |
| `broken_hold_double_books.crust` | `hold` books each seat twice | `hold: ensure event.confirmed == old(event.confirmed)` |

## Four-stage status

| Stage | Status |
| --- | --- |
| compile and check | run, `ok` |
| prove (Z3) | run, 24 of 24 rules proved |
| runtime replay | not run: no ELF executed, no receipt replayed |
| deployment | not run |

## Limits, stated plainly

- The proof is about the compiled bytes against the meaning of the source and
  the rules written in it. A rule nobody wrote is not checked.
- The owner check is a `require`, not a proved rule. Removing it from `resize`
  still proves, because `always owner == old(owner)` holds whether or not the
  caller is the owner. Treat authorization here as asserted, not proved.
- The explicit bounds in `release_hold`, `confirm` and `cancel` are not load
  bearing for the invariant: checked `u64` subtraction already refuses the
  underflow, and variants without those `require`s still prove. They fix the
  refusal reason, not the safety property. This was tested, not assumed.
- No runtime replay, no LiteSVM run and no deployment. Nothing here says
  anything about a live venue, real tickets or fees.
- The reference model is a second implementation of the same reading of the
  rules. Agreement between the two shows the cases behave as both expect; it is
  not an independent proof of the rules.

## Authorization and reachable paths, stated explicitly

- Only `open` and `resize` take a signer, and only `resize` compares it. `hold`,
  `release_hold`, `confirm` and `cancel` take no signer at all and are not access
  controlled: whoever can send the instruction can move the counts. `open` takes
  a signer but uses it only to record `owner`, so it does not check anything
  either. If this ledger were used for anything real, those four instructions
  would need an authority check that this program does not have.
- `always owner == old(owner)` proves the stored `owner` field never changes. It
  does not prove that the caller is the owner. The `require owner == event.owner`
  in `resize` is a refusal condition, and dropping it still proves, so
  authorization here is asserted by the code, not established by the proof.
- The reachable surface is exactly the six instructions and the single `Event`
  account. There is no cross-program invocation, no second account, no token or
  lamport movement, no upgrade path and no administrative instruction. Nothing
  outside those six paths is covered by anything in this directory.
- Refusal behaviour is a model-level statement from `crust program` and from the
  reference. No runtime replay of the compiled program was run, so how the bytes
  behave in a real VM is not observed here.

## Aggregate counts, not individual seats

- The ledger stores an owner key and three integers: `capacity`, `held`,
  `confirmed`. It has no seat identifier, no guest identifier and no assignment
  table, so it cannot say which seat or which person a count refers to.
- "A seat cannot be sold twice" is therefore an aggregate statement: the number
  of allocated seats never exceeds capacity, and the same confirmed seat cannot
  be cancelled twice at the level of the counter. Two guests being given the
  same seat number is outside what this model can express or detect, because
  seat identity does not exist in it.
- Adding per-seat identity would need a different data model, for example a
  bounded map from seat number to holder, with its own rules. That is not part
  of this submission.

## Disclosure

AI assistance was used to write and test the code and this note. Every command
and output quoted above was actually run at the pins listed; the limits section
records what was not run. Commits carry a DCO `Signed-off-by` line.
