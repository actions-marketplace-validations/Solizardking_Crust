"""Demonstration: exact rational bound for a toy polynomial on [-1, 1].
Not a floating-point verifier, compiler, or hardware benchmark.
"""
from fractions import Fraction
import json

EPS = Fraction(1, 64)
DOMAIN = (Fraction(-1), Fraction(1))

def reference(x):
    return x + x*x/64

def candidate(x):
    return x

def receipt():
    # |reference(x)-candidate(x)| = x²/64 <= 1/64 on [-1,1].
    points = [Fraction(i, 128) for i in range(-128, 129)]
    errors = [abs(reference(x)-candidate(x)) for x in points]
    assert all(e <= EPS for e in errors)
    return {
        "schema": "crust/numerical-demo/v1",
        "domain": ["-1", "1"],
        "arithmetic": "exact rational",
        "bound": "1/64",
        "sample_count": len(points),
        "maximum_sample_error": str(max(errors)),
        "analytical_argument": "|x + x²/64 - x| = x²/64 <= 1/64",
        "kernel_checked": False,
        "floating_point_checked": False,
        "hardware_executed": False,
        "scope": "toy arithmetic model, not machine-code or GPU equivalence"
    }

if __name__ == "__main__":
    print(json.dumps(receipt(), sort_keys=True, indent=2))
