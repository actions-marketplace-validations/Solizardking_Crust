"""Tests for the Solana-Zcash bridge MODEL (chains/solana_zcash_bridge.py).

Evidence class: model proof only. The kernel facts are the committed
receipt (re-checked here when Lean is installed); the Python mirror
checks below are agreement on concrete and random traces, not proof.
"""
import hashlib
import json
import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from chains import CHAINS, MODELS, get_chain, zcash
from chains import solana_zcash_bridge as bridge
from compiler.spec import check_spec, parse_spec_source
from prover.engine import find_lean, run_lean, verify_receipt

SPEC = ROOT / "chains" / "bridge" / "solana_zcash_bridge.crust"
RECEIPT = ROOT / "chains" / "bridge" / "receipts" / "solana_zcash_bridge.receipt.json"
DOC = ROOT / "docs" / "solana-zcash-bridge-model.md"
PARAMS = {"quorum": 3, "solanaFinality": 32, "zcashFinality": 10}
ALLOWED_AXIOMS = {"propext", "Quot.sound", "Classical.choice"}


def conserved(s):
    return s["lockedTotal"] == (bridge.pending_mint(s) + bridge.shielded_supply(s)
                                + bridge.pending_release(s) + s["released"])


def random_action(rng, s):
    kind = rng.choice(["lock", "attestLock", "mint", "burn", "attestBurn", "release"])
    q, fs, fz = PARAMS["quorum"], PARAMS["solanaFinality"], PARAMS["zcashFinality"]
    if kind == "lock":
        return ("lockOnSolana", (rng.randrange(8), rng.randrange(1, 50)))
    if kind == "attestLock":
        # Honest relay: only attests locks the escrow recorded.
        pool = s["lockLog"]
        if not pool:
            return ("lockOnSolana", (rng.randrange(8), rng.randrange(1, 50)))
        return ("attestLockOnClawd", rng.choice(pool), rng.randrange(q - 1, q + 2),
                rng.randrange(fs - 1, fs + 2))
    if kind == "mint":
        pool = s["lockAttests"] or [(0, 1)]
        return ("mintShielded", rng.choice(pool))
    if kind == "burn":
        pool = s["notes"]
        if not pool:
            return ("lockOnSolana", (rng.randrange(8), rng.randrange(1, 50)))
        return ("burnShielded", rng.choice(pool), rng.random() < 0.9)
    if kind == "attestBurn":
        pool = s["burnLog"]
        if not pool:
            return ("lockOnSolana", (rng.randrange(8), rng.randrange(1, 50)))
        return ("attestBurnOnClawd", rng.choice(pool), rng.randrange(q - 1, q + 2),
                rng.randrange(fz - 1, fz + 2))
    pool = s["burnAttests"] or [(0, 1)]
    return ("releaseOnSolana", rng.choice(pool))


class RegistryTests(unittest.TestCase):
    def test_composite_model_not_a_chain(self):
        self.assertEqual(sorted(CHAINS), ["bitcoin", "cardano", "ethereum", "solana", "zcash"])
        self.assertIs(MODELS["solana_zcash_bridge"], bridge)
        self.assertIs(get_chain("solana_zcash_bridge"), bridge)
        with self.assertRaises(KeyError):
            get_chain("clawd")

    def test_reuses_zcash_model_verbatim(self):
        self.assertTrue(bridge.MODEL_LEAN.startswith(zcash.MODEL_LEAN.rstrip()))
        self.assertIn("open Crust.Zcash", bridge.MODEL_LEAN)

    def test_no_escape_hatches(self):
        for text in (bridge.MODEL_LEAN, SPEC.read_text(encoding="utf-8")):
            for word in ("sorry", "admit", "native_decide", "axiom ", "@[implemented_by",
                         "unsafe", "partial def"):
                self.assertNotIn(word, text)

    def test_spec_parses_with_expected_obligations(self):
        spec = check_spec(parse_spec_source(SPEC.read_text(encoding="utf-8")))
        self.assertEqual(spec.chain, "solana_zcash_bridge")
        names = {o.name for o in spec.obligations}
        for required in ("each_lock_mints_at_most_once",
                         "each_nullifier_releases_at_most_once",
                         "value_conserved_on_every_trusted_trace",
                         "invariant_preserved_by_every_trusted_step",
                         "release_backed_by_prior_valid_burn",
                         "mint_requires_attestation",
                         "mint_backed_by_solana_lock",
                         "quorum_hypothesis_is_load_bearing"):
            self.assertIn(required, names)
        for ob in spec.obligations:
            self.assertEqual(ob.fidelity, "model-level")
            self.assertTrue(ob.proof)

    def test_doc_states_evidence_class(self):
        text = " ".join(DOC.read_text(encoding="utf-8").lower().split())
        for phrase in ("model proof only", "no sapling cryptography", "not post-quantum",
                       "only for solana"):
            self.assertIn(phrase, text)


