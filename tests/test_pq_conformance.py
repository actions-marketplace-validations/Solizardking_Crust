"""PQ signature conformance suite: vector pins, subset rule, result honesty."""
import copy
import gzip
import json
import os
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from conformance import pq
from conformance.pq import vectors as V
from conformance.pq import falcon_round3 as F
from conformance.pq import runner as R
from conformance.pq.__main__ import main as pq_main
from conformance.pq.impls import (BUNKER_MODE_PINS, CryptographyMLDSA, Unavailable,
                                  locked_versions, pinned_cryptography_version)

RESULTS = Path(pq.__file__).resolve().parent / "results"
ACVP_URL = re.compile(
    r"^https://raw\.githubusercontent\.com/usnistgov/ACVP-Server/[0-9a-f]{40}/gen-val/json-files/"
    r"(ML-DSA|SLH-DSA)-(keyGen|sigGen|sigVer)-FIPS20[45]/internalProjection\.json$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")

try:
    _PY = CryptographyMLDSA()
except Unavailable:
    _PY = None


class Manifest(unittest.TestCase):
    def setUp(self):
        self.m = V.load_manifest()

    def test_official_sources_pinned_by_url_and_sha256(self):
        ids = {v["id"] for v in self.m["vectors"]}
        self.assertEqual(ids, {
            "ML-DSA-keyGen-FIPS204", "ML-DSA-sigGen-FIPS204", "ML-DSA-sigVer-FIPS204",
            "SLH-DSA-keyGen-FIPS205", "SLH-DSA-sigGen-FIPS205", "SLH-DSA-sigVer-FIPS205",
            "falcon512-round3-KAT"})
        for v in self.m["vectors"]:
            up = v["upstream"]
            self.assertRegex(up["sha256"], HEX64)
            self.assertRegex(v["subset"]["sha256"], HEX64)
            self.assertRegex(v["subset"]["content_sha256"], HEX64)
            if v["format"] == "acvp-internal-projection-json":
                self.assertRegex(up["url"], ACVP_URL)
                self.assertIn(up["commit"], up["url"])
            else:
                self.assertEqual(up["url"], "https://falcon-sign.info/falcon-round3.zip")
                self.assertRegex(up["member_sha256"], HEX64)
                self.assertEqual(up["cross_check"]["member_sha256"], up["member_sha256"])
            self.assertLessEqual(v["subset"]["test_cases"], up["test_cases"])
            self.assertTrue(v["subset"]["rule"])

    def test_no_invented_fn_dsa_vectors(self):
        self.assertEqual(self.m["fn_dsa_fips206"]["status"], "no-official-vectors")
        for v in self.m["vectors"]:
            self.assertNotIn("FN-DSA", v["id"].upper())
        self.assertIn("NOT FIPS 206", V.entry(self.m, "falcon512-round3-KAT")["standard"])

    def test_vendored_subsets_match_pins(self):
        for v in self.m["vectors"]:
            raw = V.read_subset_bytes(v)  # raises on hash mismatch
            self.assertEqual(V.sha256_bytes(raw), v["subset"]["content_sha256"])

    def test_tampered_subset_is_rejected(self):
        v = copy.deepcopy(V.entry(self.m, "SLH-DSA-keyGen-FIPS205"))
        v["subset"]["sha256"] = "0" * 64
        with self.assertRaises(V.VectorError):
            V.read_subset_bytes(v)

    def test_subset_counts_match_files(self):
        for v in self.m["vectors"]:
            data = V.load(v)
            n = len(data) if isinstance(data, list) else sum(len(g["tests"]) for g in data["testGroups"])
            self.assertEqual(n, v["subset"]["test_cases"], v["id"])

    def test_verify_vectors_cli(self):
        with patch("builtins.print"):
            self.assertEqual(pq_main(["verify-vectors"]), 0)


