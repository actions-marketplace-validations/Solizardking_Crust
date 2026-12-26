"""Deliberately wrong control: the unallocated remainder is handed to the first participant.

TEST ONLY. The checker must detect that this differs from reference.py on at
least one fixture. Do not use this as allocation logic.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import reference  # noqa: E402


def _inputs(case):
    try:
        supply = reference.parse_u64(case["supply"])
        fee_bps = reference.parse_u64(case["fee_bps"])
        cap = reference.parse_u64(case["participant_cap"])
        max_participants = reference.parse_u64(case["max_participants"])
        requests = [reference.parse_u64(r) for r in case["requests"]]
    except (reference.InvalidInput, KeyError, TypeError):
        return None
    if fee_bps > 10000 or max_participants == 0 or len(requests) > max_participants:
        return None
    return supply, fee_bps, cap, requests


def allocate(case):
    result = reference.allocate(case)
    if result["status"] != "accepted" or not result["allocations"]:
        return result
    allocations = list(result["allocations"])
    allocations[0] += result["unallocated"]
    result["allocations"] = allocations
    result["allocated_sum"] = sum(allocations)
    result["unallocated"] = 0
    return result
