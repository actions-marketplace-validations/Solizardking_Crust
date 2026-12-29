# BUILD-11 - written specification

Fictional equipment-loan reservation lifecycle, written before the code and independently of
it: `reference_reservations.py` is written from this page, `reservation_model.crust` is the
Crust side of the same statements. Offline, synthetic, integer-only. No real assets,
accounts, network, signing or deployment.

## Units and domain

| Name | Meaning | Bound |
| --- | --- | --- |
| `MAX` | every stored value | 4294967295 (2^32 - 1) |
| `equipment_id` | fictional equipment identifier; 0 means "no such equipment" | `0 .. MAX` |
| `units` | how many units a reservation asks for | `0 .. MAX` |
| `total_units` | how many units the equipment holds in total | `0 .. MAX` |
| `start_tick`, `end_tick` | reservation window, half-open `[start_tick, end_tick)` | `0 .. MAX` |
| `unit_scale` | display scale for units, positive | `1 .. MAX` |

A reservation is a window over ticks, not a timestamp. Overlap is defined on half-open
intervals: two windows overlap when `a_start < b_end` and `b_start < a_end`. Touching
windows (`a_end == b_start`) do not overlap.

## Lifecycle states

`requested -> active -> returned`, with a refusal at every step instead of an exception.
Every function returns a status; a refusal never returns a zero that could be mistaken for a
computed value.

## Status codes

| Code | Meaning |
| ---: | --- |
| 0 | accepted |
| 3 | unknown equipment (`equipment_id == 0`) |
| 4 | `units == 0` |
| 5 | `units > total_units` |
| 6 | `end_tick <= start_tick`, so the window is empty or inverted |
| 7 | `end_tick > MAX`, so the window is outside the domain |
| 8 | the window overlaps a reservation already held for that equipment |
| 9 | return before the reservation starts (`return_tick < start_tick`) |
| 10 | the reservation was already returned |
| 11 | a display-scaled value would pass `MAX` |
| 12 | `unit_scale == 0`, so the display scale is not positive |
| 13 | a tick value is above `MAX` |

## Statements

1. `request_status` refuses an unknown equipment id before anything else. An id of 0 and an
   id above `MAX` are both "no such equipment".
2. A request for zero units is refused; a request for more units than exist is refused, and
   so is a `total_units` above `MAX`.
3. A window whose end is not after its start is refused.
4. `overlaps` is symmetric and half-open: touching windows do not overlap.
5. `reserve_status` reports the request refusal first, and overlap only for a valid request.
6. `return_status` refuses a return that precedes the start, a second return, and a
   `return_tick` above `MAX` (code 13).
7. `held_status` refuses a display scaling that would pass `MAX`.
8. `held_status` refuses a zero display scale, which is outside the stated domain.

## Domain boundary

Every input in the fixtures is inside the stated domain. A value above `MAX` is outside the
domain, and the two places where such a value can arrive are refused with a status rather than
wrapped: a window end above `MAX` is code 7, a display scaling that would pass `MAX` is code
11. The interpreter itself traps on a u64 overflow instead of wrapping, which is a machine-level
refusal, not one of the statuses above; nothing here relies on wrapping.

## What is not claimed

- No real equipment, lender, borrower, account or asset is modelled.
- No network, no storage, no signing, no transaction is built; nothing is deployed.
- The rules above are the whole of what the proof covers; a rule that is not written here is
  not checked.
- No compatibility with any real reservation or lending system is claimed.
