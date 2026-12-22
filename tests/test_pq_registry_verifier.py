"""Crust PQ registry verifier against the Rust crate's shared vectors; no RPC."""
import hashlib
import itertools
import json
import unittest
from pathlib import Path

from compiler import interp
from tests.test_compiler import compile_py
import pq_registry as pr

ROOT = Path(__file__).resolve().parents[1]
VECTORS = ROOT / "fixtures" / "pq-registry-intent-v1.json"
# clawd-pq-verifier v0.2, tests/data/registry-intent-v1.json.
VECTORS_SHA256 = "ddfcc44df95d43b19b79dce36d6db63b0ae0f9c2dec20602fd69020580d42558"
REGISTRY_VECTORS = ROOT / "fixtures" / "pq-key-registry-v1.json"
# The registry's own account vectors (solana-os-pq 9eeb6f0).
REGISTRY_SHA256 = "83f0d68c42611c7e8f50c55c66ae7fbe906d4b9663a83bd09d6229882fdf80f8"
U64_MAX = (1 << 64) - 1

try:
    from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA44PublicKey  # noqa: F401
    HAVE_MLDSA = True
except ImportError:
    HAVE_MLDSA = False


def _x(h):
    return bytes.fromhex(h)


def load():
    raw = VECTORS.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == VECTORS_SHA256, "vendored vectors changed"
    return json.loads(raw)


def replay(doc, case):
    i, e = case["intent"], case["expected"]
    intent = pr.Intent(_x(i["genesis_hex"]), _x(i["registry_hex"]), _x(i["verifier_hex"]),
                       _x(i["authority_hex"]), _x(i["commitment_hex"]), _x(i["action_digest_hex"]),
                       i["nonce"], i["expires_slot"])
    expected = pr.Expected(_x(e["genesis_hex"]), _x(e["registry_hex"]), _x(e["verifier_hex"]),
                           _x(e["authority_hex"]), _x(e["action_digest_hex"]), e["current_slot"])
    r = doc["record"]
    record = pr.Record(_x(r["authority_hex"]), _x(r["commitment_hex"]), tuple(r["scheme_ids"]))
    keys = doc["keys"]
    signed = [(keys[s["key_index"]]["scheme_id"], _x(keys[s["key_index"]]["public_key_hex"]),
               _x(s["proof_hex"]), _x(s["signature_hex"])) for s in case["signed"]]
    return pr.verify_all_and_advance(intent, expected, record, signed,
                                     case["required_scheme_ids"], case["next_nonce"])


class PolicyMatrix(unittest.TestCase):
    """The interpreter and the compiled module agree on every ordering."""

    ORDER = ("BindingMismatch", "Expired", "NonceMismatch", "NonceExhausted", "PolicyMismatch",
             "UnregisteredKey", "Unsupported", "Signature")

    def test_every_combination(self):
        source = (ROOT / "stdlib" / "pq_registry.crust").read_text()
        model, compiled = interp.load_module(source), compile_py(source)
        for bits in itertools.product((False, True), repeat=7):
            binding, expired, stale, exhausted, policy, registered, supported = bits
            for valid in (False, True):
                next_nonce = U64_MAX if exhausted else 7
                nonce = next_nonce if not stale else 3
                args = (binding, 11 if expired else 10, 10, nonce, next_nonce,
                        policy, registered, supported, valid)
                failed = [not binding, expired, stale, exhausted and not stale, not policy,
                          not registered, not supported, not valid]
                want = next((n for n, f in zip(self.ORDER, failed) if f), "ok")
                got = interp.call(model, "registry_intent_verdict", *args)
                self.assertEqual(got, want, args)
                self.assertEqual(compiled.registry_intent_verdict(*args), want, args)
                after = next_nonce + 1 if want == "ok" else next_nonce
                self.assertEqual(interp.call(model, "nonce_after", got, next_nonce), after)
                self.assertEqual(compiled.nonce_after(got, next_nonce), after)
        self.assertFalse(interp.call(model, "permits_live_authorization", "ok"))
        self.assertFalse(compiled.permits_live_authorization("ok"))


