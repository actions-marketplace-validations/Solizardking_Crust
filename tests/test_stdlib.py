"""Tests for the Crust standard library (stdlib/*.crust).

Every case runs through BOTH backends — the reference interpreter
(compiler.interp) and the compiled Python — and the two must agree.
Where a stdlib function mirrors an existing Python implementation
(adapters.negotiate, core.validate_fixture), it is also checked
against that implementation directly.
"""
import itertools
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from compiler import interp
from tests.test_compiler import compile_py, outcome
import adapters
import core as core_mod

MAX = 2 ** 64 - 1


def load_stdlib(name):
    src = (ROOT / "stdlib" / f"{name}.crust").read_text()
    return interp.load_module(src), compile_py(src)


class BothBackends:
    def __init__(self, module, gen):
        self.module = module
        self.gen = gen

    def __call__(self, fn, *args):
        a = outcome(interp.call, self.module, fn, *args)
        b = outcome(getattr(self.gen, fn), *args)
        assert a == b, f"{fn}{args}: interp {a} != compiled {b}"
        return a


class AmountsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.both = BothBackends(*load_stdlib("amounts"))

    def test_checked_arithmetic(self):
        b = self.both
        self.assertEqual(b("checked_add", 2, 3), ("ok", 5))
        self.assertEqual(b("checked_add", MAX, 1)[0], "trap")
        self.assertEqual(b("checked_sub", 5, 5), ("ok", 0))
        self.assertEqual(b("checked_sub", 0, 1)[0], "trap")
        self.assertEqual(b("checked_mul", 3, 4), ("ok", 12))
        self.assertEqual(b("checked_mul", MAX, 2)[0], "trap")

    def test_predicates_and_saturating(self):
        b = self.both
        self.assertEqual(b("add_within", MAX, 0), ("ok", True))
        self.assertEqual(b("add_within", MAX, 1), ("ok", False))
        self.assertEqual(b("in_range", 5, 1, 10), ("ok", True))
        self.assertEqual(b("in_range", 0, 1, 10), ("ok", False))
        self.assertEqual(b("in_range", 10, 1, 10), ("ok", True))
        self.assertEqual(b("in_range", 11, 1, 10), ("ok", False))
        self.assertEqual(b("saturating_add", MAX, 5), ("ok", MAX))
        self.assertEqual(b("saturating_add", 2, 3), ("ok", 5))
        self.assertEqual(b("saturating_sub", 0, 5), ("ok", 0))
        self.assertEqual(b("min_u64", 3, 7), ("ok", 3))
        self.assertEqual(b("max_u64", 3, 7), ("ok", 7))


class PolicyStdlibTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.both = BothBackends(*load_stdlib("policy"))

    def test_selectable_matches_negotiate_matrix(self):
        target_s = {adapters.Target.BITCOIN_UTXO: "bitcoin.utxo",
                    adapters.Target.SOLANA_EDGENET: "solana.edgenet",
                    adapters.Target.ETHEREUM_EVM: "ethereum.evm",
                    adapters.Target.ZCASH_SAPLING: "zcash.sapling"}
        mode_s = {adapters.Mode.FIXTURE: "fixture", adapters.Mode.LIVE: "live"}
        pq_s = {adapters.PqSignature.NONE: "none",
                adapters.PqSignature.REQUIRED: "pq_required"}
        enc_s = {adapters.Encryption.NONE: "none",
                 adapters.Encryption.AUTHENTICATED: "aead_required",
                 adapters.Encryption.PQ_AUTHENTICATED: "pq_aead_required"}
        bnd_s = {adapters.Boundary.PUBLIC_FIXTURE: "public_fixture",
                 adapters.Boundary.ISOLATED: "isolated"}
        finalities = {
            adapters.Target.BITCOIN_UTXO: adapters.FinalityRequirement(
                adapters.Finality.BITCOIN_DEPTH, 6),
            adapters.Target.SOLANA_EDGENET: adapters.FinalityRequirement(
                adapters.Finality.SOLANA_FINALIZED),
            adapters.Target.ETHEREUM_EVM: adapters.FinalityRequirement(
                adapters.Finality.ETHEREUM_FINALIZED),
            adapters.Target.ZCASH_SAPLING: adapters.FinalityRequirement(
                adapters.Finality.ZCASH_DEPTH, 10),
        }
        for target, mode, pq, enc, bnd in itertools.product(
                adapters.Target, adapters.Mode, adapters.PqSignature,
                adapters.Encryption, adapters.Boundary):
            request = adapters.AdapterRequest(target, mode, finalities[target],
                                              pq, enc, bnd)
            try:
                adapters.negotiate(request)
                expected = True
            except adapters.UnsupportedProtection:
                expected = False
            with self.subTest(request=request):
                got = self.both("selectable", target_s[target], mode_s[mode],
                                pq_s[pq], enc_s[enc], bnd_s[bnd])
                self.assertEqual(got, ("ok", expected))

    def test_finality_for(self):
        b = self.both
        self.assertEqual(b("finality_for", "solana.edgenet"), ("ok", "solana_finalized"))
        self.assertEqual(b("finality_for", "bitcoin.utxo"), ("ok", "bitcoin_depth"))
        self.assertEqual(b("finality_for", "ethereum.evm"), ("ok", "ethereum_finalized"))
        self.assertEqual(b("finality_for", "zcash.sapling"), ("ok", "zcash_depth"))
        self.assertEqual(b("finality_for", "dogechain")[0], "trap")

    def test_permits_and_modes(self):
        b = self.both
        self.assertEqual(b("permits", 41, 41), ("ok", True))
        self.assertEqual(b("permits", 42, 41), ("ok", False))
        self.assertEqual(b("live_permitted", "live"), ("ok", False))
        self.assertEqual(b("live_permitted", "fixture"), ("ok", False))
        self.assertEqual(b("fixture_mode", "fixture"), ("ok", True))
        self.assertEqual(b("fixture_mode", "live"), ("ok", False))


class ReceiptStdlibTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.both = BothBackends(*load_stdlib("receipt"))

    def test_constants_match_core_schema(self):
        b = self.both
        self.assertEqual(b("receipt_schema"), ("ok", "crust/verification-receipt/v1"))
        self.assertEqual(b("receipt_claim"), ("ok", "crust-fixture-transition/v1"))
        self.assertEqual(b("receipt_mode"), ("ok", "fixture"))

    def test_predicates(self):
        b = self.both
        self.assertEqual(b("kernel_proof_attached", "not_attached"), ("ok", False))
        self.assertEqual(b("kernel_proof_attached", "proof:1"), ("ok", True))
        self.assertEqual(b("chain_anchor_attached", "none"), ("ok", False))
        self.assertEqual(b("chain_anchor_attached", "tx:1"), ("ok", True))
        self.assertEqual(b("verdict_accepted", "accepted"), ("ok", True))
        self.assertEqual(b("verdict_accepted", "quote_mismatch"), ("ok", False))
        for verdict, klass in [("accepted", 0), ("already_consumed", 1),
                               ("quote_mismatch", 2), ("invalid_evidence", 3),
                               ("interface_only", 4), ("something_else", 5)]:
            self.assertEqual(b("verdict_class", verdict), ("ok", klass))


class ChainsStdlibTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.both = BothBackends(*load_stdlib("chains"))

    def test_profiles_match_core(self):
        b = self.both
        for target, profile in core_mod.PROFILES.items():
            with self.subTest(target=target):
                self.assertEqual(b("profile_asset", target.value), ("ok", profile.asset))
                self.assertEqual(b("profile_evidence", target.value),
                                 ("ok", profile.evidence))
                self.assertEqual(b("profile_executes", target.value),
                                 ("ok", profile.executes))
        self.assertEqual(b("profile_asset", "nope")[0], "trap")
        self.assertEqual(b("profile_executes", "nope"), ("ok", False))

    def test_validate_fixture_matches_core(self):
        b = self.both
        amount = core_mod.Amount(100)
        for target, profile in core_mod.PROFILES.items():
            good = core_mod.Evidence(target, "r:1", "q:1", "rc:1", profile.asset,
                                     amount, profile.evidence)
            cases = [(good, True),
                     (core_mod.Evidence(target, "r:1", "q:1", "rc:1", "wrong",
                                        amount, profile.evidence), False),
                     (core_mod.Evidence(target, "r:1", "q:1", "rc:1", profile.asset,
                                        amount, "wrong"), False)]
            for ev, _ in cases:
                expected = core_mod.validate_fixture(target, ev)
                got = b("validate_fixture", target.value, ev.target.value,
                        ev.asset, ev.evidence_kind)
                self.assertEqual(got, ("ok", expected))

    def test_require_fixture(self):
        b = self.both
        self.assertEqual(b("require_fixture", "fixture"), ("ok", True))
        self.assertEqual(b("require_fixture", "live"), ("ok", False))


if __name__ == "__main__":
    unittest.main()