class SubsetRule(unittest.TestCase):
    def _doc(self):
        def t(i, passed, reason, mlen):
            return {"tcId": str(i), "testPassed": passed, "reason": reason, "message": "AB" * mlen}
        return {"vsId": 1, "testGroups": [
            {"tgId": 1, "preHash": "pure", "tests": [
                t(1, True, "ok", 10), t(2, False, "z", 5000), t(3, False, "z", 4),
                t(4, False, "hint", 8), t(5, True, "ok", 3)]},
            {"tgId": 2, "preHash": "preHash", "tests": [t(6, True, "ok", 1)]}]}

    def test_per_reason_rule_prefers_short_messages_and_is_deterministic(self):
        raw = json.dumps(self._doc()).encode()
        a = V.build_subset("ML-DSA-sigVer-FIPS204", raw)
        b = V.build_subset("ML-DSA-sigVer-FIPS204", raw)
        self.assertEqual(a, b)
        doc = json.loads(gzip.decompress(a))
        self.assertEqual([t["tcId"] for t in doc["testGroups"][0]["tests"]], ["1", "3", "4"])
        self.assertEqual(len(doc["testGroups"]), 2)  # ML-DSA keeps preHash groups

    def test_slh_rules_drop_prehash_groups(self):
        raw = json.dumps(self._doc()).encode()
        doc = json.loads(gzip.decompress(V.build_subset("SLH-DSA-sigVer-FIPS205", raw)))
        self.assertEqual([g["tgId"] for g in doc["testGroups"]], [1])
        self.assertEqual([t["tcId"] for t in doc["testGroups"][0]["tests"]], ["1", "3"])

    def test_upstream_rebuild_when_full_set_cached(self):
        m = V.load_manifest()
        cached = [v for v in m["vectors"] if V.full_path(v).exists()]
        if not cached:
            self.skipTest("full vector set not fetched (python3 -m conformance.pq fetch)")
        from conformance.pq.fetch import check_subset
        for v in cached:
            self.assertTrue(check_subset(v), v["id"])


class FalconKat(unittest.TestCase):
    def test_parse_and_split_signed_messages(self):
        kats = V.load(V.entry(V.load_manifest(), "falcon512-round3-KAT"))
        self.assertEqual([k["count"] for k in kats], list(range(10)))
        for k in kats:
            self.assertEqual(len(bytes.fromhex(k["pk"])), 897)
            self.assertEqual(len(bytes.fromhex(k["sk"])), 1281)
            parts = V.split_falcon_sm(bytes.fromhex(k["sm"]), k["mlen"])
            self.assertEqual(parts["msg"].hex().upper(), k["msg"].upper())
            self.assertEqual(parts["esig"][0], 0x29)  # 0x20 + logn, round-3 compressed

    def test_format_probe_supports_the_incompatibility_note(self):
        kats = V.load(V.entry(V.load_manifest(), "falcon512-round3-KAT"))
        probe = R.falcon_pk_format_probe(kats)
        self.assertEqual(probe["valid_under_round3_big_endian_packing"], len(kats))


