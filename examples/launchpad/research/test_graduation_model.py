import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from graduation_model import (
    ConservationError, Graduation, Snapshot, Status, Terms, TransitionError,
    check_invariants, check_transition, complete, fail, ledger, mock_transition,
    open_graduation, plan_completion, scenarios,
)

HERE = Path(__file__).resolve().parent


class OriginalPreviewTests(unittest.TestCase):
    """The five checks from the original snapshot-consistency preview."""

    def test_example(self):
        self.assertEqual(mock_transition(Snapshot(Status.PENDING, 100, 50, 5),
                                         Snapshot(Status.COMPLETE, 0, 5, 5, 100, 45)), "consistent")

    def test_still_pending(self):
        s = Snapshot(Status.PENDING, 100, 50, 5)
        self.assertEqual(mock_transition(s, s), "review")

    def test_missing_funds(self):
        self.assertEqual(mock_transition(Snapshot(Status.PENDING, 100, 50, 5),
                                         Snapshot(Status.COMPLETE, 0, 5, 5, 100, 44)), "review")

    def test_bad_input(self):
        self.assertEqual(mock_transition(Snapshot(Status.PENDING, 100, 50, 5),
                                         Snapshot(Status.COMPLETE, 0, 4, 5, 100, 46)), "invalid")

    def test_reserved_fee_disagreement(self):
        self.assertEqual(mock_transition(Snapshot(Status.PENDING, 100, 50, 5),
                                         Snapshot(Status.COMPLETE, 0, 5, 4, 100, 45)), "review")


def sample(**kw):
    args = dict(inventory=1_000_003, cash=500_007, reserved_fees=5_000,
                terms=Terms(graduation_cost=1_234, token_unit=1_000, cash_unit=100))
    args.update(kw)
    return open_graduation(**args)


class HappyPathTests(unittest.TestCase):
    def test_open_is_pending_with_everything_in_custody(self):
        g = sample()
        self.assertEqual(g.status, Status.PENDING)
        self.assertEqual((g.custody_inventory, g.custody_cash), (g.inventory, g.cash))
        self.assertEqual((g.pool_inventory, g.pool_cash, g.cost), (0, 0, 0))

    def test_pending_to_completed(self):
        g = sample()
        done = complete(g)
        self.assertEqual(done.status, Status.COMPLETED)
        self.assertEqual(g.status, Status.PENDING)  # inputs are immutable
        check_invariants(done)
        self.assertEqual(done.pool_inventory, 1_000_000)
        self.assertEqual(done.residual_inventory, 3)
        self.assertEqual(done.cost, 1_234)
        # free cash = 500_007 - 5_000 - 1_234 = 493_773 -> pool 493_700, dust 73
        self.assertEqual(done.pool_cash, 493_700)
        self.assertEqual(done.residual_cash, 5_000 + 73)
        self.assertEqual((done.custody_inventory, done.custody_cash),
                         (done.residual_inventory, done.residual_cash))

    def test_exact_units_leave_no_dust(self):
        done = complete(open_graduation(100, 50, 5))
        self.assertEqual((done.pool_inventory, done.pool_cash), (100, 45))
        self.assertEqual((done.residual_inventory, done.residual_cash), (0, 5))

    def test_matching_proposed_outcome_accepted(self):
        g = sample()
        done = complete(g)
        self.assertEqual(complete(g, outcome=done), done)

    def test_ledger_view(self):
        view = ledger(complete(sample()))
        self.assertEqual(view["status"], "completed")
        self.assertEqual(view["buckets"]["cost"], 1_234)