class Formats(unittest.TestCase):
    def test_domains_match_rust(self):
        doc = load()
        names = {v[0]: k for k, v in pr.SCHEMES.items()}
        self.assertEqual(set(doc["domains_hex"]), set(names))
        for name, h in doc["domains_hex"].items():
            self.assertEqual(pr.domain(names[name]).hex(), h)

    def test_record_commitment_recomputes_from_keys(self):
        doc = load()
        r = doc["record"]
        leaves = [pr.leaf_hash(k["scheme_id"], _x(k["public_key_hex"])) for k in doc["keys"]]
        self.assertEqual([k["scheme_id"] for k in doc["keys"]], r["scheme_ids"])
        while len(leaves) > 1:
            leaves = [pr.node_hash(*leaves[j:j + 2]) if j + 1 < len(leaves) else leaves[j]
                      for j in range(0, len(leaves), 2)]
        self.assertEqual(pr.commitment_from_root(_x(r["authority_hex"]), len(doc["keys"]),
                                                 leaves[0]).hex(), r["commitment_hex"])

    def test_noncanonical_proofs_are_rejected(self):
        doc = load()
        case = doc["cases"][0]
        proof = _x(case["signed"][0]["proof_hex"])
        key = doc["keys"][case["signed"][0]["key_index"]]
        args = (_x(doc["record"]["authority_hex"]), _x(doc["record"]["commitment_hex"]),
                key["scheme_id"], _x(key["public_key_hex"]))
        self.assertTrue(pr.verify_inclusion(*args, pr.parse_proof(proof)))
        flipped = bytearray(proof)
        flipped[3] ^= 1
        self.assertFalse(pr.verify_inclusion(*args, pr.parse_proof(bytes(flipped))))
        for bad in (proof[:2], proof + b"\0", proof[:3] + b"\x02" + proof[4:]):
            with self.assertRaises(ValueError):
                pr.parse_proof(bad)

    def test_record_decoder_against_registry_vectors(self):
        raw = REGISTRY_VECTORS.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), REGISTRY_SHA256)
        cases = json.loads(raw)["cases"]
        self.assertEqual(len(cases), 4)
        for c in cases:
            data = _x(c["record"]["bytes_hex"])
            rec = pr.Record.from_account_data(data)
            authority, commitment = _x(c["authority_hex"]), _x(c["commitment_hex"])
            self.assertEqual((rec.authority, rec.commitment), (authority, commitment))
            self.assertEqual(list(rec.scheme_ids), [k["scheme_id"] for k in c["keys"]])
            for k, proof in zip(c["keys"], c["inclusion_proofs_hex"]):
                self.assertTrue(pr.verify_inclusion(authority, commitment, k["scheme_id"],
                                                    _x(k["public_key_hex"]),
                                                    pr.parse_proof(_x(proof))), c["name"])
            for i in (0, 8, 9, 10, 111):  # magic, version, count, reserved, slot order
                bad = bytearray(data)
                bad[i] ^= 0xFF
                with self.assertRaises(ValueError):
                    pr.Record.from_account_data(bytes(bad))
        with self.assertRaises(ValueError):
            pr.Record.from_account_data(data[:-1])


class SharedVectors(unittest.TestCase):
    def test_never_accepts_what_rust_rejects(self):
        doc = load()
        for case in doc["cases"]:
            if not HAVE_MLDSA and any(doc["keys"][s["key_index"]]["scheme_id"] == pr.ML_DSA_44
                                      for s in case["signed"]):
                continue
            verdict, nonce = replay(doc, case)
            with self.subTest(case["name"]):
                if case["result"] != "ok":
                    self.assertNotEqual(verdict, "ok")
                    self.assertEqual(nonce, case["next_nonce"])

    @unittest.skipUnless(HAVE_MLDSA, "install requirements-pq.txt")
    def test_matches_rust_or_fails_closed(self):
        doc = load()
        ml_only = 0
        for case in doc["cases"]:
            schemes = {doc["keys"][s["key_index"]]["scheme_id"] for s in case["signed"]}
            verdict, nonce = replay(doc, case)
            want = case["result"]
            # Checks before signatures are scheme-independent; ML-DSA-44 is
            # verified for real; other schemes fail closed as Unsupported.
            if want in ("ok", "Signature") and schemes - {pr.ML_DSA_44}:
                want = "Unsupported"
            else:
                ml_only += schemes <= {pr.ML_DSA_44}
            with self.subTest(case["name"]):
                self.assertEqual(verdict, want)
                self.assertEqual(nonce, case["next_nonce"] + (want == "ok"))
        self.assertGreaterEqual(ml_only, 5)

    @unittest.skipUnless(HAVE_MLDSA, "install requirements-pq.txt")
    def test_ml_dsa_cases_are_sensitive_to_every_bound_field(self):
        doc = load()
        case = next(c for c in doc["cases"] if c["name"] == "ml-dsa-44 ok")
        self.assertEqual(replay(doc, case), ("ok", case["next_nonce"] + 1))
        for field in ("genesis_hex", "registry_hex", "verifier_hex", "action_digest_hex"):
            bad = json.loads(json.dumps(case))
            bad["intent"][field] = bad["expected"][field] = "ab" * 32
            self.assertEqual(replay(doc, bad)[0], "Signature", field)


if __name__ == "__main__":
    unittest.main()
