"""Tests for the bridge MODEL v2 (chains/solana_zcash_bridge_v2.py): reorgs, stalls, refunds.

Evidence class: model proof only. The kernel facts are in the committed receipt. The traces
here compare the Python mirror with Lean and look for counterexamples; they are not proof.
"""
import json
import random
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from chains import MODELS
from chains import solana_zcash_bridge_v2 as bridge
from compiler.spec import check_spec, parse_spec_source
from prover.engine import find_lean, run_lean, verify_receipt
from prover.lean_audit import STANDARD_AXIOMS

SPEC = ROOT / "chains" / "bridge" / "solana_zcash_bridge_v2.crust"
RECEIPT = ROOT / "chains" / "bridge" / "receipts" / "solana_zcash_bridge_v2.receipt.json"
DOC = ROOT / "docs" / "solana-zcash-bridge-model-v2.md"
PARAMS = {"committee": [1, 2, 3, 4], "quorum": 3, "faulty": [2, 4], "solanaDepth": 2,
          "zcashDepth": 1, "timeoutRefund": None}
KINDS = ("advanceSolana", "advanceZcash", "reorgSolana", "reorgZcash", "lock", "attestLock", "mint",
         "burn", "attestBurn", "release", "cancel", "attestCancel", "refund", "refundByTimeout")


def random_action(rng, s):
    """Mostly plausible steps, so that traces get deep; some nonsense, so that guards get used."""
    kind = rng.choice(KINDS)
    if kind.startswith("advance"):
        return (kind,)
    if kind.startswith("reorg"):
        tip = s["solTip" if kind == "reorgSolana" else "zecTip"]
        return (kind, max(0, tip - rng.randrange(3)))
    source = {"attestLock": "locks", "mint": "lockAtts", "cancel": "lockAtts", "burn": "mints",
              "attestBurn": "burns", "release": "burnAtts", "attestCancel": "cancels",
              "refund": "cancelAtts", "refundByTimeout": "locks"}.get(kind)
    pool = s[source] if source else []
    if source and source not in ("lockAtts", "burnAtts", "cancelAtts"):
        pool = [m for _, m in pool]
    m = rng.choice(pool) if pool and rng.random() < 0.9 else (rng.randrange(6), rng.randrange(1, 20))
    if kind.startswith("attest"):
        return (kind, m, rng.sample([1, 2, 3, 4, 5], rng.choice([2, 3, 3, 3, 4])))
    if kind == "burn":
        return (kind, m, rng.random() < 0.9)
    return (kind, m)


def trace(rng, length, params=PARAMS, trusted=True):
    """Yield (state, action, next state) for a random trace; next is None when rejected."""
    s = bridge.init()
    for _ in range(length):
        action = random_action(rng, s)
        if trusted and bridge.broken_assumptions(params, s, action):
            continue
        t = bridge.apply(params, s, action)
        yield s, action, t
        s = t or s


def run(params, actions):
    s = bridge.init()
    for a in actions:
        t = bridge.apply(params, s, a)
        assert t is not None, a
        s = t
    return s


class SpecTests(unittest.TestCase):
    def test_registered_as_a_model_not_a_chain(self):
        self.assertIs(MODELS["solana_zcash_bridge_v2"], bridge)

    def test_every_assumption_has_a_counterexample(self):
        spec = check_spec(parse_spec_source(SPEC.read_text(encoding="utf-8")))
        names = {o.name for o in spec.obligations}
        for needed in ("without_finality_backing_breaks", "without_sapling_soundness_backing_breaks",
                       "with_as_many_faulty_attesters_as_the_quorum_backing_breaks",
                       "with_a_timeout_refund_backing_breaks_though_nobody_lies",
                       "a_round_trip_exists", "a_refund_after_reorgs_on_both_chains_exists"):
            self.assertIn(needed, names)

    def test_doc_states_its_limits(self):
        text = " ".join(DOC.read_text(encoding="utf-8").lower().split())
        for phrase in ("model proof only", "no sapling cryptography", "not post-quantum",
                       "zcash has no smart contracts", "can, not will"):
            self.assertIn(phrase, text)