class FalconRound3Reference(unittest.TestCase):
    def setUp(self):
        self.kats = V.load(V.entry(V.load_manifest(), "falcon512-round3-KAT"))
        k = self.kats[0]
        p = V.split_falcon_sm(bytes.fromhex(k["sm"]), k["mlen"])
        self.pk, self.msg, self.nonce, self.esig = bytes.fromhex(k["pk"]), p["msg"], p["nonce"], p["esig"]

    def test_every_vendored_kat(self):
        doc = R.run_falcon(V.load_manifest(), rust=None, rust_error="not under test")
        ref = doc["implementations"][0]
        self.assertEqual(ref["status"], "passed", ref.get("failures"))
        self.assertEqual(ref["by_mode"]["kat-signature-verify"]["passed"], len(self.kats))
        self.assertEqual(ref["by_mode"]["kat-tampered-message"]["passed"], len(self.kats))

    def test_a_kat_that_should_fail_is_reported(self):
        bad = copy.deepcopy(self.kats)
        bad[0]["pk"] = bad[1]["pk"]
        self.assertEqual(R._score_reference(bad, "x").summary()["totals"]["failed"], 1)

    def test_malformed_encodings_are_format_errors(self):
        ok = (self.pk, self.msg, self.nonce, self.esig)
        self.assertTrue(F.verify(*ok))
        for bad in ((b"\x0a" + self.pk[1:], *ok[1:]), (self.pk[:-1], *ok[1:]),
                    (self.pk[:1] + b"\xff\xff" + self.pk[3:], *ok[1:]),
                    (*ok[:3], b"\x39" + self.esig[1:]), (*ok[:3], self.esig + b"\0"),
                    (*ok[:3], self.esig[:-40]), (*ok[:2], self.nonce[1:], self.esig)):
            with self.assertRaises(F.FormatError):
                F.verify(*bad)
        self.assertFalse(F.verify(self.pk, self.msg, bytes(40), self.esig))

    def test_little_endian_keys_are_refused(self):
        """fn-dsa 0.4.0 packs its key fields little-endian; same length, same header."""
        h = F.decode_public_key(self.pk)
        packed = sum(c << (14 * i) for i, c in enumerate(h)).to_bytes(896, "little")
        with self.assertRaises(F.FormatError):
            F.decode_public_key(b"\x09" + packed)


class CommittedResults(unittest.TestCase):
    def test_one_versioned_result_per_scheme(self):
        m = V.load_manifest()
        for name, scheme in (("ml-dsa", "ML-DSA"), ("slh-dsa", "SLH-DSA"), ("falcon", "Falcon"),
                             ("fn-dsa", "FN-DSA")):
            doc = json.loads((RESULTS / f"{name}.json").read_text())
            self.assertEqual(doc["schema"], pq.RESULT_SCHEMA)
            self.assertEqual(doc["scheme"], scheme)
            self.assertEqual(doc["evidence_class"], "signature-conformance")
            self.assertIn("not on-chain", doc["disclaimer"])
            for vec in doc["vectors"]:
                pin = V.entry(m, vec["id"])
                self.assertEqual(vec["source_sha256"], pin["upstream"]["sha256"])
                if doc["vector_set"] == "subset":
                    self.assertEqual(vec["file_used_sha256"], pin["subset"]["sha256"])
            for impl in doc["implementations"]:
                t = impl["totals"]
                if impl["status"] == "passed":
                    self.assertGreater(t["passed"], 0)
                    self.assertEqual(t["failed"], 0)
                    self.assertTrue(impl.get("version") or impl.get("crates"))
                elif impl["status"] in ("not-run", "incompatible"):
                    self.assertEqual(t["passed"] + t["failed"], 0)
                    self.assertTrue(impl["reason"])
            ran = [i for i in doc["implementations"] if i["status"] in ("passed", "failed")]
            if doc["status"] == "passed":
                self.assertTrue(ran)

    def test_falcon_is_not_claimed_as_fn_dsa(self):
        doc = json.loads((RESULTS / "falcon.json").read_text())
        self.assertIn("not FIPS 206", doc["standard"])
        self.assertEqual(doc["fn_dsa_fips206"]["status"], "no-official-vectors")
        if doc["status"] == "passed":
            self.assertTrue(any(i["status"] == "passed" for i in doc["implementations"]))

    def test_round3_and_draft_fn_dsa_are_separate_versioned_schemes(self):
        falcon = json.loads((RESULTS / "falcon.json").read_text())
        fn_dsa = json.loads((RESULTS / "fn-dsa.json").read_text())
        self.assertEqual(falcon["scheme_version"], "falcon-round3")
        self.assertEqual(fn_dsa["scheme_version"], "fn-dsa-draft-0.4.0")
        self.assertEqual(falcon["status"], "passed")
        # No FIPS 206, no official vectors: the draft track may never report a pass.
        self.assertEqual(fn_dsa["status"], "pending-standard")
        self.assertEqual(fn_dsa["vectors"], [])


