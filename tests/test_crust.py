import itertools
import unittest
from dataclasses import replace
from pathlib import Path

from adapters import (
    AdapterRequest, Boundary, Chain, Encryption, Finality,
    FinalityRequirement, Mode, PqSignature, Target,
    UnsupportedProtection, negotiate,
)
from crust import parse, parse_policy, emit

SOURCE = (Path(__file__).resolve().parents[1] / "unlock.crust").read_text()
FINALITIES = {
    Target.BITCOIN_UTXO: FinalityRequirement(Finality.BITCOIN_DEPTH, 6),
    Target.SOLANA_EDGENET: FinalityRequirement(Finality.SOLANA_FINALIZED),
    Target.ETHEREUM_EVM: FinalityRequirement(Finality.ETHEREUM_FINALIZED),
    Target.ZCASH_SAPLING: FinalityRequirement(Finality.ZCASH_DEPTH, 10),
}


class SyntaxTests(unittest.TestCase):
    def test_parse(self):
        policy = parse_policy(SOURCE)
        self.assertEqual((policy.name, policy.lamports), ("unlock", 1_000_000))
        self.assertEqual(parse(SOURCE), ("unlock", 1_000_000))
        self.assertEqual(policy.protections.finality, FINALITIES[Target.SOLANA_EDGENET])

    def test_emit(self):
        output = emit(SOURCE)
        self.assertIn("def policy_unlock : Crust.Policy := ⟨1000000⟩", output)
        self.assertIn("import Protection", output)
        self.assertIn("example : Crust.Interop.selectable protection_unlock := by decide", output)

    def test_reject(self):
        for bad in [SOURCE.replace("edgenet", "mainnet"), SOURCE.replace("finalized", "confirmed"),
                    SOURCE.replace("1000000", "0"), SOURCE.replace("1000000", str(2**64)),
                    SOURCE.replace("bind request;", ""), SOURCE.replace("unlock", "policy"),
                    SOURCE + "\nimport Unsafe", SOURCE.replace("pq_signature none;", ""),
                    SOURCE.replace("encryption none;", ""), SOURCE.replace("boundary public_fixture;", "")]:
            with self.subTest(source=bad), self.assertRaises(ValueError):
                parse(bad)

    def test_source_requires_exact_protection(self):
        for source in [SOURCE.replace("pq_signature none", "pq_signature pq_required"),
                       SOURCE.replace("encryption none", "encryption aead_required"),
                       SOURCE.replace("encryption none", "encryption pq_aead_required"),
                       SOURCE.replace("boundary public_fixture", "boundary isolated")]:
            with self.subTest(source=source):
                parse_policy(source)
                with self.assertRaises(UnsupportedProtection):
                    parse(source)
                with self.assertRaises(UnsupportedProtection):
                    emit(source)


class CapabilityTests(unittest.TestCase):
    def test_exhaustive_matrix(self):
        accepted = rejected = 0
        for target, mode, pq, enc, boundary in itertools.product(
                Target, Mode, PqSignature, Encryption, Boundary):
            request = AdapterRequest(target, mode, FINALITIES[target], pq, enc, boundary)
            with self.subTest(request=request):
                expected = (target is Target.SOLANA_EDGENET and mode is Mode.FIXTURE
                            and pq is PqSignature.NONE and enc is Encryption.NONE
                            and boundary is Boundary.PUBLIC_FIXTURE)
                if expected:
                    result = negotiate(request)
                    self.assertIs(result.request, request)
                    self.assertEqual(result.profile, "solana.edgenet.fixture")
                    accepted += 1
                else:
                    with self.assertRaises(UnsupportedProtection):
                        negotiate(request)
                    rejected += 1
        self.assertEqual((accepted, rejected), (1, 95))

    def test_no_cross_chain_finality_substitution(self):
        for target, finality in itertools.product(Target, FINALITIES.values()):
            if finality == FINALITIES[target]:
                continue
            with self.subTest(target=target, finality=finality), self.assertRaises(ValueError):
                AdapterRequest(target, Mode.FIXTURE, finality, PqSignature.NONE,
                               Encryption.NONE, Boundary.PUBLIC_FIXTURE)

    def test_confirmation_depth_validation(self):
        for kind in (Finality.BITCOIN_DEPTH, Finality.ZCASH_DEPTH):
            for invalid in (None, 0, -1, True, 1.5):
                with self.subTest(kind=kind, invalid=invalid), self.assertRaises(ValueError):
                    FinalityRequirement(kind, invalid)
        for kind in (Finality.SOLANA_FINALIZED, Finality.ETHEREUM_FINALIZED):
            with self.assertRaises(ValueError):
                FinalityRequirement(kind, 6)

    def test_unknown_fields_fail_closed(self):
        request = parse_policy(SOURCE).protections
        for field in ("target", "mode", "finality", "pq_signature", "encryption", "boundary"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                replace(request, **{field: "none"})
        with self.assertRaises(ValueError):
            negotiate({"target": "solana.edgenet"})

    def test_target_chain_identity(self):
        self.assertEqual({target.chain for target in Target}, set(Chain))


if __name__ == "__main__":
    unittest.main()