class FailureRollbackTests(unittest.TestCase):
    def test_pending_to_failed(self):
        failed = fail(sample(), "synthetic mock pool refusal")
        self.assertEqual(failed.status, Status.FAILED)
        self.assertEqual(failed.failure_reason, "synthetic mock pool refusal")

    def test_failed_keeps_all_funds_in_pre_graduation_custody(self):
        g = sample()
        failed = fail(g, "timeout")
        self.assertEqual((failed.custody_inventory, failed.custody_cash), (g.inventory, g.cash))
        self.assertEqual((failed.pool_inventory, failed.pool_cash, failed.cost,
                          failed.residual_inventory, failed.residual_cash), (0, 0, 0, 0, 0))
        self.assertEqual(failed.reserved_fees, g.reserved_fees)
        check_invariants(failed)

    def test_failure_possible_when_completion_is_unaffordable(self):
        g = open_graduation(10, 10, 5, Terms(graduation_cost=6))
        with self.assertRaises(ConservationError):
            complete(g)
        self.assertEqual(g.status, Status.PENDING)
        failed = fail(g, "cost exceeds free cash")
        self.assertEqual((failed.custody_inventory, failed.custody_cash), (10, 10))

    def test_failure_needs_reason(self):
        for reason in ("", "   ", None, 3):
            with self.subTest(reason=reason), self.assertRaises(TransitionError):
                fail(sample(), reason)


class AtMostOnceTests(unittest.TestCase):
    def setUp(self):
        self.done = complete(sample())
        self.failed = fail(sample(), "refused")

    def test_double_complete_rejected(self):
        with self.assertRaises(TransitionError):
            complete(self.done)

    def test_complete_after_fail_rejected(self):
        with self.assertRaises(TransitionError):
            complete(self.failed)

    def test_fail_after_complete_rejected(self):
        with self.assertRaises(TransitionError):
            fail(self.done, "late")

    def test_double_fail_rejected(self):
        with self.assertRaises(TransitionError):
            fail(self.failed, "again")

    def test_transition_table(self):
        allowed = {(Status.PENDING, Status.COMPLETED), (Status.PENDING, Status.FAILED)}
        for a in Status:
            for b in Status:
                with self.subTest(a=a, b=b):
                    if (a, b) in allowed or (a == Status.PENDING and b == Status.COMPLETED):
                        check_transition(a, b)
                    else:
                        with self.assertRaises(TransitionError):
                            check_transition(a, b)

    def test_no_self_or_backward_transitions(self):
        for a, b in ((Status.PENDING, Status.PENDING), (Status.COMPLETED, Status.PENDING),
                     (Status.FAILED, Status.PENDING), (Status.COMPLETED, Status.FAILED),
                     (Status.FAILED, Status.COMPLETED)):
            with self.subTest(a=a, b=b), self.assertRaises(TransitionError):
                check_transition(a, b)

    def test_unknown_status_rejected(self):
        with self.assertRaises(TransitionError):
            check_transition("pending", Status.COMPLETED)


class RoundingDustTests(unittest.TestCase):
    def test_conservation_with_dust_and_costs(self):
        cases = [
            (1_000_003, 500_007, 5_000, Terms(1_234, 1_000, 100)),
            (7, 11, 0, Terms(0, 3, 4)),
            (0, 0, 0, Terms()),
            (999, 1_000, 1_000, Terms(0, 1_000, 10)),
            (123_456_789, 987_654_321, 111, Terms(9_999, 7, 13)),
            (2**64 - 1, 2**64 - 1, 2**63, Terms(2**32, 2**20, 2**10)),
        ]
        for inv, cash, fees, terms in cases:
            with self.subTest(inv=inv, cash=cash, terms=terms):
                g = open_graduation(inv, cash, fees, terms)
                done = complete(g)
                self.assertEqual(inv, done.pool_inventory + done.custody_inventory)
                self.assertEqual(cash, done.pool_cash + done.custody_cash + done.cost)
                self.assertLess(done.residual_inventory, terms.token_unit)
                dust = done.residual_cash - fees
                self.assertTrue(0 <= dust < terms.cash_unit)
                self.assertEqual(done.custody_cash, done.residual_cash)
                self.assertGreaterEqual(done.residual_cash, fees)

    def test_plan_breakdown(self):
        plan = plan_completion(sample())
        self.assertEqual(plan["residual_cash_reserved_fees"], 5_000)
        self.assertEqual(plan["residual_cash_rounding_dust"], 73)
        self.assertEqual(plan["residual_cash"], 5_073)

    def test_all_tokens_below_unit_stay_residual(self):
        done = complete(open_graduation(5, 100, 0, Terms(token_unit=10)))
        self.assertEqual((done.pool_inventory, done.residual_inventory), (0, 5))