class MirrorTests(unittest.TestCase):
    def test_round_trip(self):
        s = bridge.init()
        for action in [("lockOnSolana", (1, 40)),
                       ("attestLockOnClawd", (1, 40), 3, 32),
                       ("mintShielded", (1, 40)),
                       ("burnShielded", (1, 40), True),
                       ("attestBurnOnClawd", (1, 40), 3, 10),
                       ("releaseOnSolana", (1, 40))]:
            s = bridge.apply(PARAMS, s, action)
            self.assertIsNotNone(s, action)
            self.assertTrue(conserved(s))
        self.assertEqual((s["escrow"], s["released"], s["lockedTotal"]), (0, 40, 40))

    def test_guards(self):
        s = bridge.init()
        s = bridge.apply(PARAMS, s, ("lockOnSolana", (1, 40)))
        self.assertIsNone(bridge.apply(PARAMS, s, ("lockOnSolana", (1, 5))))
        self.assertIsNone(bridge.apply(PARAMS, s, ("mintShielded", (1, 40))))  # unattested
        self.assertIsNone(bridge.apply(PARAMS, s, ("attestLockOnClawd", (1, 40), 2, 32)))
        self.assertIsNone(bridge.apply(PARAMS, s, ("attestLockOnClawd", (1, 40), 3, 31)))
        s = bridge.apply(PARAMS, s, ("attestLockOnClawd", (1, 40), 3, 32))
        s = bridge.apply(PARAMS, s, ("mintShielded", (1, 40)))
        self.assertIsNone(bridge.apply(PARAMS, s, ("mintShielded", (1, 40))))  # double mint
        self.assertIsNone(bridge.apply(PARAMS, s, ("burnShielded", (1, 40), False)))
        s = bridge.apply(PARAMS, s, ("burnShielded", (1, 40), True))
        self.assertIsNone(bridge.apply(PARAMS, s, ("burnShielded", (1, 40), True)))  # nullifier
        self.assertIsNone(bridge.apply(PARAMS, s, ("releaseOnSolana", (1, 40))))  # unattested
        s = bridge.apply(PARAMS, s, ("attestBurnOnClawd", (1, 40), 3, 10))
        s = bridge.apply(PARAMS, s, ("releaseOnSolana", (1, 40)))
        self.assertIsNone(bridge.apply(PARAMS, s, ("releaseOnSolana", (1, 40))))  # replay

    def test_random_trusted_traces_conserve(self):
        rng = random.Random(169)
        for _ in range(300):
            s = bridge.init()
            for _ in range(40):
                action = random_action(rng, s)
                self.assertTrue(bridge.step_sound(PARAMS, s, action))
                nxt = bridge.apply(PARAMS, s, action)
                if nxt is not None:
                    s = nxt
                self.assertTrue(conserved(s))
                self.assertEqual(s["lockedTotal"], s["escrow"] + s["released"])
                self.assertEqual(len(s["minted"]), len(set(s["minted"])))
                self.assertEqual(len(s["releasedNfs"]), len(set(s["releasedNfs"])))
                burned = {b[0] for b in s["burnLog"]}
                self.assertTrue(set(s["releasedNfs"]) <= burned)
                locked = {l[0] for l in s["lockLog"]}
                self.assertTrue(set(s["minted"]) <= locked)

    def test_unsound_burn_breaks_conservation(self):
        s = bridge.init()
        action = ("burnShielded", (1, 5), True)
        self.assertFalse(bridge.step_sound(PARAMS, s, action))
        s = bridge.apply(PARAMS, s, action)
        self.assertFalse(conserved(s))


class ReceiptTests(unittest.TestCase):
    def test_committed_receipt_shape(self):
        receipt = json.loads(RECEIPT.read_text(encoding="utf-8"))
        source = SPEC.read_text(encoding="utf-8")
        self.assertEqual(receipt["chain"], "solana_zcash_bridge")
        self.assertEqual(receipt["fidelity"], "model-level")
        self.assertEqual(receipt["source"], source)
        self.assertEqual(receipt["source_sha256"],
                         hashlib.sha256(source.encode("utf-8")).hexdigest())
        self.assertEqual(receipt["checker"]["version"], "4.36.0")
        self.assertTrue(receipt["summary"]["verified"])
        self.assertEqual(receipt["summary"]["proved"], receipt["summary"]["total"])
        for row in receipt["obligations"]:
            self.assertEqual(row["status"], "proved")
            self.assertEqual(row["backend"], "lean-local")
            self.assertEqual(row["axioms_source"], "local #print axioms")
            self.assertTrue(set(row["axioms"]) <= ALLOWED_AXIOMS, row["name"])


@unittest.skipUnless(find_lean(), "lean toolchain not available")
class LeanTests(unittest.TestCase):
    def test_model_elaborates(self):
        rc, out, err = run_lean(find_lean(), bridge.MODEL_LEAN)
        self.assertEqual(rc, 0, err or out)

    def test_committed_receipt_rechecks(self):
        receipt = json.loads(RECEIPT.read_text(encoding="utf-8"))
        code, messages = verify_receipt(receipt)
        self.assertEqual(code, 0, messages)


if __name__ == "__main__":
    unittest.main()
