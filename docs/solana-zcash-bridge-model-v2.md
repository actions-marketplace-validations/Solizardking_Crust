# Solana–Zcash bridge model v2: reorgs, stalls and refunds

Evidence class: **model proof only.** This extends the
[first bridge model](solana-zcash-bridge-model.md), which assumes finality and gives a stuck lock no
way out. There is no bridge, adapter, program or Sapling code behind either model, and no funds move.

## The question

When a chain reorganises, or the relayers stop answering, does every note on Zcash still have its
backing on Solana, and can a user get stuck funds back?

**Answer, in the model:** yes to both, if the three assumptions and two design choices below hold.
Each of them is needed: for each one there is a proved trace that keeps all the others, drops that
one, and ends with notes that nothing backs.

## The model

`chains/solana_zcash_bridge_v2.py` keeps a log for each chain, with the height at which each record
landed. Balances are computed from the logs and never stored, so a reorg simply forgets every record
above some height.

| Where | Records | Steps |
| --- | --- | --- |
| Solana escrow | locks, releases, refunds | `lock`, `release`, `refund` |
| Zcash side | mints, burns, cancels | `mint`, `burn`, `cancel` |
| CLAWD Chain relay | attestations of locks, burns and cancels | `attestLock`, `attestBurn`, `attestCancel` |
| Time and failure | both tips, both final heights | `advance…`, `reorg…` |

**Refunds need a certificate.** The lock is cancelled on Zcash, which stops it from ever being minted.
A quorum attests the cancellation once it is final, and only then does Solana refund.

## What is assumed

| Assumption | Lean name | If dropped |
| --- | --- | --- |
| Finality: no reorg goes below a height that was already final | `NoDeepReorg` | One deep Solana reorg erases a lock after its mint (`without_finality_backing_breaks`) |
| Attesters who are not faulty sign only what is final | `HonestSigners` | Covered by the next row: an attester who breaks this counts as faulty |
| Fewer faulty attesters than the quorum | `Sound` | With exactly as many as the quorum, they release funds for a burn that never happened (`with_as_many_faulty_attesters_as_the_quorum_backing_breaks`) |
| Sapling: an accepted spend proof is for a note that was minted | `SaplingSound` | One forged proof drains someone else's escrow (`without_sapling_soundness_backing_breaks`) |
| Design choice: no refund on a timer | `Sound` | The user keeps the note and the refund, **though every assumption holds and nobody lies** (`with_a_timeout_refund_backing_breaks_though_nobody_lies`) |

The last row is the main design finding. A timeout refund looks like the natural way to protect users
from stalled relayers, but Solana cannot tell "never minted" from "minted, and nobody has said so".

Finality depth is a parameter for each chain. The model does not say what the right depth is, and
Zcash's proof of work gives a probability, not a guarantee.

Unlike v1, a quorum is a list of distinct committee members, not a number, and honesty is asked only
of attesters who are not faulty. That one honest attester is in every quorum is proved, not assumed.

## What is proved

15 obligations in `chains/bridge/solana_zcash_bridge_v2.crust`, using only Lean's three standard axioms.

Under the assumptions, in every reachable state, including in the middle of a reorg, stall or refund:

- **Accounting:** locked = waiting to be minted + notes in the pool + waiting to be released +
  released + refunded, and the escrow holds exactly the first three.
- **No double payment:** a lock is never both minted and refunded.
- **Finality:** a final lock survives every allowed reorg.
- **Stall:** if the attesters stop before a final lock is attested, it is neither minted nor refunded
  while they are gone, and the escrow still holds it. It is stuck, not lost.
- **Recovery:** once a quorum answers and both chains keep producing blocks, every lock that was not
  minted can be refunded and every burn that was not released can be released.

With no assumption at all, each id is minted, released and refunded at most once on each chain's
current log, and nothing is both minted and cancelled.

Two more obligations show that a full round trip, and a refund after reorgs on both chains, really
are reachable. Without them the theorems could be true of nothing.

## What is not established

- **How Zcash would enforce the rules.** Zcash has no smart contracts. The model assumes that nothing
  mints one lock twice or mints a cancelled lock. In practice that would fall to whoever controls
  minting, which is a further trust assumption and the largest open question here.
- **That recovery happens.** The theorems say a refund is possible: can, not will. If the quorum never
  returns, funds stay in escrow for good. No refund that avoids the attesters is offered, because the
  simple one is unsafe.
- **Attesters who refuse one user.** They can hold back that user's refund while serving others.
- **Reorgs of CLAWD Chain.** The attestation log is assumed to be append-only.
- **Transfers inside the pool.** A note is burned whole, by its original id, so splitting, joining and
  sending notes are not modeled. That is most of what shielding is for.
- **Privacy, recipients, fees and which asset the notes are.** None of these are modeled.
- **No Sapling cryptography.** Compatibility with Sapling is a separate question for published test
  vectors, and this work says nothing about it.
- **Not post-quantum.** Sapling is elliptic-curve cryptography.

## Replay

One command re-proves all 15 obligations from the committed receipt, offline, in about a minute:

```sh
python3 -m crustcli verify chains/bridge/receipts/solana_zcash_bridge_v2.receipt.json
```

`python3 -m unittest tests.test_solana_zcash_bridge_v2` also runs 1,500 random failure traces through
the Python mirror and compares 40 traces with Lean, state for state. That is testing, not proof.

No one outside this project has replayed or reviewed it yet.