class RunnerHonesty(unittest.TestCase):
    def test_nothing_passes_without_an_implementation(self):
        m = V.load_manifest()
        docs = [R.run_ml_dsa(m, py=None, py_error="absent", rust=None, rust_error="absent"),
                R.run_slh_dsa(m, rust=None, rust_error="absent"),
                R.run_fn_dsa(m, rust=None, rust_error="absent")]
        for doc in docs:
            self.assertIn(doc["status"], ("not-run", "pending-standard"))
            for impl in doc["implementations"]:
                self.assertEqual(impl["status"], "not-run")
                self.assertTrue(impl["reason"])

    def test_requirements_and_cargo_lock_pins(self):
        self.assertEqual(pinned_cryptography_version(), "50.0.0")
        lock = locked_versions()
        for crate, version in BUNKER_MODE_PINS["crates"].items():
            self.assertEqual(lock.get(crate), version)


@unittest.skipUnless(_PY, "install requirements-pq.txt (pinned cryptography with ML-DSA)")
class CryptographyTrack(unittest.TestCase):
    def test_ml_dsa_subset_passes(self):
        doc = R.run_ml_dsa(V.load_manifest(), py=_PY, rust=None, rust_error="not under test")
        impl = doc["implementations"][0]
        self.assertEqual(impl["status"], "passed", impl.get("failures"))
        self.assertEqual(impl["by_mode"]["keyGen"]["failed"], 0)
        self.assertGreater(impl["by_mode"]["sigVer"]["passed"], 0)
        self.assertEqual(impl["by_mode"]["sigGen"]["passed"], 0)  # never claimed

    def test_corrupted_expectation_is_reported_as_failure(self):
        real_load = V.load

        def corrupt(item, full=False):
            data = real_load(item, full=full)
            if item["id"] == "ML-DSA-keyGen-FIPS204":
                data = copy.deepcopy(data)
                tc = data["testGroups"][0]["tests"][0]
                tc["pk"] = ("00" if tc["pk"][:2] != "00" else "01") + tc["pk"][2:]
            if item["id"] == "ML-DSA-sigVer-FIPS204":
                data = copy.deepcopy(data)
                for g in data["testGroups"]:
                    if g.get("preHash") == "pure":
                        g["tests"][0]["testPassed"] = not g["tests"][0]["testPassed"]
                        break
            return data

        with patch.object(R.V, "load", corrupt):
            doc = R.run_ml_dsa(V.load_manifest(), py=_PY, rust=None, rust_error="not under test")
        impl = doc["implementations"][0]
        self.assertEqual(doc["status"], "failed")
        self.assertEqual(impl["by_mode"]["keyGen"]["failed"], 1)
        self.assertEqual(impl["by_mode"]["sigVer"]["failed"], 1)


@unittest.skipUnless(os.environ.get("CRUST_PQ_RUST_HARNESS"),
                     "set CRUST_PQ_RUST_HARNESS to a built conformance/pq/rust binary")
class RustTrack(unittest.TestCase):
    def test_rust_tracks(self):
        from conformance.pq.impls import RustHarness
        rust = RustHarness()
        m = V.load_manifest()
        self.assertEqual(R.run_ml_dsa(m, py=None, py_error="-", rust=rust)["implementations"][1]["status"], "passed")
        self.assertEqual(R.run_slh_dsa(m, rust=rust)["implementations"][1]["status"], "passed")
        self.assertIn(R.run_falcon(m, rust=rust)["implementations"][1]["status"],
                      ("passed", "incompatible"))

    def test_cross_format_rejection(self):
        from conformance.pq.impls import RustHarness
        doc = R.run_fn_dsa(V.load_manifest(), rust=RustHarness())
        modes = doc["implementations"][0]["by_mode"]
        self.assertEqual(set(modes), set(R.FN_DSA_CHECKS))
        for mode, counts in modes.items():
            self.assertGreater(counts["passed"], 0, mode)
            self.assertEqual(counts["failed"], 0, mode)


if __name__ == "__main__":
    unittest.main()
