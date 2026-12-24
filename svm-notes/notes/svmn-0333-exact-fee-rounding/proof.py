"""Discharge base, step and terminal obligations for an arbitrary finite split."""
import json
import sys

from z3 import And, Ints, Not, Solver, get_version_string, unsat


D = 10_000
balance, weight, count, mass, paid, residues = Ints(
    "balance weight count mass paid residues"
)


def invariant(n, w, q, r):
    # Even on the empty prefix, 0 <= r <= (D-1)*n.
    return And(n >= 0, w >= 0, q >= 0, r >= 0, r <= (D - 1) * n,
               balance * w == D * q + r)


def obligations():
    yield "empty", balance >= 0, invariant(0, 0, 0, 0)
    numerator = balance * weight
    share, rem = numerator / D, numerator % D  # Z3 integer division
    valid = And(balance >= 0, weight >= 0)
    exact = And(share >= 0, rem >= 0, rem < D, numerator == D * share + rem,
                D * share <= numerator, numerator < D * (share + 1))
    yield "per_recipient", valid, exact
    prefix = invariant(count, mass, paid, residues)
    yield "append", And(valid, prefix), invariant(
        count + 1, mass + weight, paid + share, residues + rem
    )
    # Derive the leftover from accumulated residues, independently of paid.
    left = residues / D
    yield "complete", And(balance >= 0, prefix, mass == D, count > 0), And(
        residues % D == 0, residues == D * left,
        paid + left == balance, left >= 0, left < count, left <= balance
    )


def main():
    results = {}
    for name, hypothesis, conclusion in obligations():
        solver = Solver()
        solver.set(timeout=15000)
        solver.add(hypothesis, Not(conclusion))
        result = solver.check()
        results[name] = str(result)
        if result != unsat:
            print(name, result, solver.reason_unknown() if str(result) == "unknown"
                  else solver.model(), file=sys.stderr)
            return 1
    print(json.dumps({"z3": get_version_string(), "counterexamples": results},
                     sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
