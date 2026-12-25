# MB-04 | Which missed runs matter?

**Offline model check for [#421](https://github.com/Solizardking/Crust/issues/421).**
A gap across expiry does not by itself force a refund. What matters is the
first execution that can actually close the position. Missing the last try
matters only if the position was still open and no further execution arrives.

## One synthetic position, opened at clock second 0

| Observed clock | Scheduled instruction | Separate rescue call |
| --- | --- | --- |
| 0 through 9 | Too early, stays open | Too early |
| 10 through 19 | Settle only with a qualifying sample published in [10,20) | Too early |
| 20 through 69 | Refund without consulting a price | Too early |
| 70 onward | A delayed valid execution refunds | Can refund if called |

Rows assume the position is present and the operation succeeds. A close removes
it. When calls share a timestamp, use execution order. Both orders at 70 give
a refund, attributed to whichever closes first. Rescue is **under review,
not deployed** in the task description. No automatic transition happens at 70.

## Classifying any sequence

Take the actual executions in order, ignoring missing or rolled-back calls.
For a nondecreasing clock, before any rescue:

1. If a run in [10,20) has a qualifying price and commits the close, the
   first such run settles. The timing model does not determine profit or loss.
2. Otherwise the first committed refund at or after 20 closes it. A run
   scheduled for 19 but executed at 20 takes this branch even with a sample
   from 19. The refund interval has no upper time bound in the handler.
3. Otherwise, once no further scheduler call can arrive, only a successful
   rescue at or after 70 can close it in this model. Without that call it
   stays open indefinitely. If late deliveries remain possible, use the
   first successful refund of either kind.

For example, take ticks 1..25 and a usable fresh price at every scoring tick.
Miss 1 alone: settle at 10. Miss 9..13: settle at 14. Miss 25 alone: still
settle at 10. Miss 10..24: refund at 25. Also miss 25: still open.
Alternatively, run every tick with no qualifying price: refund at 20.
These cases distinguish an executed no-op from an actual close.

## Reproduce (CPython 3.14.4, standard library only)

From the Crust root at the PR commit (base
`f4fbad1c1eea61e5773880d469eea06cd5a45b16`):

```sh
python -B evidence/lever-mb04/timeline.py
```

```text
first eligible refund_slots settle refund still_open
0 10 5 33521664 31744 1024
0 1 5 16777216 16252928 524288
0 0 5 0 32505856 1048576
1 10 6 33521664 32256 512
1 1 6 16777216 16515072 262144
1 0 6 0 33030144 524288
```

Each row counts 33,554,432 run/miss masks **before rescue**, not probabilities.
Two possible timing conventions are modeled: 0..24 or 1..25, one second
apart, missed slots consumed, no retries or drift. The three fixed oracle
profiles allow fresh samples at all ten settlement ticks, just 19, or none.
No claim is made about which convention or profile occurs in production.

For k eligible ticks and r refund ticks, exactly 2^(25-k) masks miss every
eligible tick. Of those, 2^(25-k-r) also miss every refund tick. Their
difference counts scheduler refunds. The remaining masks settle.
The checker enumerates every suffix from tick 10, comparing the event loop
to the earliest eligible member of a set, including the exact close time.
Every earlier tick is an identity on an open position, so each suffix is
weighted by 2^10 or 2^9. It also checks rescue on every surviving suffix.
If the oracle depends on prior calls, the fixed-profile counts do not apply.

## Source map and limits

Pinned Lever revision `18d3d8dfddd5ce41c7e147033d9b953b9cdd6132`,
relative to [programs/leveraged-prediction/src](https://github.com/Solizardking/leveraged-prediction/tree/18d3d8dfddd5ce41c7e147033d9b953b9cdd6132/programs/leveraged-prediction/src):

- lib.rs:47-63 and instructions/open_position.rs:129-130,164-167 set the
  duration, interval, iteration count and expiry.
- instructions/settle_position.rs:5-48,96 checks existence, salt, clock and
  sample, then removes the position on success.
- instructions/rescue_position.rs:8-18,31,55-60 checks presence and the
  expiry-relative 60-second delay, then removes on success.

Assume a successful open, representable timestamps, a single position with no
identity reuse, correct signer, salt, accounts and delegated execution.
The rollup must be live and serialize atomic commits. A failed attempt has
no persistent effect. Oracle validation, price honesty, arithmetic, solvency,
token custody and transfers are external assumptions. No scheduler delivery,
clock progress, rollup availability, rescue caller or withdrawal is guaranteed.
All inputs are synthetic. No program was compiled or executed, so there is no
binary hash. No network access, wallet, deployment or native test is required.

AI assistance: OpenAI Codex drafted the model, tests and report. Gemini
reviewed the public timing assumptions. This is independent Python evidence
only, not a proof of the Anchor program or deployed behavior.
