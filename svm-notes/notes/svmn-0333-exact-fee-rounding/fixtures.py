"""Check synthetic fee splits using Python 3.9+ and exact rational arithmetic."""

import json
from fractions import Fraction
from math import floor
from pathlib import Path

SCALE = 10_000


def allocate(balance, weights):
    """Return ordered shares, remainder numerators and undistributed whole units."""
    if type(balance) is not int or balance < 0:
        raise ValueError("balance must be a nonnegative integer")
    if type(weights) is not list or not weights:
        raise ValueError("expected a nonempty list")
    if any(type(w) is not int or w < 0 for w in weights) or sum(weights) != SCALE:
        raise ValueError("expected nonnegative integer weights totaling 10000")
    shares, remainders = [], []
    for weight in weights:
        share, remainder = divmod(balance * weight, SCALE)
        shares.append(share)
        remainders.append(remainder)
    return shares, remainders, balance - sum(shares)


def verify(balance, weights, result):
    shares, remainders, left = result
    if len(shares) != len(weights) or len(remainders) != len(weights):
        raise ValueError("recipient count changed")
    if type(left) is not int or sum(shares) + left != balance:
        raise ValueError("whole units do not balance")
    if sum(remainders) != SCALE * left or not 0 <= left < len(weights):
        raise ValueError("invalid aggregate remainder")
    for i, (w, q, r) in enumerate(zip(weights, shares, remainders)):
        ideal = Fraction(w, 10_000) * balance
        expected = floor(ideal)
        if type(q) is not int or q != expected:
            raise ValueError(f"incorrect share at index {i}")
        if type(r) is not int or not 0 <= r < SCALE or Fraction(r, 10_000) != ideal - expected:
            raise ValueError(f"incorrect remainder at index {i}")


def generated_cases():
    # Every two-way split for balances 0..4, including both endpoints.
    for balance in range(5):
        for a in range(SCALE + 1):
            yield balance, [a, SCALE - a]
    # Every three-way split in tenths for balances 0..10.
    for balance in range(11):
        for a in range(11):
            for b in range(11 - a):
                yield balance, [1000 * a, 1000 * b, 1000 * (10 - a - b)]
    yield 2**256 + 1, [0, 5000, 5000]
    yield SCALE - 1, [1] * SCALE  # left = recipient count - 1


def main():
    cases = json.loads(Path(__file__).with_name("fixtures.json").read_text(encoding="utf-8"))
    names = []
    for case in cases:
        balance, weights = case["balance"], case["weights"]
        result = allocate(balance, weights)
        verify(balance, weights, result)
        if result != (case["shares"], case["remainders"], case["unallocated"]):
            raise ValueError(f"fixture mismatch: {case['name']}")
        names.append(case["name"])

    generated = 0
    for balance, weights in generated_cases():
        verify(balance, weights, allocate(balance, weights))
        generated += 1

    invalid = [
        (-1, [10000]), (True, [10000]), (1.0, [10000]), (1, []),
        (1, (10000,)), (1, [10001, -1]), (1, [True, 9999]),
        (1, [10000.0]), (1, ["10000"]), (1, [9999]), (1, [10001]),
    ]
    for balance, weights in invalid:
        try:
            allocate(balance, weights)
        except ValueError:
            continue
        raise RuntimeError(f"accepted invalid input: {balance!r}, {weights!r}")

    # Both preserve the two aggregate identities for 7 units split 25/75.
    # Correct shares are [1, 5] with remainder numerators [7500, 2500].
    wrong = [([2, 4], [7500, 2500], 1), ([1, 5], [2500, 7500], 1)]
    for result in wrong:
        try:
            verify(7, [2500, 7500], result)
        except ValueError:
            continue
        raise RuntimeError(f"accepted incorrect allocation: {result!r}")

    print(json.dumps({
        "fixtures_passed": names,
        "generated_cases_passed": generated,
        "invalid_inputs_rejected": len(invalid),
        "conserving_errors_rejected": len(wrong),
        "status": "pass",
    }, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
