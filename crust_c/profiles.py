"""Proof profiles: which source and spec shapes prove-c can discharge.

``prove`` and ``verify`` both go through this module, so a receipt can only be
accepted for a shape that ``prove-c`` would emit itself.
"""

from . import debit, lean_emit
from .errors import CError

QUOTE_OBLIGATIONS = ("division_defined", "matches_spec", "safe_region_equiv")


def match(ir: dict, spec: dict):
    """The profile for this source and spec, or None when they are outside all of them."""
    pattern = lean_emit.match_quote(ir, spec["function"])
    if pattern is not None:
        if spec["refusal_asts"] is not None or not lean_emit.spec_matches_pattern(spec, pattern):
            return None
        return {"name": "constant-product-quote", "pattern": pattern,
                "refutes": pattern["form"] == "narrow"}
    pattern = debit.match_debit(ir, spec["function"])
    if pattern is not None and debit.spec_matches_debit(spec, pattern):
        return {"name": "capped-debit", "pattern": pattern,
                "refutes": pattern["form"] != "guarded"}
    return None


def check_witnesses(profile: dict, inputs: list) -> None:
    """Capped debit receipts must replay the three boundary cases."""
    if profile["name"] == "capped-debit":
        missing = debit.missing_boundaries(profile["pattern"], inputs)
        if missing:
            raise CError("the capped-debit profile needs a witness for " + ", ".join(missing), 1, 1)


def obligation_names(profile) -> list:
    if profile is None:
        return []
    if profile["refutes"]:
        return ["matches_spec"]
    if profile["name"] == "capped-debit":
        return [r["name"] for r in debit.build_debit(profile["pattern"])[1]]
    return list(QUOTE_OBLIGATIONS)


def build(profile: dict, counter=None) -> tuple[str, list]:
    if profile["name"] == "capped-debit":
        return debit.build_debit(profile["pattern"], counter)
    return lean_emit.build_artifact(profile["pattern"], profile["pattern"]["form"], counter)


def domain(profile: dict) -> list:
    """The inputs the theorem covers, written by Crust and not taken from the spec."""
    p = profile["pattern"]
    if profile["name"] == "capped-debit":
        return [f"every uint64_t {p['balance']} and {p['amount']}"]
    a, num, den = p["amount"], p["num"], p["den"]
    return [f"every uint64_t {a}, {p['rin']} and {p['rout']}", f"{a} * {num} < 2^64",
            f"{p['rin']} + ({a} - {a} * {num} / {den}) != 0"]


def receipt_fields(profile: dict) -> dict:
    """Extra receipt fields. Quote receipts keep the bytes they had before profiles."""
    if profile["name"] != "capped-debit":
        return {}
    p = profile["pattern"]
    return {"profile": profile["name"], "roles": {"balance": p["balance"], "amount": p["amount"]}}