class TraceTests(unittest.TestCase):
    def test_accounting_holds_on_trusted_traces(self):
        rng, seen = random.Random(173), set()
        for _ in range(1500):
            for _, action, s in trace(rng, 60):
                if s is None:
                    continue
                seen.add(action[0])
                claims = bridge.awaiting_mint(s) + bridge.supply(s) + bridge.awaiting_release(s)
                self.assertEqual(bridge.total(s["locks"]),
                                 claims + bridge.total(s["releases"]) + bridge.total(s["refunds"]))
                self.assertEqual(bridge.escrow(s), claims)
                self.assertFalse(set(bridge.ids(s["mints"])) & set(bridge.ids(s["refunds"])))
        # every rule but the disabled timeout was really exercised
        self.assertEqual(seen, set(KINDS) - {"refundByTimeout"})

    def test_untrusted_traces_do_break_it(self):
        rng, broken = random.Random(1), 0
        for _ in range(300):
            broken += any(s and bridge.escrow(s) < bridge.supply(s)
                          for _, _, s in trace(rng, 60, trusted=False))
        self.assertGreater(broken, 0)

    def test_timeout_refund_pays_twice_with_honest_attesters(self):
        p = {**PARAMS, "faulty": [], "timeoutRefund": 3}
        m, steps, s = (7, 5), [], bridge.init()
        steps = [("advanceSolana",), ("lock", m), ("advanceSolana",), ("advanceSolana",),
                 ("attestLock", m, [1, 2, 3]), ("mint", m), ("advanceSolana",), ("refundByTimeout", m)]
        for a in steps:
            self.assertEqual(bridge.broken_assumptions(p, s, a), [], a)
            s = bridge.apply(p, s, a)
            self.assertIsNotNone(s, a)
        self.assertEqual((bridge.escrow(s), bridge.supply(s)), (0, 5))

    def test_cancelled_lock_cannot_be_minted_and_minted_lock_cannot_be_cancelled(self):
        m = (7, 5)
        start = [("lock", m), ("advanceSolana",), ("advanceSolana",), ("attestLock", m, [1, 2, 3])]
        self.assertIsNone(bridge.apply(PARAMS, run(PARAMS, start + [("cancel", m)]), ("mint", m)))
        minted = run(PARAMS, start + [("mint", m)])
        self.assertIsNone(bridge.apply(PARAMS, minted, ("cancel", m)))
        # a reorg that erases the mint makes cancelling possible again
        self.assertIsNotNone(bridge.apply(PARAMS, run(PARAMS, [("advanceZcash",)] + start + [
            ("mint", m), ("reorgZcash", 0)]), ("cancel", m)))

    def test_quorum_counts_distinct_committee_members(self):
        s = bridge.init()
        for signers in ([1, 1, 1], [1, 2], [1, 2, 9]):
            self.assertIsNone(bridge.apply(PARAMS, s, ("attestLock", (1, 1), signers)))
        self.assertIsNotNone(bridge.apply(PARAMS, s, ("attestLock", (1, 1), [1, 2, 3])))


def lean_msg(m):
    return f"⟨{m[0]}, {m[1]}⟩"


def lean_action(a):
    kind, *args = a
    if kind.startswith("attest"):
        return f".{kind} {lean_msg(args[0])} {args[1]}"
    if kind == "burn":
        return f".burn {lean_msg(args[0])} {str(args[1]).lower()}"
    return f".{kind}" + "".join(f" {lean_msg(x) if isinstance(x, tuple) else x}" for x in args)


@unittest.skipUnless(find_lean(), "lean toolchain not available")
class LeanTests(unittest.TestCase):
    def test_mirror_agrees_with_lean_step_by_step(self):
        """Whole state, rejections and broken assumptions, on trusted and untrusted traces."""
        logs = [log for names in bridge.LOGS.values() for log in names]
        atts = ["lockAtts", "burnAtts", "cancelAtts"]
        rng, lines, expected = random.Random(7), [], []
        for i in range(40):
            p = {**PARAMS, "timeoutRefund": rng.choice([None, 2])}
            s, actions = bridge.init(), []
            sound = accepted = 0
            for before, a, after in trace(rng, 40, p, trusted=i % 2 == 0):
                sound += not bridge.broken_assumptions(p, before, a)
                accepted += after is not None
                actions.append(a)
                s = after or before
            timeout = "none" if p["timeoutRefund"] is None else f"(some {p['timeoutRefund']})"
            lines.append(f"#eval go ⟨{p['committee']}, {p['quorum']}, {p['faulty']}, {p['solanaDepth']}, "
                         f"{p['zcashDepth']}, {timeout}⟩ [{', '.join(map(lean_action, actions))}]")
            numbers = [sound, accepted, s["solTip"], s["solFinal"], s["zecTip"], s["zecFinal"],
                       bridge.escrow(s), bridge.supply(s), bridge.awaiting_mint(s), bridge.awaiting_release(s)]
            for log in logs:
                numbers += [len(s[log])] + [x for h, m in s[log] for x in (h, *m)]
            for att in atts:
                numbers += [len(s[att])] + [x for m in s[att] for x in m]
            expected.append(numbers)
        source = bridge.MODEL_LEAN + """
open Crust.SolanaZcashBridgeV2
def recs (l : List Rec) : List Nat := l.length :: l.flatMap (fun r => [r.height, r.msg.id, r.msg.amount])
def plain (l : List Msg) : List Nat := l.length :: l.flatMap (fun m => [m.id, m.amount])
def go (p : Params) (as : List Action) : List Nat :=
  let (s, sound, accepted) := as.foldl (fun (s, n, k) a =>
    let n := if StepSound p s a then n + 1 else n
    match apply p s a with | some t => (t, n, k + 1) | none => (s, n, k)) (State.init, 0, 0)
  [sound, accepted, s.solTip, s.solFinal, s.zecTip, s.zecFinal, escrow s, supply s, awaitingMint s, awaitingRelease s]
    ++ recs s.locks ++ recs s.releases ++ recs s.refunds ++ recs s.mints ++ recs s.burns ++ recs s.cancels
    ++ plain s.lockAtts ++ plain s.burnAtts ++ plain s.cancelAtts
""" + "\n".join(lines) + "\n"
        rc, out, err = run_lean(find_lean(), source)
        self.assertEqual(rc, 0, err or out)
        got = [[int(x) for x in re.findall(r"\d+", block)] for block in re.findall(r"\[([^\]]*)\]", out)]
        self.assertEqual(got, expected)

    def test_committed_receipt_rechecks(self):
        receipt = json.loads(RECEIPT.read_text(encoding="utf-8"))
        self.assertEqual(receipt["source"], SPEC.read_text(encoding="utf-8"))
        self.assertTrue(receipt["summary"]["verified"])
        for row in receipt["obligations"]:
            self.assertLessEqual(set(row["axioms"]), STANDARD_AXIOMS, row["name"])
        code, messages = verify_receipt(receipt)
        self.assertEqual(code, 0, messages)


if __name__ == "__main__":
    unittest.main()
