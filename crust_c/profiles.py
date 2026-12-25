"""Proof profiles: which source and spec shapes prove-c can discharge.

``prove`` and ``verify`` both go through this module, so a receipt can only be
accepted for a shape that ``prove-c`` would emit itself.
"""

from . import debit, fee, lean_emit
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
    pattern = fee.match_fee(ir, spec["function"])
    if pattern is not None and fee.spec_matches_fee(spec, pattern):
        return {"name": "saturating-fee-split", "pattern": pattern,
                "refutes": pattern["form"] != "remainder"}
    return None


def check_witnesses(profile: dict, inputs: list) -> None:
    """Capped debit and fee-split receipts must replay their three boundary cases."""
    module = {"capped-debit": debit, "saturating-fee-split": fee}.get(profile["name"])
    if module is not None:
        missing = module.missing_boundaries(profile["pattern"], inputs)
        if missing:
            raise CError(f"the {profile['name']} profile needs a witness for " + ", ".join(missing), 1, 1)


def obligation_names(profile) -> list:
    if profile is None:
        return []
    if profile["name"] == "saturating-fee-split":
        return list(fee.OBLIGATIONS[profile["pattern"]["form"]])
    if profile["refutes"]:
        return ["matches_spec"]
    if profile["name"] == "capped-debit":
        return [r["name"] for r in debit.build_debit(profile["pattern"])[1]]
    return list(QUOTE_OBLIGATIONS)


def build(profile: dict, counter=None) -> tuple[str, list]:
    if profile["name"] == "capped-debit":
        return debit.build_debit(profile["pattern"], counter)
    if profile["name"] == "saturating-fee-split":
        return fee.build_fee(profile["pattern"], counter)
    return lean_emit.build_artifact(profile["pattern"], profile["pattern"]["form"], counter)


def domain(profile: dict) -> list:
    """The inputs the theorem covers, written by Crust and not taken from the spec."""
    p = profile["pattern"]
    if profile["name"] == "capped-debit":
        return [f"every uint64_t {p['balance']} and {p['amount']}"]
    if profile["name"] == "saturating-fee-split":
        return [f"every uint64_t {p['amount']} and {p['bps']}"]
    a, num, den = p["amount"], p["num"], p["den"]
    return [f"every uint64_t {a}, {p['rin']} and {p['rout']}", f"{a} * {num} < 2^64",
            f"{p['rin']} + ({a} - {a} * {num} / {den}) != 0"]


def receipt_fields(profile: dict) -> dict:
    """Extra receipt fields. Quote receipts keep the bytes they had before profiles."""
    roles = {"capped-debit": ("balance", "amount"), "saturating-fee-split": ("amount", "bps")}.get(profile["name"])
    if roles is None:
        return {}
    return {"profile": profile["name"], "roles": {role: profile["pattern"][role] for role in roles}}
