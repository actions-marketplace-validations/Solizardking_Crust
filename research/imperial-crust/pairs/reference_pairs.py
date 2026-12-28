#!/usr/bin/env python3
"""Independent integer reference for the IMP-07 fictional pairs display model.

Written from the written specification in NOTES.md, not from the .crust source: it imports
no Crust code and shares no constants with it except the ones the specification states
(MAX = 2**32 - 1). Every function returns a plain Python int; refusals are status codes,
never exceptions, so a rejected input and a computed zero can never be confused.

Status codes, as published in the specification:
    0 accepted
    3 base and quote are the same asset (ambiguous order)
    4 tick is zero
    5 lot is zero
    6 a scaled value would pass MAX
"""
from __future__ import annotations

MAX = 2 ** 32 - 1


def above_max(x: int) -> bool:
    return x > MAX


def pair_status(base: int, quote: int, tick: int, lot: int) -> int:
    if base == quote:
        return 3
    if tick == 0:
        return 4
    if lot == 0:
        return 5
    return 0


def label_status(base: int, quote: int) -> int:
    return 3 if base == quote else 0


def display_price(price: int, price_scale: int) -> int:
    return price * price_scale


def display_status(price: int, size: int, price_scale: int, size_scale: int) -> int:
    for value in (price, size, price_scale, size_scale):
        if above_max(value):
            return 6
    if above_max(price * price_scale) or above_max(size * size_scale):
        return 6
    return 0


def round_price_down(price: int, tick: int) -> int:
    if tick == 0:
        return 0
    return (price // tick) * tick


def round_size_down(size: int, lot: int) -> int:
    if lot == 0:
        return 0
    return (size // lot) * lot


def notional(price: int, size: int, price_scale: int, size_scale: int) -> int:
    # price * size / (price_scale * size_scale), rounded down, in display units.
    denominator = price_scale * size_scale
    if denominator == 0:
        return 0
    return (price * size) // denominator


def notional_status(price: int, size: int, price_scale: int, size_scale: int) -> int:
    if price_scale == 0 or size_scale == 0:
        return 6
    if above_max(price) or above_max(size):
        return 6
    if price_scale * size_scale == 0:
        return 6
    return 0


FUNCTIONS = {
    "pair_status": pair_status,
    "label_status": label_status,
    "display_price": display_price,
    "display_status": display_status,
    "round_price_down": round_price_down,
    "round_size_down": round_size_down,
    "notional": notional,
    "notional_status": notional_status,
}


def evaluate(name: str, args: list[int]) -> int:
    return FUNCTIONS[name](*args)


if __name__ == "__main__":
    import json
    import sys

    print(json.dumps({name: fn.__doc__ for name, fn in FUNCTIONS.items()}, indent=1, sort_keys=True))
    sys.exit(0)
