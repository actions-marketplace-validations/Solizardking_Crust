# Crust Fair Launch (TEST ONLY)

> **TEST ONLY.** This folder is a fictional allocation model for learning and review.
> It uses made-up numbers only. It has no tokens, deposits, transfers, accounts, wallets, keys,
> live data, or mainnet use. It is experimental and unaudited, and it is not a token sale,
> launch service, or financial offer. Nothing here is deployed.
>
> The proposed community lanes **FL-01 to FL-05 are unfunded proposals**. This folder does not
> open, activate, or fund any bounty and does not change the bounty ledger.

## What it models

A fictional fair launch splits a fictional supply among fictional participants:

| Term | Plain-language meaning |
| --- | --- |
| Fictional supply | The whole-number amount of made-up units to share out. |
| Fee (basis points) | A share of the supply set aside first. 100 basis points = 1%. Must be 0 to 10000. |
| Distributable | Supply minus fee: what can be allocated to participants. |
| Request | How many units one fictional participant asks for. |
| Per-participant cap | The most any one participant can receive, however much they request. |
| Capped request | The request, limited to the cap. |
| Max participants | The most requests a launch accepts. More requests than this, or a limit of 0, is refused. |
| Undersubscribed | The capped requests add up to less than the distributable amount. Everyone gets their capped request; the unsold part stays unallocated. |
| Exact fill | The capped requests add up to exactly the distributable amount. |
| Oversubscribed | The capped requests add up to more than the distributable amount. Each participant gets a pro-rata share. |
| Pro-rata floor share | distributable x capped request / total capped requests, **rounded down**. |
| Unallocated remainder | Distributable minus the sum of allocations: unsold units plus rounding dust. It is **recorded as unallocated and never redistributed silently**. |

All values are whole numbers in `0 ..= 2^64 - 1`. Rounding is always down.

Conservation: `fee + allocated + unallocated == supply`, and `allocated <= distributable`.
Limits: every allocation is at most that participant's capped request, so at most the cap and at most the request.

Refusals: `invalid_u64` (not a canonical decimal u64), `fee_bps_above_10000`,
`max_participants_zero`, `too_many_participants`, `total_capped_above_u64`
(the capped requests add up to more than `2^64 - 1`, which does not fit in one u64 total passed to the kernels).

## Files

| File | Purpose |
| --- | --- |
| `fair_launch_ledger.crust` | Per-participant scalar kernels: `fee`, `distributable`, `capped`, `floor_muldiv`, `floor_share`, `allocation`, `remainder`. Crust has no lists, so sums over participants live in `reference.py`. |
| `fair_launch_rules.crust` | A `program` wrapper with fictional counters. `./crust program` compiles it and uses Z3 to check the compiled bytes against the conservation and participant-limit rules. No `send`, no token accounts. |
| `reference.py` | Independent exact-integer Python reference over a fictional participant list. |
| `fixtures.json` | Deterministic fictional cases as decimal strings (so u64 values above 2^53 stay exact). |
| `controls/` | Deliberately wrong variants that the checker must detect: `round_half_up`, `remainder_to_first`, `cap_ignored`. |
| `check.py` | Offline checker; writes deterministic `results.json` with repo-relative paths only. |
| `preview/` | Static local-only preview (`fair-launch.html`, `.js`, `.css`). Open the HTML file directly from disk. No network calls, no accounts, no transaction UI. |
| `../../tests/test_fair_launch.py` | Unit and regression tests. |

### Overflow-safe pro-rata math

The SDK sandbox behind `./crust eval` does not provide `muldiv`, and the usual split form
`a / c * b + a % c * b / c` overflows u64 when `a % c` and `b` are both above 2^32.
`floor_muldiv` instead walks the 64 bits of `b` from the top, keeping a quotient and a
remainder and doing every doubling and addition on the remainder, so no intermediate exceeds
u64 while the result fits. The fixtures include values near `2^64 - 1`.

## Run it

From the repository root:

```sh
./crust check examples/fair-launch/fair_launch_ledger.crust
python3 examples/fair-launch/check.py
python3 -m unittest tests/test_fair_launch.py
./crust program examples/fair-launch/fair_launch_rules.crust --out-dir fair-launch-proof   # needs Z3
```

`check.py` exits 0 only when `crust check` passes, every fixture's Crust-kernel outcome equals
the reference, conservation and limits hold, every control is detected, and the preview passes
its static checks.

## What this does not claim

- The Z3 result for `fair_launch_rules.crust` is a scoped compiled-byte check of that wrapper's
  conservation and limit rules. It is not an audit, and it does not prove the per-participant
  pro-rata math, which is checked against the reference on the fixtures only.
- No LiteSVM/Agave runtime replay and no Lean 4 exact-ELF proof were run for this folder.
- A recognized hash or a passing check is not a proof of a deployed program.
- Serving a preview at `launch.crust.trade/fair-launch` would be a separate change in the site's
  own repository and a separate deployment decision.
