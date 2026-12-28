"""Independent reference for DEFAI-04 LP accounting.

Written separately from model.py on purpose. It uses exact rational
arithmetic (fractions.Fraction) and derives payouts, dust, and
undistributed amounts from first principles, so a bug in the model's
integer path cannot hide by being repeated here.
"""

from fractions import Fraction


def reference_epoch(epoch, positions):
    weights = {p["id"]: Fraction(p["shares"] * p["active_permille"])
               for p in positions}
    total = sum(weights.values(), Fraction(0))
    out = {"epoch": epoch["epoch"], "total_weight": int(total)}
    for pool_key, paid_key, dust_key, und_key in (
        ("fee_pool", "fee_paid", "fee_dust_to_reserve",
         "fee_undistributed_to_reserve"),
        ("reward_pool", "reward_paid", "reward_dust_to_reserve",
         "reward_undistributed_to_reserve"),
    ):
        pool = epoch[pool_key]
        if total == 0:
            out[paid_key] = {pid: 0 for pid in sorted(weights)}
            out[dust_key] = 0
            out[und_key] = pool
            continue
        paid = {}
        exact_total = Fraction(0)
        for pid in sorted(weights):
            exact = Fraction(pool) * weights[pid] / total
            exact_total += exact
            paid[pid] = exact.numerator // exact.denominator  # floor
        assert exact_total == pool  # rationals conserve exactly
        out[paid_key] = paid
        out[dust_key] = pool - sum(paid.values())
        out[und_key] = 0
    out["weights"] = {pid: int(w) for pid, w in sorted(weights.items())}
    out["fee_pool"] = epoch["fee_pool"]
    out["reward_pool"] = epoch["reward_pool"]
    return out


def reference_fixture(fixture):
    receipts = []
    for epoch in fixture["epochs"]:
        positions = [
            {"id": pos["id"], "shares": pos["shares"],
             "active_permille": pos["active_permille_by_epoch"].get(
                 str(epoch["epoch"]), 0)}
            for pos in fixture["positions"]
        ]
        receipts.append(reference_epoch(epoch, positions))
    totals = {}
    for pos in fixture["positions"]:
        pid = pos["id"]
        totals[pid] = {
            "fee_total": sum(r["fee_paid"][pid] for r in receipts),
            "reward_total": sum(r["reward_paid"][pid] for r in receipts),
        }
    totals["reserve"] = {
        "fee_dust": sum(r["fee_dust_to_reserve"] for r in receipts),
        "reward_dust": sum(r["reward_dust_to_reserve"] for r in receipts),
        "fee_undistributed": sum(
            r["fee_undistributed_to_reserve"] for r in receipts),
        "reward_undistributed": sum(
            r["reward_undistributed_to_reserve"] for r in receipts),
    }
    return {"fixture": fixture["name"], "epochs": receipts, "totals": totals}
