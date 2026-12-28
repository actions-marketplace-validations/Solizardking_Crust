"""Fictional LP fee and reward accounting model (DEFAI-04, issue #814).

Offline, deterministic, integer units only. No real assets, custody,
signing, network, or deployment. Two fictional positions accrue pro-rata
shares of per-epoch fee and reward pools.

Rules:
- An epoch has a fee pool and a reward pool, both nonnegative integers.
- A position's weight in an epoch is shares * active_permille, where
  active_permille is 1000 for a full epoch, 500 for a position that
  withdraws at the epoch midpoint, and 0 before entry or after exit.
- Each position is paid floor(pool * weight / total_weight) per pool.
- Rounding dust (pool minus the sum of floors) stays in the pool reserve.
  It is never paid out and never created or destroyed.
- A zero-liquidity epoch (total weight 0) pays nobody. The whole pool
  moves to the reserve, labelled undistributed. No division by zero.
- Conservation: paid + dust + undistributed == pool, every epoch, both
  pools. check_conservation raises if a receipt breaks this.
"""


def accrue_epoch(epoch, positions):
    """Return one epoch receipt. positions: list of dicts with id, shares,
    active_permille. Pure function, no mutation of inputs."""
    weights = {}
    for p in positions:
        if p["shares"] < 0 or not 0 <= p["active_permille"] <= 1000:
            raise ValueError(f"bad position {p['id']}")
        weights[p["id"]] = p["shares"] * p["active_permille"]
    total_weight = sum(weights.values())
    receipt = {
        "epoch": epoch["epoch"],
        "fee_pool": epoch["fee_pool"],
        "reward_pool": epoch["reward_pool"],
        "total_weight": total_weight,
        "weights": dict(sorted(weights.items())),
        "fee_paid": {},
        "reward_paid": {},
        "fee_dust_to_reserve": 0,
        "reward_dust_to_reserve": 0,
        "fee_undistributed_to_reserve": 0,
        "reward_undistributed_to_reserve": 0,
    }
    for pool_key, paid_key, dust_key, und_key in (
        ("fee_pool", "fee_paid", "fee_dust_to_reserve",
         "fee_undistributed_to_reserve"),
        ("reward_pool", "reward_paid", "reward_dust_to_reserve",
         "reward_undistributed_to_reserve"),
    ):
        pool = epoch[pool_key]
        if pool < 0:
            raise ValueError("negative pool")
        if total_weight == 0:
            receipt[paid_key] = {pid: 0 for pid in sorted(weights)}
            receipt[und_key] = pool
            continue
        paid = {pid: (pool * w) // total_weight
                for pid, w in sorted(weights.items())}
        receipt[paid_key] = paid
        receipt[dust_key] = pool - sum(paid.values())
    check_conservation(receipt)
    return receipt


def check_conservation(receipt):
    """Raise ValueError unless every unit of both pools is accounted for."""
    for pool_key, paid_key, dust_key, und_key in (
        ("fee_pool", "fee_paid", "fee_dust_to_reserve",
         "fee_undistributed_to_reserve"),
        ("reward_pool", "reward_paid", "reward_dust_to_reserve",
         "reward_undistributed_to_reserve"),
    ):
        accounted = (sum(receipt[paid_key].values()) + receipt[dust_key]
                     + receipt[und_key])
        if accounted != receipt[pool_key]:
            raise ValueError(
                f"epoch {receipt['epoch']} {pool_key}: accounted "
                f"{accounted} != pool {receipt[pool_key]}")
        if receipt[dust_key] < 0 or receipt[und_key] < 0:
            raise ValueError(f"epoch {receipt['epoch']}: negative reserve")
        if any(v < 0 for v in receipt[paid_key].values()):
            raise ValueError(f"epoch {receipt['epoch']}: negative payout")
    return True


def run_fixture(fixture):
    """Run all epochs of one fixture, return receipts plus totals."""
    receipts = []
    for epoch in fixture["epochs"]:
        positions = []
        for pos in fixture["positions"]:
            permille = pos["active_permille_by_epoch"].get(
                str(epoch["epoch"]), 0)
            positions.append({"id": pos["id"], "shares": pos["shares"],
                              "active_permille": permille})
        receipts.append(accrue_epoch(epoch, positions))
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
