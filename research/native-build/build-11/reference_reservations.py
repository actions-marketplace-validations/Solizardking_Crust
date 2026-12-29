"""Independent reference for BUILD-11, written from NOTES.md and importing no Crust code.

Integer arithmetic only. Every function here answers the same statement the Crust model
answers, so a disagreement is a defect in one of them, not a rounding difference.
"""

MAX = 4294967295


def above_max(x: int) -> bool:
    return x > MAX


def request_status(equipment_id: int, units: int, total_units: int,
                   start_tick: int, end_tick: int) -> int:
    if equipment_id == 0 or above_max(equipment_id):
        return 3
    if units == 0:
        return 4
    if units > total_units or above_max(total_units):
        return 5
    if end_tick <= start_tick:
        return 6
    if above_max(end_tick):
        return 7
    return 0


def overlaps(a_start: int, a_end: int, b_start: int, b_end: int) -> int:
    return 1 if (a_start < b_end and b_start < a_end) else 0


def reserve_status(equipment_id: int, units: int, total_units: int,
                   start_tick: int, end_tick: int,
                   held_start: int, held_end: int) -> int:
    status = request_status(equipment_id, units, total_units, start_tick, end_tick)
    if status != 0:
        return status
    if overlaps(start_tick, end_tick, held_start, held_end) == 1:
        return 8
    return 0


def return_status(start_tick: int, return_tick: int, already_returned: int) -> int:
    if already_returned == 1:
        return 10
    if return_tick < start_tick:
        return 9
    if above_max(return_tick):
        return 13
    return 0


def held_units(units: int, unit_scale: int) -> int:
    return units * unit_scale


def held_status(units: int, unit_scale: int) -> int:
    if unit_scale == 0:
        return 12
    if above_max(units) or above_max(unit_scale):
        return 11
    if above_max(units * unit_scale):
        return 11
    return 0


FUNCTIONS = {
    "request_status": request_status,
    "overlaps": overlaps,
    "reserve_status": reserve_status,
    "return_status": return_status,
    "held_units": held_units,
    "held_status": held_status,
}


def evaluate(fn: str, args: list) -> int:
    return int(FUNCTIONS[fn](*args))
