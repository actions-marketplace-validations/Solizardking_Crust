"""Independent exact-integer reference for the TEST ONLY fictional fair launch.

Pure Python integers, no Crust involved. Inputs are decimal strings (or ints)
so that u64 values above 2^53 survive JSON round trips in every language.
"""
U64_MAX = (1 << 64) - 1


class InvalidInput(ValueError):
    pass


def parse_u64(value):
    if isinstance(value, bool):
        raise InvalidInput("invalid_u64")
    if isinstance(value, int):
        n = value
    elif isinstance(value, str) and value.isascii() and value.isdigit() and (value == "0" or not value.startswith("0")):
        n = int(value)
    else:
        raise InvalidInput("invalid_u64")
    if not 0 <= n <= U64_MAX:
        raise InvalidInput("invalid_u64")
    return n


def fee_of(supply, fee_bps):
    return supply * fee_bps // 10000


def refused(reason):
    return {
        "status": "refused",
        "reason": reason,
        "mode": None,
        "fee": None,
        "distributable": None,
        "capped_requests": [],
        "total_capped": None,
        "allocations": [],
        "allocated_sum": None,
        "unallocated": None,
    }


def allocate(case):
    """Return the reference outcome for one fictional case (dict)."""
    try:
        supply = parse_u64(case["supply"])
        fee_bps = parse_u64(case["fee_bps"])
        cap = parse_u64(case["participant_cap"])
        max_participants = parse_u64(case["max_participants"])
        requests = [parse_u64(r) for r in case["requests"]]
    except (InvalidInput, KeyError, TypeError):
        return refused("invalid_u64")
    if fee_bps > 10000:
        return refused("fee_bps_above_10000")
    if max_participants == 0:
        return refused("max_participants_zero")
    if len(requests) > max_participants:
        return refused("too_many_participants")

    fee = fee_of(supply, fee_bps)
    distributable = supply - fee
    capped = [min(r, cap) for r in requests]
    total = sum(capped)
    if total > U64_MAX:
        # The Crust kernels take the total as one u64 value.
        return refused("total_capped_above_u64")
    if total == 0:
        mode = "no_demand"
        allocations = [0 for _ in capped]
    elif total <= distributable:
        mode = "exact_fill" if total == distributable else "undersubscribed"
        allocations = list(capped)
    else:
        mode = "oversubscribed"
        allocations = [distributable * c // total for c in capped]
    allocated = sum(allocations)
    return {
        "status": "accepted",
        "reason": None,
        "mode": mode,
        "fee": fee,
        "distributable": distributable,
        "capped_requests": capped,
        "total_capped": total,
        "allocations": allocations,
        "allocated_sum": allocated,
        "unallocated": distributable - allocated,
    }


def conserved(result):
    if result["status"] != "accepted":
        return True
    return result["fee"] + result["allocated_sum"] + result["unallocated"] == result["fee"] + result["distributable"] \
        and result["allocated_sum"] <= result["distributable"]


def within_limits(case, result):
    if result["status"] != "accepted":
        return True
    cap = parse_u64(case["participant_cap"])
    requests = [parse_u64(r) for r in case["requests"]]
    if len(result["allocations"]) != len(requests):
        return False
    return all(a <= min(r, cap) for a, r in zip(result["allocations"], requests))
