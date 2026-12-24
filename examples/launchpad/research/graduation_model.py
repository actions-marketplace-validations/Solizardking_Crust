"""Synthetic graduation accounting model. No chain, transaction, signing or Raydium API.

Local synthetic accounting preview only: a mock pool stands in for any real AMM.
It is not a live Raydium CPI, interoperability result, audit or endorsement.

Amounts are integer base units. Two assets are tracked separately: the launch
token (inventory) and the quote asset (cash). Every snapshot splits each asset
across named buckets, and the buckets must add back up to the opening totals.

Buckets
  custody_*    pre-graduation custody (the curve's own holdings)
  reserved_*   fee liabilities still owed, held inside custody
  pool_*       amounts deposited into the mock pool
  residual_*   amounts left in custody after completion because they were not
               deposited (including rounding dust below the deposit unit)
  cost         quote asset spent on graduation costs (paid out, never pooled)

Conservation
  inventory == custody_inventory + pool_inventory
  cash      == custody_cash + pool_cash + cost

State machine (terminal states never change)
  PENDING -> COMPLETED
  PENDING -> FAILED
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import asdict, dataclass, replace
from enum import Enum
from pathlib import Path

SCHEMA = "crust/launchpad-graduation-model/v1"
RECEIPT_NAME = "graduation_model_receipt.json"


class Status(Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
    COMPLETE = "completed"  # alias kept for the original preview's snapshots


TERMINAL = frozenset({Status.COMPLETED, Status.FAILED})
ALLOWED_TRANSITIONS = frozenset({
    (Status.PENDING, Status.COMPLETED),
    (Status.PENDING, Status.FAILED),
})


class TransitionError(ValueError):
    """A state change that the graduation state machine does not allow."""


class ConservationError(ValueError):
    """A snapshot or outcome whose buckets do not account for every unit."""


def _uint(name: str, value: object) -> int:
    if type(value) is not int or value < 0:
        raise ConservationError(f"{name} must be a non-negative integer")
    return value


def _unit(name: str, value: object) -> int:
    if type(value) is not int or value < 1:
        raise ConservationError(f"{name} must be a positive integer")
    return value


# ---------------------------------------------------------------------------
# Original pairwise snapshot check (kept for the first five tests).
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Snapshot:
    status: Status
    inventory: int
    cash: int
    reserved_fees: int
    mock_inventory: int = 0
    mock_cash: int = 0


def report(s: Snapshot) -> dict:
    fields = (s.inventory, s.cash, s.reserved_fees, s.mock_inventory, s.mock_cash)
    if any(type(n) is not int or n < 0 for n in fields):
        raise ValueError("invalid synthetic balance")
    if s.reserved_fees > s.cash:
        raise ValueError("fees exceed cash")
    return {
        "status": s.status.value,
        "total_inventory": s.inventory + s.mock_inventory,
        "total_cash": s.cash + s.mock_cash,
        "reserved_fees": s.reserved_fees,
    }


def mock_transition(before: Snapshot, outcome: Snapshot) -> str:
    """Check a pair of hypothetical snapshots; never create or execute a pool."""
    try:
        a, b = report(before), report(outcome)
    except ValueError:
        return "invalid"
    if before.status != Status.PENDING or outcome.status != Status.COMPLETED:
        return "review"
    if any(a[k] != b[k] for k in ("total_inventory", "total_cash", "reserved_fees")):
        return "review"
    return "consistent"


# ---------------------------------------------------------------------------
# State machine with explicit completion, failure/rollback, rounding and costs.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Terms:
    """Synthetic graduation terms fixed when the graduation is opened."""
    graduation_cost: int = 0   # quote units paid out as costs on completion
    token_unit: int = 1       # pool token deposits are rounded down to this unit
    cash_unit: int = 1        # pool quote deposits are rounded down to this unit

    def check(self) -> "Terms":
        _uint("graduation_cost", self.graduation_cost)
        _unit("token_unit", self.token_unit)
        _unit("cash_unit", self.cash_unit)
        return self


@dataclass(frozen=True)
class Graduation:
    status: Status
    inventory: int            # opening launch-token total
    cash: int                 # opening quote-asset total
    reserved_fees: int        # fee liability owed in the quote asset
    terms: Terms
    custody_inventory: int
    custody_cash: int
    pool_inventory: int = 0
    pool_cash: int = 0
    residual_inventory: int = 0
    residual_cash: int = 0
    cost: int = 0
    failure_reason: str | None = None


def open_graduation(inventory: int, cash: int, reserved_fees: int,
                    terms: Terms = Terms()) -> Graduation:
    """Open a PENDING graduation whose funds all sit in pre-graduation custody."""
    _uint("inventory", inventory)
    _uint("cash", cash)
    _uint("reserved_fees", reserved_fees)
    terms.check()
    if reserved_fees > cash:
        raise ConservationError("reserved fees exceed cash")
    g = Graduation(Status.PENDING, inventory, cash, reserved_fees, terms,
                   custody_inventory=inventory, custody_cash=cash)
    check_invariants(g)
    return g


def check_transition(current: Status, target: Status) -> None:
    if not isinstance(current, Status) or not isinstance(target, Status):
        raise TransitionError("unknown graduation status")
    if (current, target) not in ALLOWED_TRANSITIONS:
        raise TransitionError(
            f"transition {current.name} -> {target.name} is not allowed")


def check_invariants(g: Graduation) -> None:
    """Raise ConservationError unless every unit is accounted for."""
    if not isinstance(g.status, Status):
        raise ConservationError("unknown graduation status")
    for name in ("inventory", "cash", "reserved_fees", "custody_inventory",
                 "custody_cash", "pool_inventory", "pool_cash",
                 "residual_inventory", "residual_cash", "cost"):
        _uint(name, getattr(g, name))
    g.terms.check()
    if g.reserved_fees > g.cash:
        raise ConservationError("reserved fees exceed cash")
    if g.custody_inventory + g.pool_inventory != g.inventory:
        raise ConservationError("inventory not conserved")
    if g.custody_cash + g.pool_cash + g.cost != g.cash:
        raise ConservationError("cash not conserved")
    if g.reserved_fees > g.custody_cash:
        raise ConservationError("reserved fees are not held in custody")
    if g.status in (Status.PENDING, Status.FAILED):
        # Pre-graduation or rolled back: everything is still in custody.
        if (g.custody_inventory, g.custody_cash) != (g.inventory, g.cash):
            raise ConservationError("funds left pre-graduation custody")
        if any((g.pool_inventory, g.pool_cash, g.residual_inventory,
                g.residual_cash, g.cost)):
            raise ConservationError("pool, residual or cost recorded before completion")
    if g.status == Status.FAILED and not g.failure_reason:
        raise ConservationError("failed graduation has no failure reason")
    if g.status != Status.FAILED and g.failure_reason is not None:
        raise ConservationError("failure reason recorded outside FAILED")
    if g.status == Status.COMPLETED:
        if g.cost != g.terms.graduation_cost:
            raise ConservationError("completion cost differs from the terms")
        if (g.residual_inventory, g.residual_cash) != (g.custody_inventory, g.custody_cash):
            raise ConservationError("custody after completion must equal the residual")
        if g.reserved_fees > g.residual_cash:
            raise ConservationError("reserved fees are not held in the residual")
        if g.pool_inventory % g.terms.token_unit or g.pool_cash % g.terms.cash_unit:
            raise ConservationError("pool deposit is not rounded to the deposit unit")


def plan_completion(g: Graduation) -> dict:
    """Integer split that completion would apply. Does not change state."""
    check_invariants(g)
    free_cash = g.cash - g.reserved_fees - g.terms.graduation_cost
    if free_cash < 0:
        raise ConservationError("graduation cost exceeds cash net of reserved fees")
    pool_inventory = g.inventory - g.inventory % g.terms.token_unit
    pool_cash = free_cash - free_cash % g.terms.cash_unit
    residual_inventory = g.inventory - pool_inventory          # rounding dust, 0..token_unit-1
    residual_cash = g.cash - pool_cash - g.terms.graduation_cost  # reserved fees + rounding dust
    return {
        "pool_inventory": pool_inventory,
        "pool_cash": pool_cash,
        "residual_inventory": residual_inventory,
        "residual_cash": residual_cash,
        "residual_cash_reserved_fees": g.reserved_fees,
        "residual_cash_rounding_dust": residual_cash - g.reserved_fees,
        "cost": g.terms.graduation_cost,
    }


def complete(g: Graduation, outcome: Graduation | None = None) -> Graduation:
    """PENDING -> COMPLETED, at most once. Optionally check a proposed outcome."""
    check_transition(g.status, Status.COMPLETED)
    plan = plan_completion(g)
    done = replace(
        g, status=Status.COMPLETED,
        custody_inventory=plan["residual_inventory"],
        custody_cash=plan["residual_cash"],
        pool_inventory=plan["pool_inventory"],
        pool_cash=plan["pool_cash"],
        residual_inventory=plan["residual_inventory"],
        residual_cash=plan["residual_cash"],
        cost=plan["cost"],
    )
    check_invariants(done)
    if outcome is not None:
        check_invariants(outcome)
        if outcome != done:
            raise ConservationError("proposed completion outcome does not match the plan")
    return done


def fail(g: Graduation, reason: str) -> Graduation:
    """PENDING -> FAILED. Rolls back: all funds stay in pre-graduation custody."""
    check_transition(g.status, Status.FAILED)
    if not isinstance(reason, str) or not reason.strip():
        raise TransitionError("failure needs a reason")
    failed = replace(g, status=Status.FAILED, failure_reason=reason)
    check_invariants(failed)
    if (failed.custody_inventory, failed.custody_cash) != (g.custody_inventory, g.custody_cash):
        raise ConservationError("rollback changed custody")
    return failed


def ledger(g: Graduation) -> dict:
    """Public accounting view of a graduation."""
    check_invariants(g)
    return {
        "status": g.status.value,
        "opening": {"inventory": g.inventory, "cash": g.cash,
                    "reserved_fees": g.reserved_fees},
        "terms": asdict(g.terms),
        "buckets": {
            "custody_inventory": g.custody_inventory,
            "custody_cash": g.custody_cash,
            "pool_inventory": g.pool_inventory,
            "pool_cash": g.pool_cash,
            "residual_inventory": g.residual_inventory,
            "residual_cash": g.residual_cash,
            "cost": g.cost,
        },
        "failure_reason": g.failure_reason,
    }


# ---------------------------------------------------------------------------
# Deterministic scenario suite and offline receipt.
# ---------------------------------------------------------------------------

def _outcome(fn, *args, **kwargs) -> str:
    try:
        result = fn(*args, **kwargs)
    except TransitionError:
        return "rejected: transition"
    except ConservationError:
        return "rejected: conservation"
    return "accepted" if not isinstance(result, str) else result


def scenarios() -> list[dict]:
    """Fixed synthetic cases. Each records the expected and observed outcome."""
    rows: list[dict] = []

    def record(name, expected, observed, detail=None):
        row = {"name": name, "expected": expected, "observed": observed,
               "passed": expected == observed}
        if detail is not None:
            row["detail"] = detail
        rows.append(row)

    base = open_graduation(1_000_003, 500_007, 5_000,
                           Terms(graduation_cost=1_234, token_unit=1_000, cash_unit=100))
    done = complete(base)
    record("happy_path_pending_to_completed", "completed", done.status.value, ledger(done))

    failed = fail(base, "synthetic mock pool refusal")
    record("failure_path_pending_to_failed", "failed", failed.status.value, ledger(failed))
    record("failure_keeps_funds_in_custody", True,
           (failed.custody_inventory, failed.custody_cash) == (base.inventory, base.cash)
           and failed.pool_inventory == failed.pool_cash == failed.cost == 0)

    record("double_complete_rejected", "rejected: transition",
           _outcome(complete, done))
    record("fail_after_complete_rejected", "rejected: transition",
           _outcome(fail, done, "late failure"))
    record("complete_after_fail_rejected", "rejected: transition",
           _outcome(complete, failed))
    record("double_fail_rejected", "rejected: transition",
           _outcome(fail, failed, "again"))

    plan = plan_completion(base)
    record("rounding_dust_conservation", True,
           base.inventory == done.pool_inventory + done.residual_inventory
           and base.cash == done.pool_cash + done.residual_cash + done.cost
           and done.residual_cash == plan["residual_cash_reserved_fees"] + plan["residual_cash_rounding_dust"],
           plan)

    tampered = replace(done, pool_cash=done.pool_cash + 1)
    record("tampered_completion_rejected", "rejected: conservation",
           _outcome(check_invariants, tampered))
    record("negative_balance_rejected", "rejected: conservation",
           _outcome(open_graduation, -1, 10, 0))
    record("fees_exceed_cash_rejected", "rejected: conservation",
           _outcome(open_graduation, 10, 10, 11))
    costly = open_graduation(10, 10, 5, Terms(graduation_cost=6))
    record("cost_exceeds_free_cash_rejected", "rejected: conservation",
           _outcome(complete, costly))
    record("cost_exceeds_free_cash_can_fail_with_funds_intact", "failed",
           fail(costly, "cost exceeds free cash").status.value)
    return rows


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_receipt() -> dict:
    """Deterministic receipt from the scenario suite. Unit tests check it separately."""
    here = Path(__file__).resolve().parent
    rows = scenarios()
    passed_rows = sum(r["passed"] for r in rows)
    return {
        "schema": SCHEMA,
        "label": "local synthetic accounting preview",
        "scope": (
            "Offline model of a proposed graduation state machine with synthetic "
            "balances and a mock pool. Not a live Raydium CPI or interoperability "
            "result, not an audit, and not reviewed or endorsed by Raydium."
        ),
        "network": "none",
        "sources": {
            "graduation_model.py": _sha256(here / "graduation_model.py"),
            "test_graduation_model.py": _sha256(here / "test_graduation_model.py"),
        },
        "state_machine": {
            "states": [s.value for s in (Status.PENDING, Status.COMPLETED, Status.FAILED)],
            "allowed": [f"{a.value} -> {b.value}" for a, b in sorted(
                ALLOWED_TRANSITIONS, key=lambda p: (p[0].value, p[1].value))],
            "terminal": sorted(s.value for s in TERMINAL),
            "at_most_once_completion": "any transition out of completed or failed is rejected",
        },
        "conservation": {
            "inventory": "inventory == custody_inventory + pool_inventory",
            "cash": "cash == custody_cash + pool_cash + cost",
            "completed_residual": "residual_* == custody_* after completion; residual_cash holds reserved fees plus rounding dust",
            "failed_rollback": "custody holds the full opening inventory and cash; pool, residual and cost are zero",
            "arithmetic": "non-negative integers only",
        },
        "scenarios": rows,
        "summary": {
            "scenarios": len(rows),
            "scenarios_passed": passed_rows,
            "all_passed": passed_rows == len(rows),
        },
        "related_checked_evidence": {
            "raydium_exact_in_quote": "docs/raydium-quote.md",
            "note": "Separate existing quote replay and proofs; this receipt does not extend them to graduation.",
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write-receipt", nargs="?", const=str(Path(__file__).resolve().parent / RECEIPT_NAME),
                        help="write the deterministic JSON receipt (default: next to this file)")
    parser.add_argument("--check-receipt", metavar="PATH",
                        help="exit non-zero unless PATH equals a freshly generated receipt")
    args = parser.parse_args(argv)
    receipt = build_receipt()
    text = json.dumps(receipt, indent=2, sort_keys=True) + "\n"
    if args.write_receipt:
        Path(args.write_receipt).write_text(text, encoding="utf-8")
    if args.check_receipt:
        if Path(args.check_receipt).read_text(encoding="utf-8") != text:
            print("receipt differs from a fresh run", file=sys.stderr)
            return 1
    if not args.write_receipt and not args.check_receipt:
        sys.stdout.write(text)
    return 0 if receipt["summary"]["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