class InvalidInputTests(unittest.TestCase):
    def test_bad_opening_balances(self):
        for args in ((-1, 10, 0), (10, -1, 0), (10, 10, -1), (1.5, 10, 0),
                     (True, 10, 0), ("10", 10, 0), (10, 10, 11)):
            with self.subTest(args=args), self.assertRaises(ConservationError):
                open_graduation(*args)

    def test_bad_terms(self):
        for terms in (Terms(graduation_cost=-1), Terms(token_unit=0), Terms(cash_unit=0),
                      Terms(token_unit=1.5), Terms(cash_unit=True)):
            with self.subTest(terms=terms), self.assertRaises(ConservationError):
                open_graduation(10, 10, 0, terms)

    def test_cost_exceeds_free_cash(self):
        with self.assertRaises(ConservationError):
            complete(open_graduation(10, 10, 5, Terms(graduation_cost=6)))

    def test_tampered_snapshots_rejected(self):
        done = complete(sample())
        failed = fail(sample(), "x")
        bad = [
            replace(done, pool_cash=done.pool_cash + 1),
            replace(done, pool_inventory=done.pool_inventory - 1),
            replace(done, cost=0),
            replace(done, residual_cash=done.residual_cash - 1),
            replace(done, custody_cash=done.custody_cash + 1),
            replace(done, pool_cash=done.pool_cash + 50, custody_cash=done.custody_cash - 50,
                    residual_cash=done.residual_cash - 50),  # not rounded to cash_unit
            replace(done, failure_reason="late"),
            replace(failed, pool_cash=1, custody_cash=failed.custody_cash - 1),
            replace(failed, cost=1, custody_cash=failed.custody_cash - 1),
            replace(failed, failure_reason=None),
            replace(sample(), custody_inventory=0),
            replace(sample(), pool_inventory=-1),
        ]
        for g in bad:
            with self.subTest(g=g), self.assertRaises(ConservationError):
                check_invariants(g)

    def test_proposed_outcome_mismatch_rejected(self):
        g = sample()
        other = complete(sample(inventory=2_000_000))
        with self.assertRaises(ConservationError):
            complete(g, outcome=other)
        with self.assertRaises(ConservationError):
            complete(g, outcome=replace(complete(g), pool_cash=0))


class ReceiptTests(unittest.TestCase):
    def test_scenarios_all_pass(self):
        rows = scenarios()
        self.assertGreaterEqual(len(rows), 10)
        self.assertTrue(all(r["passed"] for r in rows), [r for r in rows if not r["passed"]])

    def test_checked_in_receipt_reproduces(self):
        receipt = HERE / "graduation_model_receipt.json"
        self.assertTrue(receipt.exists())
        proc = subprocess.run([sys.executable, str(HERE / "graduation_model.py"),
                               "--check-receipt", str(receipt)],
                              cwd=HERE, capture_output=True, text=True,
                              env={"PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(receipt.read_text(encoding="utf-8"))
        self.assertEqual(data["label"], "local synthetic accounting preview")
        self.assertTrue(data["summary"]["all_passed"])
        self.assertEqual(data["summary"]["scenarios_passed"], data["summary"]["scenarios"])

    def test_receipt_is_deterministic(self):
        with tempfile.TemporaryDirectory() as d:
            outs = []
            for name in ("a.json", "b.json"):
                p = Path(d) / name
                subprocess.run([sys.executable, str(HERE / "graduation_model.py"),
                                "--write-receipt", str(p)], cwd=HERE, check=True,
                               capture_output=True)
                outs.append(p.read_bytes())
            self.assertEqual(outs[0], outs[1])


if __name__ == "__main__":
    unittest.main()
